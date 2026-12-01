# Registry reference and onboarding

The registry is JSON. Its top level contains host-wide paths and an `applications` array.

## Top-level fields

| Field | Required | Description |
|---|---:|---|
| `applications` | Yes | Application allowlist |
| `groups` | No | Ordered managed group names used by the 5030 and 5048 navigation; the 5030 Manage groups page maintains this list |
| `lock_file` | No | Cross-process lock; defaults to `/tmp/deployment-agent.lock` |
| `log_file` | No | Rotating operational log |

## Application fields

| Field | Required | Description |
|---|---:|---|
| `name` | Yes | Unique log and result identifier |
| `enabled` | No | Whether the application is active in UDA; defaults to false. The dashboard Archive action sets this false and stops/disables its configured service and scheduled jobs. Restore sets it true and starts/enables them. |
| `auto_deploy` | No | Whether clean updates may be applied; defaults to false |
| `deployment_enabled` | No | Set false for service-only legacy apps that should skip all Git inspection and deployment |
| `repo_path` | Yes | Absolute or home-relative Git checkout path |
| `repo_visibility` | No | Offline fallback for GitHub visibility lookup: `public` or `private` |
| `branch` | Yes | Local and `origin` branch to follow |
| `restart_command` | Yes | Argument array used after update or rollback |
| `health_url` | Yes | HTTP endpoint that must return a successful response |
| `app_url` | No | Front-end URL for the home-page card; takes precedence over the health URL |
| `display_name` | No | Friendly application title on the home page |
| `group` | No | Operational group used by the 5030 development/server status filters; omitted entries appear under `Other` |
| `proxy_group` | No | Optional authenticated Application Home group and entitlement. When set, it overrides `allowed_groups` for portal/Caddy access and defaults visually to `group` when absent |
| `proxy_assertion` | No | Optional validated `header` and Caddy `environment` variable used to add a server-controlled assertion to the upstream request |
| `show_on_home` | No | Set false to omit a service from the home page; libraries are always omitted |
| `service_unit` | No | Valid systemd user `.service` unit exposed to authenticated dashboard start/stop/restart controls |
| `update_commands` | No | Ordered argument arrays executed in the repository |
| `rollback` | No | Restore the prior commit after failure; defaults to true |
| `git_timeout` | No | Fetch timeout in seconds; defaults to 120 |
| `command_timeout` | No | Per-update-command timeout; defaults to 300 |
| `restart_timeout` | No | Restart-command timeout; defaults to 60 |
| `health_timeout` | No | Total health polling window; defaults to 30 |
| `environment_file` | No | Default protected environment file inherited by scheduled jobs |
| `scheduled_jobs` | No | Declarative scheduled oneshot jobs; defaults to an empty list |

### Managing groups

Open the authenticated dashboard on port 5030 and choose **Manage groups**. The interface can create, rename, reorder, and delete groups, assign every registered application's operational UDA group, and optionally assign a separate portal group. Group changes are written atomically to the same registry used by the deployment agent and the 5048 Application Home.

For backward compatibility, published applications without `proxy_group` continue
to authorize with `allowed_groups`. Once `proxy_group` is set, that group becomes
both the portal placement and Caddy entitlement, ensuring the card and protected
route use the same policy. For example, an app can remain in the `Development`
UDA group while appearing in and being accessible to `Personal` users:

```json
{
  "group": "Development",
  "proxy_group": "Personal",
  "proxy_enabled": true,
  "allowed_groups": ["Legacy group ignored while proxy_group is set"]
}
```

Administrators can grant individual applications from the portal user detail or
invitation page. These assignments are stored in the identity database rather
than the deployment registry. Effective access is the union of group-derived and
directly assigned applications; assigning an application to one user does not
remove or limit assignments to other users. Caddy's `/auth/check` uses the same
combined decision as Application Home.

Applications that independently verify the trusted proxy may declare a
server-controlled assertion without placing its secret in the registry:

