#!/usr/bin/env python3
"""Generate a Caddy ingress configuration from explicitly published UDA apps."""
from __future__ import annotations
import argparse
import base64
import binascii
import re
from pathlib import Path
from urllib.parse import urlsplit
from deploy_agent import DeployError, load_config, maintenance_lock, maintenance_lock_path

def assertion_headers(app: dict) -> list[str]:
    assertion=app.get('proxy_assertion')
    if not assertion:return []
    if not isinstance(assertion,dict):raise ValueError(f"{app['name']} proxy_assertion must be an object")
    header=assertion.get('header',''); env=assertion.get('environment','')
    if not re.fullmatch(r'[A-Za-z0-9-]+',header):raise ValueError(f"{app['name']} has an invalid proxy assertion header")
    if not re.fullmatch(r'[A-Z][A-Z0-9_]*',env):raise ValueError(f"{app['name']} has an invalid proxy assertion environment variable")
    return [f'      header_up {header} {{${env}}}']

def dedicated_host(app: dict, shared_host: str) -> str:
    host = app.get('proxy_dedicated_host')
    if not isinstance(host, str) or len(host)>253 or host != host.lower():
        raise ValueError('Invalid dedicated proxy hostname')
    labels = host.split('.')
    if len(labels)<2 or any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in labels) or labels[-1].isdigit() or host == shared_host:
        raise ValueError('Invalid or conflicting dedicated proxy hostname')
    return host

def dedicated_site(app: dict, host: str) -> list[str]:
    # Initial supported profile is the restricted TerminalBridge service.
    if app['name'] != 'terminalbridge' or (app.get('proxy_slug') or app['name']) != 'terminalbridge':
        raise ValueError('Dedicated proxy profile currently supports TerminalBridge only')
    if app.get('app_url') != 'http://127.0.0.1:17862/' or app.get('proxy_strip_prefix_paths'):
        raise ValueError('Invalid dedicated terminal upstream or prefix configuration')
    if app.get('proxy_assertion') != {'header':'X-TerminalBridge-Assertion','environment':'TERMINALBRIDGE_PROXY_ASSERTION'}:
        raise ValueError('Dedicated terminal requires configured proxy assertion')
    return [
        f'{host} {{', '  route {',
        *[f'    request_header -{h}' for h in ('X-UDA-User','X-UDA-Groups','X-UDA-App','X-TerminalBridge-Assertion','X-Forwarded-Uri')],
        '    @root path /', '    redir @root /apps/terminalbridge/ 302',
        '    @login path /login /logout /static/*',
        '    reverse_proxy @login 127.0.0.1:5048',
        '    @terminal path /apps/terminalbridge/ /apps/terminalbridge/token /apps/terminalbridge/ws /apps/terminalbridge/inventory /apps/terminalbridge/session-switch /apps/terminalbridge/session-create /apps/terminalbridge/session-rename /apps/terminalbridge/session-close',
        '    @controlBadOrigin {',
        '      path /apps/terminalbridge/ws /apps/terminalbridge/session-switch /apps/terminalbridge/session-create /apps/terminalbridge/session-rename /apps/terminalbridge/session-close',
        f'      not header Origin https://{host}', '    }',
        '    respond @controlBadOrigin 403',
        '    handle @terminal {', '      route {',
        '        forward_auth 127.0.0.1:5048 {', '          uri /auth/check',
        '          header_up -Connection', '          header_up -Upgrade',
        '          header_up X-UDA-App terminalbridge',
        '          header_up X-Forwarded-Uri /apps/terminalbridge/',
        '          copy_headers X-UDA-User X-UDA-Groups', '        }',
        '        reverse_proxy 127.0.0.1:17862 {',
        '          header_up X-TerminalBridge-Assertion {$TERMINALBRIDGE_PROXY_ASSERTION}',
        '          header_up -Cookie', '          header_up -Authorization', '        }', '      }', '    }',
        '    respond 404', '  }', '}',
    ]

