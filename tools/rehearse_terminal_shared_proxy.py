"""Read-only registry and Caddy adaptation rehearsal. Never reload Caddy."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deploy_agent import load_config, validate_dedicated_proxies
from proxy_config import render, shared_terminal_route

class RehearsalError(ValueError):
    """Fixed diagnostic text safe for operator output."""

def rehearse(config, preview):
    if config.get("public_base_url","").rstrip("/") != "https://tanyaanne.ddns.net":
        raise RehearsalError("Unexpected canonical origin")
    if config.get("portal_auth_enabled") is not True:
        raise RehearsalError("Portal authentication must be enabled")
    if any(a.get("name") == "terminalbridge" for a in config["applications"]):
        raise RehearsalError("TerminalBridge already registered; review separately")
    if preview.get("enabled") is not False or preview.get("proxy_enabled") is not False or preview.get("proxy_shared_origin_risk_accepted") is not False:
        raise RehearsalError("Expected disabled, unaccepted preview")
    disabled = copy.deepcopy(config)
    disabled["applications"].append(copy.deepcopy(preview))
    try:
        validate_dedicated_proxies(disabled)
    except (ValueError, RuntimeError, TypeError, KeyError):
        raise RehearsalError("Disabled preview failed registry profile validation") from None
    try:
        baseline = render(config)
    except (ValueError, RuntimeError, TypeError, KeyError):
        raise RehearsalError("Existing registry failed baseline rendering") from None
    if render(disabled) != baseline:
        raise RehearsalError("Disabled preview changed routes")
    candidate = copy.deepcopy(disabled)
    app = candidate["applications"][-1]
    app.update(enabled=True, proxy_enabled=True, proxy_shared_origin_risk_accepted=True)
    try:
        validate_dedicated_proxies(candidate)
        generated = render(candidate)
    except (ValueError, RuntimeError, TypeError, KeyError):
        raise RehearsalError("Enabled candidate failed validation or rendering") from None
    block = "\n".join(shared_terminal_route(app, "https://tanyaanne.ddns.net"))+"\n"
    if generated.count(block) != 1 or generated.replace(block,"",1) != baseline:
        raise RehearsalError("Existing routes changed")
    return generated

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--registry",type=Path,required=True)
    parser.add_argument("--preview",type=Path,required=True)
    args = parser.parse_args()
    stage = "read live registry"
    try:
        before = hashlib.sha256(args.registry.read_bytes()).digest()
        stage = "validate live registry"
        config = load_config(args.registry)
        stage = "read disabled preview"
        preview = json.loads(args.preview.read_text())
        stage = "compare generated routes"
        generated = rehearse(config,preview)
        print("PASS: disabled preview leaves routes unchanged")
        print("PASS: candidate preserves all existing generated routes")
        stage = "adapt candidate using existing Caddy container"
        result = subprocess.run(["docker","exec","-i",
            "-e","TERMINALBRIDGE_PROXY_ASSERTION=disposable-placeholder",
            "uda-caddy","caddy","adapt","--config","/dev/stdin","--adapter","caddyfile"],
            input=generated,text=True,capture_output=True,timeout=30)
        if result.returncode:
            raise RehearsalError("Caddy adaptation failed")
        stage = "parse adapted JSON"
        adapted = json.loads(result.stdout)
        if not adapted.get("apps",{}).get("http",{}).get("servers"):
            raise RehearsalError("Missing HTTP servers")
        print("PASS: complete candidate Caddy adaptation")
        stage = "verify registry unchanged"
        if hashlib.sha256(args.registry.read_bytes()).digest() != before:
            raise RehearsalError("Registry changed concurrently")
        print("PASS: live registry unchanged")
        print("PASS: no Caddy reload or service changes requested")
        print("Rehearsal only; shared-origin risk acceptance simulated in memory, not authorized.")
    except RehearsalError as exc:
        raise SystemExit(f"FAIL: {stage}: {exc}; do not publish") from None
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, KeyError, TypeError) as exc:
        raise SystemExit(f"FAIL: {stage} ({type(exc).__name__}); do not publish") from None

if __name__ == "__main__":
    main()
