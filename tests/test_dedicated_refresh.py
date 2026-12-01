import json
from pathlib import Path
from unittest.mock import patch
import pytest
from proxy_config import render
from proxy_migration_agent import candidate_reason, publish
from deploy_agent import load_config

def fixture():
    return {"public_base_url":"https://portal.example.test","portal_auth_enabled":True,
            "applications":[{"name":"terminalbridge","enabled":True,"proxy_enabled":True,
                "proxy_dedicated_host":"terminal.example.test","repo_path":"/unused",
                "branch":"main","deployment_enabled":False,"auto_deploy":False,
                "restart_command":["/usr/bin/false"],"app_url":"http://127.0.0.1:17862/",
                "health_url":"http://127.0.0.1:17862/health",
                "proxy_assertion":{"header":"X-TerminalBridge-Assertion","environment":"TERMINALBRIDGE_PROXY_ASSERTION"}}]}

@pytest.mark.parametrize("app",[{"name":"terminalbridge"},{"name":"other","proxy_dedicated_host":"terminal.example.test"}])
def test_automatic_migration_refuses_before_repo_access(app):
    with patch("proxy_migration_agent.git",side_effect=AssertionError("Git must not run")):
        assert candidate_reason(app)==(False,"dedicated ingress requires explicit approval")

@pytest.mark.parametrize("dry_run",[True,False])
def test_direct_publish_refuses_before_validation(dry_run):
    with patch("proxy_migration_agent.validate_candidate",side_effect=AssertionError("Must not validate")):
        with pytest.raises(RuntimeError,match="explicit approval"):
            publish(Path("/unused"),fixture(),"terminalbridge",dry_run)

def test_registry_roundtrip_preserves_dedicated_site(tmp_path):
    config=fixture()
    path=tmp_path/"registry.json"
    path.write_text(json.dumps(config))
    first=render(load_config(path))
    assert first==render(load_config(path))
    assert "terminal.example.test {" in first
    assert "{$TERMINALBRIDGE_PROXY_ASSERTION}" in first
    config["applications"][0]["proxy_enabled"]=False
    path.write_text(json.dumps(config))
    assert "terminal.example.test {" not in render(load_config(path))
    assert "/apps/terminalbridge" not in render(load_config(path))