def shared_terminal_route(app: dict, origin: str) -> list[str]:
    # Explicit opt-in acknowledges that sibling applications share browser authority.
    if app.get("proxy_terminal_shared_origin") is not True:
        raise ValueError("TerminalBridge requires an explicit restricted proxy profile")
    if app.get("proxy_shared_origin_risk_accepted") is not True:
        raise ValueError("Shared-origin risk acceptance required")
    if not re.fullmatch(r"https://[a-z0-9.-]+", origin):
        raise ValueError("TerminalBridge requires canonical HTTPS origin")
    # Reuse the reviewed dedicated profile's target and assertion validation.
    dedicated_site(app, urlsplit(origin).hostname)
    if app.get("proxy_preserve_prefix") is not True:
        raise ValueError("TerminalBridge requires preserved prefix")
    if app.get("deployment_enabled") is not False or app.get("auto_deploy") is not False:
        raise ValueError("TerminalBridge must be externally managed")
    if app.get("service_unit") or app.get("scheduled_jobs") or app.get("update_commands"):
        raise ValueError("TerminalBridge must not have lifecycle commands")
    if app.get("restart_command") != ["/usr/bin/false"] or app.get("health_url") != "http://127.0.0.1:17862/health":
        raise ValueError("Invalid TerminalBridge lifecycle or health configuration")
    return [
        "  redir /apps/terminalbridge /apps/terminalbridge/ 308",
        "  handle /apps/terminalbridge/* {", "    route {",
        *[f"      request_header -{h}" for h in ("X-UDA-User","X-UDA-Groups","X-UDA-App","X-TerminalBridge-Assertion","X-Forwarded-Uri")],
        "      @tbBadOrigin {", "        path /apps/terminalbridge/ws /apps/terminalbridge/session-switch /apps/terminalbridge/session-create /apps/terminalbridge/session-rename /apps/terminalbridge/session-close",
        f"        not header Origin {origin}", "      }", "      respond @tbBadOrigin 403",
        "      @tbAllowed path /apps/terminalbridge/ /apps/terminalbridge/token /apps/terminalbridge/ws /apps/terminalbridge/inventory /apps/terminalbridge/session-switch /apps/terminalbridge/session-create /apps/terminalbridge/session-rename /apps/terminalbridge/session-close",
        "      handle @tbAllowed {", "        route {",
        "          forward_auth 127.0.0.1:5048 {", "            uri /auth/check",
        "            header_up -Connection", "            header_up -Upgrade",
        "            header_up X-UDA-App terminalbridge", "            header_up X-Forwarded-Uri /apps/terminalbridge/",
        "            copy_headers X-UDA-User X-UDA-Groups", "          }",
        "          reverse_proxy 127.0.0.1:17862 {",
        "            header_up X-TerminalBridge-Assertion {$TERMINALBRIDGE_PROXY_ASSERTION}",
        "            header_up -Cookie", "            header_up -Authorization", "          }", "        }", "      }",
        "      respond 404", "    }", "  }",
    ]

