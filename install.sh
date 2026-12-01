#!/bin/sh
set -eu

SOURCE_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DATA_DIR=${XDG_DATA_HOME:-"$HOME/.local/share"}/deployment-agent
CONFIG_DIR=${XDG_CONFIG_HOME:-"$HOME/.config"}/deployment-agent
UNIT_DIR=${XDG_CONFIG_HOME:-"$HOME/.config"}/systemd/user
BIN_DIR=${HOME}/.local/bin

# Existing installations require a separately approved maintenance procedure.
# Stage-only never points at the live HOME/XDG directories and never invokes
# systemctl. A staged venv is NOT relocatable; rebuild at its final path.
MODE=${1:-}
case "$MODE" in
  --stage-only)
    [ "$#" -eq 2 ] || { echo "Usage: install.sh --stage-only ABSOLUTE_NEW_DIRECTORY" >&2; exit 2; }
    STAGE=$2
    case "$STAGE" in /*) ;; *) echo "Absolute staging path required" >&2; exit 2;; esac
    # Require a fresh directory under a private operator-owned staging parent.
    # Refuse live paths even when a runtime subdirectory does not yet exist.
    PARENT=$(CDPATH= cd -- "$(dirname -- "$STAGE")" && pwd -P) || exit 2
    STAGE=$PARENT/$(basename -- "$STAGE")
    [ "$(stat -c %u -- "$PARENT")" = "$(id -u)" ] && [ "$(stat -c %a -- "$PARENT")" = 700 ] || { echo "Staging parent must be owner-private (0700)" >&2; exit 2; }
    for live in "$DATA_DIR" "$CONFIG_DIR" "$UNIT_DIR" "$BIN_DIR"; do
      LIVE=$(realpath -m -- "$live") || exit 2
      case "$STAGE/" in "$LIVE/"*) echo "Staging inside live installation refused" >&2; exit 2;; esac
    done
    # mkdir creates the private directory atomically; require a fresh target.
    # Do not accept existing directories, including symlinks.
    umask 077
    mkdir -m 0700 -- "$STAGE" || exit 2
    STAGE=$(CDPATH= cd -- "$STAGE" && pwd -P)
    DATA_DIR=$STAGE/runtime
    CONFIG_DIR=$STAGE/config
    UNIT_DIR=$STAGE/units
    BIN_DIR=$STAGE/bin
    ;;
  --install-inactive)
    [ "$#" -eq 1 ] || exit 2
    echo "Inactive installation still writes live files; use only in approved maintenance." >&2
    # Deliberately do not expose a live-write mode until the release/rollback
    # gate is implemented. This argument is reserved for that future path.
    exit 2
    ;;
  "")
    [ "$#" -eq 0 ] || exit 2
    if [ -e "$DATA_DIR" ] || [ -L "$DATA_DIR" ] || [ -e "$CONFIG_DIR" ] || [ -L "$CONFIG_DIR" ]; then
      echo "Existing installation: use --stage-only and the controlled release procedure." >&2
      exit 2
    fi
    ;;
  *) echo "Usage: install.sh [--stage-only ABSOLUTE_NEW_DIRECTORY]" >&2; exit 2;;
esac

mkdir -p "$DATA_DIR" "$CONFIG_DIR" "$UNIT_DIR" "$BIN_DIR"
install -m 0755 "$SOURCE_DIR/deploy_agent.py" "$DATA_DIR/deploy_agent.py"
install -m 0755 "$SOURCE_DIR/github_ci.py" "$DATA_DIR/github_ci.py"
install -m 0755 "$SOURCE_DIR/github_ci.py" "$BIN_DIR/uda-trigger-ci"
install -m 0755 "$SOURCE_DIR/dashboard.py" "$DATA_DIR/dashboard.py"
install -m 0755 "$SOURCE_DIR/home.py" "$DATA_DIR/home.py"
install -m 0644 "$SOURCE_DIR/portal_auth.py" "$DATA_DIR/portal_auth.py"
install -m 0644 "$SOURCE_DIR/repo_visibility.py" "$DATA_DIR/repo_visibility.py"
install -m 0755 "$SOURCE_DIR/proxy_config.py" "$DATA_DIR/proxy_config.py"
install -m 0755 "$SOURCE_DIR/proxy_migration_agent.py" "$DATA_DIR/proxy_migration_agent.py"
install -m 0755 "$SOURCE_DIR/router_mapping.py" "$DATA_DIR/router_mapping.py"
install -m 0644 "$SOURCE_DIR/ui_groups.py" "$DATA_DIR/ui_groups.py"
# Keep the installed non-Git runtime in sync with the source modules used by
# dashboard.py and deploy_agent.py. Do not enable V2 installation by copying
# modules: review-only V2 endpoints retain their independent approval gates.
for module in \
  approval_centre.py approval_identity.py deployment_reporting.py \
  onboarding.py onboarding_adapter.py onboarding_build.py onboarding_install.py \
  onboarding_journal.py onboarding_preflight.py onboarding_private.py \
  onboarding_recovery.py onboarding_registry.py onboarding_release.py \
  onboarding_transaction.py onboarding_v2.py onboarding_v2_approval.py \
  onboarding_v2_host_readiness.py onboarding_v2_multiservice.py \
  onboarding_v2_recovery_journal.py onboarding_v2_recovery_preflight.py \
  onboarding_v2_runtime_profiles.py onboarding_v2_systemd_verify.py \
  onboarding_v2_ubuntu_preflight.py onboarding_v2_unit_renderer.py \
  onboarding_v2_unit_sandbox.py onboarding_v2_worker_rehearsal.py \
  onboarding_worker_policy.py uda_manifest_v2_validate.py
do
  install -m 0644 "$SOURCE_DIR/$module" "$DATA_DIR/$module"
done
# Dashboard inventory imports these source-only review modules at runtime.
# They remain inspection-only; no validator commands are executed by install.
mkdir -p "$DATA_DIR/tools"
install -m 0644 "$SOURCE_DIR/tools/validate_v2_only.py" \
  "$SOURCE_DIR/tools/v2_design_holds.py" \
  "$SOURCE_DIR/tools/validate_v2_fleet.py" "$DATA_DIR/tools/"
mkdir -p "$DATA_DIR/schemas"
install -m 0644 "$SOURCE_DIR/schemas/uda-manifest-v1.schema.json" \
  "$SOURCE_DIR/schemas/uda-manifest-v2.schema.json" "$DATA_DIR/schemas/"
mkdir -p "$DATA_DIR/templates"
install -m 0644 "$SOURCE_DIR/templates/onboarding.html" \
  "$SOURCE_DIR/templates/approvals.html" "$DATA_DIR/templates/"
install -m 0644 "$SOURCE_DIR/templates/applications.html" "$SOURCE_DIR/templates/application_settings.html" "$SOURCE_DIR/templates/shortcut_settings.html" "$DATA_DIR/templates/"
install -m 0644 "$SOURCE_DIR/templates/dashboard.html" "$DATA_DIR/templates/dashboard.html"
install -m 0644 "$SOURCE_DIR/templates/home.html" "$DATA_DIR/templates/home.html"
install -m 0644 "$SOURCE_DIR/templates/portal_form.html" "$DATA_DIR/templates/portal_form.html"
install -m 0644 "$SOURCE_DIR/templates/portal_users.html" "$DATA_DIR/templates/portal_users.html"
install -m 0644 "$SOURCE_DIR/templates/portal_user_detail.html" "$DATA_DIR/templates/portal_user_detail.html"
install -m 0644 "$SOURCE_DIR/templates/portal_user_invite.html" "$DATA_DIR/templates/portal_user_invite.html"
install -m 0644 "$SOURCE_DIR/templates/groups.html" "$DATA_DIR/templates/groups.html"
mkdir -p "$DATA_DIR/static"
install -m 0644 "$SOURCE_DIR/static/home.css" "$SOURCE_DIR/static/home.js" "$SOURCE_DIR/static/group-filter.js" "$DATA_DIR/static/"
python3 -m venv "$DATA_DIR/venv"
"$DATA_DIR/venv/bin/pip" install -q -r "$SOURCE_DIR/requirements.txt"
install -m 0644 "$SOURCE_DIR/systemd/deployment-agent.service" "$UNIT_DIR/deployment-agent.service"
install -m 0644 "$SOURCE_DIR/systemd/deployment-agent.timer" "$UNIT_DIR/deployment-agent.timer"
install -m 0644 "$SOURCE_DIR/systemd/deployment-agent-dashboard.service" "$UNIT_DIR/deployment-agent-dashboard.service"
install -m 0644 "$SOURCE_DIR/systemd/deployment-agent-home.service" "$UNIT_DIR/deployment-agent-home.service"
install -m 0644 "$SOURCE_DIR/systemd/uda-proxy-migration.service" "$UNIT_DIR/uda-proxy-migration.service"
install -m 0644 "$SOURCE_DIR/systemd/uda-proxy-migration.timer" "$UNIT_DIR/uda-proxy-migration.timer"
if [ ! -f "$CONFIG_DIR/config.json" ]; then
  install -m 0600 "$SOURCE_DIR/config.example.json" "$CONFIG_DIR/config.json"
  echo "Created $CONFIG_DIR/config.json; edit it before enabling the timer."
fi
if [ "$MODE" = "--stage-only" ]; then
  echo "Staged runtime and dependencies: $STAGE"
  echo "No service actions performed; staged venv is not relocatable."
  exit 0
fi
systemctl --user daemon-reload
systemctl --user enable --now deployment-agent-dashboard.service
systemctl --user enable --now uda-proxy-migration.timer
echo "Installed. Run a dry check before enabling:"
echo "$DATA_DIR/deploy_agent.py --config $CONFIG_DIR/config.json --dry-run"
echo "Then enable with: systemctl --user enable --now deployment-agent.timer"
echo "Dashboard: http://SERVER:5030 (username admin; password is dashboard_token in config.json)"

echo "Optional application home: systemctl --user enable --now deployment-agent-home.service"
echo "Application home URL: http://SERVER:5048 (check that the port is free first)"