```json
"proxy_assertion": {
  "header": "X-Example-Proxy-Secret",
  "environment": "EXAMPLE_PROXY_SECRET"
}
```

Supply the named variable to Caddy through a protected environment file. The
generated route overwrites that request header, so clients cannot choose the
asserted value.

The top-level `groups` array stores display order. Existing application-level `group` values are imported automatically when the management page is first used, so older registries remain compatible. `Other` is reserved as the fallback for unassigned applications. Deleting a managed group removes that assignment from its applications, which moves them to `Other`.

Commands are arrays rather than shell strings. Shell expansion, pipes, redirects, command substitution, and implicit environment interpolation are not performed.

### Repository visibility lookup

The dashboard and launcher read each GitHub checkout's `origin` and request its
current visibility from the GitHub repository API each time they build the
application list. Public repositories can be read without authentication.
Private repositories require a GitHub API token available to the web services
as `UDA_GITHUB_TOKEN` (or `GH_TOKEN`). Use a fine-grained token restricted to
the required repositories with read-only repository metadata permission. Keep
it in a protected service environment file outside the checkout, such as the
existing `~/.config/deployment-agent/portal.env`, with mode `0600`; never put
the token in the registry. If lookup is unavailable, UDA uses `repo_visibility`
as a fallback and otherwise omits the indicator.

See [Scheduled application jobs](scheduled-jobs.md) for the job schema,
supported schedule types, lifecycle, and LedgerOne example.

When `service_unit` is configured, the authenticated dashboard may run only `systemctl --user start`, `stop`, or `restart` for that exact validated unit. It does not accept arbitrary service names or commands from requests. Mutating dashboard requests also require the form token provided by the authenticated dashboard. Refresh the page after restarting the dashboard to obtain a new token. Service actions use the deployment lock and return HTTP 409 while a deployment or another service action is running.

## Onboarding checklist

1. Ensure the application has a dedicated Git repository and deployment branch.
2. Move databases, uploads, logs, prompts edited at runtime, generated assets, and `.env` files outside the checkout or add appropriate ignore rules.
3. Confirm `git status --porcelain` is empty.
4. Create a systemd user service with a stable working directory and environment file.
5. Add a reliable health endpoint that checks application readiness without changing state.
6. Add the application with `enabled: true` and `auto_deploy: false`.
7. Run a dry check and inspect the reported commits.
8. Test the restart command manually.
9. Test the health URL locally on the server.
10. Set `auto_deploy: true` and run one real-mode check.

## Update commands

Only add deterministic, non-interactive commands. For example:

```json
"update_commands": [
  ["/home/example/venv/bin/pip", "install", "-r", "requirements.txt"],
  ["/home/example/venv/bin/python", "manage.py", "migrate"]
]
```

Commands run after the Git fast-forward and before restart. A failure triggers rollback when enabled.

## Monitor-only mode

Use monitor-only mode for legacy or locally modified applications:

```json
"enabled": true,
"auto_deploy": false
```

The agent still fetches GitHub and reports whether an update exists. It never changes files or restarts that application.

## Python Git dependencies and libraries

Set `python` to the absolute path of the application's dedicated virtualenv
interpreter. The agent runs `python -m pip install --upgrade --force-reinstall -r requirements.txt` on every
application revision change, before `update_commands`. `requirements` can override
the filename. Remove the equivalent pip command from `update_commands`; retain
migrations and other setup commands in their existing order. The requirements file
is authoritative: pinned Git revisions are installed by pip, including when the
package version itself has not changed. There is no shared Research Core checkout,
PYTHONPATH override, submodule, or automatic consumer update on library pushes.

Each consumer must use a separate virtualenv. Do not point multiple applications
at the same environment when they may pin different library revisions. Git,
Python's venv support, pip, and outbound HTTPS to GitHub and the package index are
required. Public Git dependencies do not require a PAT.