def render(config: dict) -> str:
    host=urlsplit(config['public_base_url']).hostname
    if not host: raise ValueError('public_base_url must contain a hostname')
    lines=[f'{host} {{','  encode zstd gzip']
    terminal_entries = [a for a in config['applications'] if a.get('name') == 'terminalbridge']
    if terminal_entries and any(a.get('name') != 'terminalbridge' and (a.get('proxy_slug') or a.get('name')) == 'terminalbridge' for a in config['applications']):
        raise ValueError('TerminalBridge proxy slug is reserved')
    dedicated = []
    hosts = {host}
    for app in config['applications']:
        if not app.get('enabled') or not app.get('proxy_enabled'): continue
        if 'proxy_dedicated_host' in app:
            if 'proxy_terminal_shared_origin' in app:
                raise ValueError('Conflicting TerminalBridge profiles')
            if not config.get('portal_auth_enabled'):
                raise ValueError('Dedicated proxy requires UDA authentication')
            separate = dedicated_host(app, host)
            if separate in hosts:
                raise ValueError('Duplicate dedicated proxy hostname')
            hosts.add(separate)
            dedicated.extend(dedicated_site(app, separate))
            continue
        if app.get('name') == 'terminalbridge' or 'proxy_terminal_shared_origin' in app:
            if app.get('name') != 'terminalbridge' or config.get('portal_auth_enabled') is not True:
                raise ValueError('Restricted TerminalBridge profile requires UDA authentication')
            lines.extend(shared_terminal_route(app, config['public_base_url'].rstrip('/')))
            continue
        slug=app.get('proxy_slug') or app['name']; target=app.get('app_url') or app.get('health_url')
        parts=urlsplit(target or '')
        if parts.scheme not in ('http','https') or not parts.hostname: raise ValueError(f"{app['name']} needs a valid app_url")
        origin=f'{parts.scheme}://{parts.hostname}' + (f':{parts.port}' if parts.port else '')
        handler='handle' if app.get('proxy_preserve_prefix') else 'handle_path'
        forwarded_uri='{http.request.uri}' if handler=='handle' else f'/apps/{slug}{{http.request.uri}}'
        extra_headers=assertion_headers(app)
        lines += [f'  redir /apps/{slug} /apps/{slug}/ 308']
        for path in app.get('proxy_strip_prefix_paths') or []:
            if not isinstance(path, str) or not re.fullmatch(r'[A-Za-z0-9._~-]+', path):
                raise ValueError(f"{app['name']} has an invalid proxy_strip_prefix_paths entry")
            lines += [f'  handle /apps/{slug}/{path}/* {{',
              '    forward_auth 127.0.0.1:5048 {',f'      uri /auth/check',f'      header_up X-UDA-App {app["name"]}',
              '      header_up X-Forwarded-Uri {http.request.uri}',
              '      copy_headers X-UDA-User X-UDA-Groups','    }',f'    uri strip_prefix /apps/{slug}',f'    reverse_proxy {origin} {{',
              f'      header_up X-Forwarded-Prefix /apps/{slug}',*extra_headers,'    }','  }']
        lines += [f'  {handler} /apps/{slug}/* {{',
          '    forward_auth 127.0.0.1:5048 {',f'      uri /auth/check',f'      header_up X-UDA-App {app["name"]}',
          f'      header_up X-Forwarded-Uri {forwarded_uri}',
          '      copy_headers X-UDA-User X-UDA-Groups','    }',f'    reverse_proxy {origin} {{',
          f'      header_up X-Forwarded-Prefix /apps/{slug}',*extra_headers,'    }','  }']
    lines += ['  handle {','    reverse_proxy 127.0.0.1:5048','  }','}']
    admin = config.get('admin_https_reservation')
    if admin is not None:
        if not isinstance(admin, dict):
            raise ValueError('Invalid administration reservation')
        admin_host = dedicated_host({'proxy_dedicated_host': admin.get('hostname')}, host)
        if admin_host in hosts or admin_host != f'admin.{host}':
            raise ValueError('Invalid or conflicting administration hostname')
        if admin.get('mode') == 'closed' and set(admin) == {'hostname', 'mode'}:
            dedicated.extend([f'{admin_host} {{', '  respond 503', '}'])
        elif (admin.get('mode') == 'cockpit' and
              set(admin) == {'hostname', 'mode', 'risk_accepted', 'trust_der'} and
              admin.get('risk_accepted') is True):
            cert = admin['trust_der']
            if not isinstance(cert, str) or not re.fullmatch(r'[A-Za-z0-9+/]+={0,2}', cert) or len(cert) > 32768:
                raise ValueError('Invalid Cockpit trust certificate')
            try:
                der = base64.b64decode(cert, validate=True)
            except (ValueError, binascii.Error) as exc:
                raise ValueError('Invalid Cockpit trust certificate') from exc
            if len(der) < 128 or der[0] != 0x30 or base64.b64encode(der).decode() != cert:
                raise ValueError('Invalid Cockpit trust certificate')
            origin = f'https://{admin_host}'
            dedicated.extend([
                f'{admin_host} {{', '  route {',
                '    @badOrigin {', '      header Origin *',
                f'      not header Origin {origin}', '    }',
                '    respond @badOrigin 403',
                '    @badWebSocket {', '      header Upgrade websocket',
                f'      not header Origin {origin}', '    }',
                '    respond @badWebSocket 403',
                '    @badMethodOrigin {', '      not method GET HEAD OPTIONS',
                f'      not header Origin {origin}', '    }',
                '    respond @badMethodOrigin 403',
                '    reverse_proxy https://127.0.0.1:9090 {',
                '      header_up X-Forwarded-Proto https',
                '      header_up -Forwarded',
                '      header_up -X-Forwarded-Prefix',
                '      header_up -X-UDA-User', '      header_up -X-UDA-Groups',
                '      transport http {', '        tls_server_name localhost',
                '        tls_trust_pool inline {', f'          trust_der {cert}',
                '        }', '      }', '    }', '  }', '}',
            ])
        else:
            raise ValueError('Administration forwarding requires explicit Cockpit risk acceptance')
    return '\n'.join(lines+dedicated)+'\n'

def main():
    p=argparse.ArgumentParser(); p.add_argument('--config',required=True,type=Path); p.add_argument('--output',required=True,type=Path); args=p.parse_args()
    config = load_config(args.config.expanduser())
    with maintenance_lock(config):
        current = load_config(args.config.expanduser())
        if maintenance_lock_path(current) != maintenance_lock_path(config):
            raise DeployError("Maintenance lock configuration changed")
        content=render(current); args.output.parent.mkdir(parents=True,exist_ok=True)
        if not args.output.exists() or args.output.read_text()!=content: args.output.write_text(content)
if __name__=='__main__': main()
