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

def rehearse(config, preview):
    if config.get("public_base_url","").rstrip("/") != "https://tanyaanne.ddns.net":
        raise ValueError("Unexpected canonical origin")
    if config.get("portal_auth_enabled") is not True:
        raise ValueError("Portal authentication must be enabled")
    if any(a.get("name") == "terminalbridge" for a in config["applications"]):
        raise ValueError("TerminalBridge already registered; review separately")
    if preview.get("enabled") is not False or preview.get("proxy_enabled") is not False or preview.get("proxy_shared_origin_risk_accepted") is not False:
        raise ValueError("Expected disabled, unaccepted preview")
    disabled = copy.deepcopy(config)
    disabled["applications"].append(copy.deepcopy(preview))
    validate_dedicated_proxies(disabled)
    baseline = render(config)
    if render(disabled) != baseline:
        raise ValueError("Disabled preview changed routes")
    candidate = copy.deepcopy(disabled)
    app = candidate["applications"][-1]
    app.update(enabled=True, proxy_enabled=True, proxy_shared_origin_risk_accepted=True)
    validate_dedicated_proxies(candidate)
    generated = render(candidate)
    block = "\n".join(shared_terminal_route(app, "https://tanyaanne.ddns.net"))+"\n"
    if generated.count(block) != 1 or generated.replace(block,"",1) != baseline:
        raise ValueError("Existing routes changed")
    return generated

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--registry",type=Path,required=True)
    parser.add_argument("--preview",type=Path,required=True)
    args = parser.parse_args()
    try:
        before = hashlib.sha256(args.registry.read_bytes()).digest()
        config = load_config(args.registry)
        preview = json.loads(args.preview.read_text())
        generated = rehearse(config,preview)
        print("PASS: disabled preview leaves routes unchanged")
        print("PASS: candidate preserves all existing generated routes")
        result = subprocess.run(["docker","exec","-i",
            "-e","TERMINALBRIDGE_PROXY_ASSERTION=disposable-placeholder",
            "uda-caddy","caddy","adapt","--config","/dev/stdin","--adapter","caddyfile"],
            input=generated,text=True,capture_output=True,timeout=30)
        if result.returncode:
            raise ValueError("Caddy adaptation failed")
        adapted = json.loads(result.stdout)
        if not adapted.get("apps",{}).get("http",{}).get("servers"):
            raise ValueError("Missing HTTP servers")
        print("PASS: complete candidate Caddy adaptation")
        if hashlib.sha256(args.registry.read_bytes()).digest() != before:
            raise ValueError("Registry changed concurrently")
        print("PASS: live registry unchanged")
        print("PASS: no Caddy reload or service changes requested")
        print("Rehearsal only; shared-origin risk acceptance simulated in memory, not authorized.")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        raise SystemExit("FAIL: rehearsal; inspect locally, do not publish") from None

if __name__ == "__main__":
    main()
