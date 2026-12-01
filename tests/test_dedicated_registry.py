import json
import pytest
import home
from deploy_agent import load_config, DeployError

@pytest.fixture
def config(tmp_path):
    entry = dict(name="terminalbridge", enabled=True, proxy_enabled=True,
                 proxy_dedicated_host="terminal.example.test", repo_path="/private/terminalbridge",
                 branch="main", deployment_enabled=False, auto_deploy=False,
                 restart_command=["/usr/bin/false"], app_url="http://127.0.0.1:17862/",
                 health_url="http://127.0.0.1:17862/health", allowed_groups=["Terminal"],
                 proxy_assertion={"header":"X-TerminalBridge-Assertion","environment":"TERMINALBRIDGE_PROXY_ASSERTION"})
    return dict(public_base_url="https://portal.example.test", portal_auth_enabled=True,
                portal_secret_key="test-secret", identity_db=str(tmp_path/"identity.db"),
                applications=[entry])

def write(tmp_path, config):
    path=tmp_path/"config.json"
    path.write_text(json.dumps(config))
    return path

def test_registry_accepts_external_service(tmp_path,config):
    assert load_config(write(tmp_path,config))==config

@pytest.mark.parametrize("change",[
    {"auto_deploy":True}, {"deployment_enabled":True}, {"service_unit":"unsafe.service"},
    {"restart_command":["true"]}, {"proxy_dedicated_host":"portal.example.test"},
    {"health_url":"http://127.0.0.1:9000/health"}, {"proxy_assertion":{}},
])
def test_registry_rejects_unsafe_configuration(tmp_path,config,change):
    config["applications"][0].update(change)
    with pytest.raises(DeployError):
        load_config(write(tmp_path,config))

def test_card_dedicated_and_unpublished(config):
    cards=home.application_cards(config,"portal.example.test",{"Terminal"})
    assert cards[0]["url"]=="https://terminal.example.test/apps/terminalbridge/"
    config["applications"][0]["proxy_enabled"]=False
    assert home.application_cards(config,"portal.example.test",{"Terminal"})==[]

def test_auth_identity_and_revocation(tmp_path,config):
    path=write(tmp_path,config)
    db=home.connect(tmp_path/"identity.db")
    db.execute("INSERT INTO users(email,password_hash,verified,groups_json,is_admin,created_at) VALUES (?,?,?,?,?,?)",
               ("operator@example.com","unused",1,'["Terminal"]',0,1))
    db.commit()
    db.close()
    client=home.create_app(path).test_client()
    headers={"X-UDA-App":"terminalbridge","X-UDA-User":"forged@example.com",
             "X-Forwarded-Uri":"/apps/terminalbridge/"}
    assert client.get("/auth/check",headers=headers).status_code==302
    with client.session_transaction() as session:
        session["user"]="operator@example.com"
    response=client.get("/auth/check",headers=headers)
    assert response.status_code==204
    assert response.headers["X-UDA-User"]=="operator@example.com"
    config["applications"][0]["proxy_enabled"]=False
    write(tmp_path,config)
    assert client.get("/auth/check",headers=headers).status_code==403

def test_https_cookie_scope(tmp_path,config):
    client=home.create_app(write(tmp_path,config)).test_client()
    response=client.get("/login",base_url="https://terminal.example.test")
    cookie=response.headers["Set-Cookie"]
    assert "Secure" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie
    assert "Domain=" not in cookie
