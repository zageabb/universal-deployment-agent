from proxy_config import render

def test_only_explicitly_published_apps_are_routed():
    config={'public_base_url':'https://tanyaanne.ddns.net','applications':[
      {'name':'catmanager','enabled':True,'proxy_enabled':True,'app_url':'http://127.0.0.1:5088/'},
      {'name':'tender-designer','enabled':True,'app_url':'http://127.0.0.1:5050/'}]}
    output=render(config)
    assert '/apps/catmanager/' in output and '127.0.0.1:5088' in output
    assert 'header_up X-Forwarded-Uri /apps/catmanager{http.request.uri}' in output
    assert 'tender-designer' not in output

def test_prefix_can_be_preserved_for_base_path_aware_apps():
    config={'public_base_url':'https://tanyaanne.ddns.net','applications':[
      {'name':'next-app','enabled':True,'proxy_enabled':True,'proxy_preserve_prefix':True,
       'proxy_slug':'next-app','app_url':'http://127.0.0.1:5077/'}]}
    output=render(config)
    assert '  handle /apps/next-app/* {' in output
    assert '  handle_path /apps/next-app/* {' not in output
    assert 'header_up X-Forwarded-Uri {http.request.uri}' in output

def test_protected_proxy_assertion_is_read_from_caddy_environment():
    config={'public_base_url':'https://tanyaanne.ddns.net','applications':[
      {'name':'screencraft','enabled':True,'proxy_enabled':True,
       'proxy_assertion':{'header':'X-ScreenCraft-Proxy-Secret',
                          'environment':'SCREENCRAFT_UDA_PROXY_SECRET'},
       'app_url':'http://127.0.0.1:8085/'}]}
    output=render(config)
    assert 'header_up X-ScreenCraft-Proxy-Secret {$SCREENCRAFT_UDA_PROXY_SECRET}' in output

def test_proxy_assertion_rejects_caddy_syntax():
    config={'public_base_url':'https://tanyaanne.ddns.net','applications':[
      {'name':'unsafe','enabled':True,'proxy_enabled':True,
       'proxy_assertion':{'header':'X-Test', 'environment':'BAD} injected'},
       'app_url':'http://127.0.0.1:5077/'}]}
    try:
        render(config)
    except ValueError as exc:
        assert 'invalid proxy assertion environment variable' in str(exc)
    else:
        raise AssertionError('unsafe proxy assertion was accepted')

def test_selected_asset_paths_can_strip_an_app_prefix():
    config={'public_base_url':'https://tanyaanne.ddns.net','applications':[
      {'name':'next-app','enabled':True,'proxy_enabled':True,'proxy_preserve_prefix':True,
       'proxy_strip_prefix_paths':['assets'],'proxy_slug':'next-app','app_url':'http://127.0.0.1:5077/'}]}
    output=render(config)
    asset_handler='  handle /apps/next-app/assets/* {'
    app_handler='  handle /apps/next-app/* {'
    assert asset_handler in output
    assert output.index(asset_handler) < output.index(app_handler)
    assert '    uri strip_prefix /apps/next-app' in output

def test_strip_prefix_paths_reject_caddy_syntax():
    config={'public_base_url':'https://tanyaanne.ddns.net','applications':[
      {'name':'unsafe','enabled':True,'proxy_enabled':True,
       'proxy_strip_prefix_paths':['assets/* { respond 200 }'],
       'app_url':'http://127.0.0.1:5077/'}]}
    try:
        render(config)
    except ValueError as exc:
        assert 'invalid proxy_strip_prefix_paths' in str(exc)
    else:
        raise AssertionError('unsafe proxy path was accepted')


def test_admin_reservation_is_opt_in_and_closed():
    cfg={'public_base_url':'https://tanyaanne.ddns.net','applications':[]}
    baseline=render(cfg)
    assert 'admin.tanyaanne.ddns.net' not in baseline
    cfg['admin_https_reservation']={'hostname':'admin.tanyaanne.ddns.net','mode':'closed'}
    assert render(cfg)==baseline+'admin.tanyaanne.ddns.net {\n  respond 503\n}\n'
    assert '9090' not in render(cfg)

def test_admin_reservation_rejects_unsafe_configuration():
    import pytest
    for entry in (
        {'hostname':'admin.tanyaanne.ddns.net','mode':'open'},
        {'hostname':'tanyaanne.ddns.net','mode':'closed'},
        {'hostname':'other.example.com','mode':'closed'},
        {'hostname':'admin.tanyaanne.ddns.net {','mode':'closed'},
        {'hostname':'admin.tanyaanne.ddns.net','mode':'closed','upstream':'127.0.0.1:9090'},
        True,
    ):
        with pytest.raises(ValueError):
            render({'public_base_url':'https://tanyaanne.ddns.net','applications':[],
                    'admin_https_reservation':entry})


def test_cockpit_forwarding_requires_explicit_opt_in():
    import base64
    import pytest
    # Structural fixture only; real X.509 validation is performed by Caddy.
    cert = base64.b64encode(b'\x30' + b'x' * 200).decode()
    cfg = {'public_base_url': 'https://example.test', 'applications': []}
    entry = {'hostname': 'admin.example.test', 'mode': 'cockpit',
             'risk_accepted': True, 'trust_der': cert}
    cfg['admin_https_reservation'] = entry
    result = render(cfg)
    assert 'reverse_proxy https://127.0.0.1:9090' in result
    assert 'tls_server_name localhost' in result
    assert f'trust_der {cert}' in result
    assert 'tls_insecure_skip_verify' not in result
    assert 'not header Origin https://admin.example.test' in result
    assert 'respond @badWebSocket 403' in result
    for changes in ({'risk_accepted': False}, {'risk_accepted': 1},
                    {'trust_der': 'bad } injected'}, {'trust_der': 'YWJj'},
                    {'hostname': 'other.example.test'}, {'upstream': 'http://evil.test'}):
        cfg['admin_https_reservation'] = entry | changes
        with pytest.raises(ValueError):
            render(cfg)