A failed update restores the previous source when rollback is enabled. For entries
with `python`, it also reinstalls the previous requirements before any recovery
restart. Failures before restart leave the existing process running. If restoring
dependencies fails, no recovery restart occurs and both errors are reported.
In-place pip installation is not transactional; the running process may still be
affected by partially changed dependencies. This does not roll back databases or
remove extra packages introduced by a failed update. Existing virtualenvs are never
deleted. Legacy command-only entries cannot restore dependency state automatically.

Successful deployments report interpreter/environment, installed Research Core
version and PEP 610 Git commit, service state, TCP port reachability, and health
result. Diagnostic collection errors do not roll back a healthy deployment.

For a library use `kind: "library"` and explicit `update_commands` that install and
test it in its own environment. `restart_command` and `health_url` are unnecessary;
no service is started and no port is allocated. For example:

```json
{
  "name": "research-core",
  "kind": "library",
  "enabled": true,
  "auto_deploy": true,
  "repo_path": "/home/example/research-core",
  "branch": "main",
  "update_commands": [
    ["/home/example/research-core/.venv/bin/python", "-m", "pip", "install", ".", "pytest"],
    ["/home/example/research-core/.venv/bin/python", "-m", "pytest", "-q"]
  ]
}
```

Create this library checkout and environment once before registration. Keep it
outside consumer source directories. Library validation failure restores source;
its validation environment is disposable and is reinstalled on the next attempt.

Ubuntu pip 22.0.2 retained the old same-version Git package even with `--upgrade`
in an integration test. `--force-reinstall` ensures the selected revision is
actually installed. This reinstalls the requirements set on each application
update and may select newer versions within unpinned constraints; use pinned
requirements where reproducibility is required.

`examples/ollama-chat/research-core-consumers.json` shows the three consumer
entries. Merge entries into the existing registry; do not replace unrelated
applications or credentials. Existing shared-environment services need a one-time
interpreter and PATH change to their app's `.venv` after dependencies are installed
and checked. Preserve all startup arguments, working directories, environment
files, ports, and timers, including Internet Pricing's ingestion service.

Run `python3 -m pytest -q` from the repository root. The optional real-pip test
`python3 tests/check_git_pin.py` creates temporary local Git commits with the same
package version, tests SHA A → B → A in a disposable virtualenv, and requires
package-index access for wheel. It does not modify application repositories.

## Service-only mode

Legacy applications without a Git checkout can still use dashboard health and service controls:

```json
"enabled": true,
"deployment_enabled": false,
"auto_deploy": false
```

The recurring agent records `service_only` and performs no Git operations for that application.

## Dedicated proxy origin (experimental)
`proxy_dedicated_host` is an opt-in lowercase unique DNS hostname, separate from public_base_url. Initial supported profile is TerminalBridge only, with fixed loopback gateway http://127.0.0.1:17862/ and proxy_assertion header X-TerminalBridge-Assertion / environment TERMINALBRIDGE_PROXY_ASSERTION. Requires portal_auth_enabled. Enabled/published entries render a separate site rather than a shared path; the home card links to that site. Disabled dedicated entries are denied by auth_check. No service_unit or automated deployment for root-managed external system services. Candidate not approved for production: validate installed Caddy configuration, portal login/session cookies, header forgery, hostname/TLS, entitlement, gateway origin, live revocation and refresh durability. No production configuration changes required for unit tests.

Dedicated registry validation requires deployment_enabled=false, auto_deploy=false, restart_command=["/usr/bin/false"] (required legacy service field, intentionally non-operational), no service_unit, scheduled jobs or update commands, and health_url=http://127.0.0.1:17862/health. Validation applies even to unpublished entries, except portal authentication need only be active when publishing. Unpublished dedicated cards are hidden. Existing RequestSchemeSessionInterface sets Secure for HTTPS; verify actual proxy behaviour separately. Existing connections remain subject to the gateway lifetime; the disabled-app guard applies to new auth checks.
