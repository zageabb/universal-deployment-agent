import unittest
from proxy_config import render

class DedicatedOriginTests(unittest.TestCase):
    def setUp(self):
        self.app = dict(name="terminalbridge",enabled=True,proxy_enabled=True,
                        proxy_dedicated_host="terminal.example.test",
                        app_url="http://127.0.0.1:17862/",
                        proxy_assertion={"header":"X-TerminalBridge-Assertion","environment":"TERMINALBRIDGE_PROXY_ASSERTION"})
        self.config = dict(public_base_url="https://portal.example.test",
                           portal_auth_enabled=True,applications=[self.app])

    def test_dedicated_route_only(self):
        result=render(self.config)
        shared,dedicated=result.split("terminal.example.test {",1)
        self.assertNotIn("/apps/terminalbridge",shared)
        self.assertIn("forward_auth 127.0.0.1:5048",dedicated)
        self.assertLess(dedicated.index("request_header -X-UDA-User"),dedicated.index("forward_auth"))
        self.assertIn("header_up X-TerminalBridge-Assertion {$TERMINALBRIDGE_PROXY_ASSERTION}",dedicated)

    def test_disabled_app(self):
        self.app["enabled"]=False
        self.assertNotIn("terminal.example.test",render(self.config))

    def test_invalid_host(self):
        for host in ("portal.example.test","https://terminal.example.test","evil.test {","127.0.0.1","a..test","*.test"):
            with self.subTest(host=host):
                self.app["proxy_dedicated_host"]=host
                with self.assertRaises(ValueError):
                    render(self.config)

    def test_auth_required(self):
        self.config["portal_auth_enabled"]=False
        with self.assertRaises(ValueError):
            render(self.config)

    def test_assertion_required(self):
        del self.app["proxy_assertion"]
        with self.assertRaises(ValueError):
            render(self.config)

    def test_duplicate_site(self):
        self.config["applications"].append(dict(self.app))
        with self.assertRaises(ValueError):
            render(self.config)

    def test_legacy_routes_preserved(self):
        legacy=dict(name="legacy",enabled=True,proxy_enabled=True,app_url="http://127.0.0.1:9000/")
        self.config["applications"]=[legacy]
        baseline=render(self.config)
        self.config["applications"].append(self.app)
        self.assertTrue(render(self.config).startswith(baseline))

    def test_wrong_upstream(self):
        self.app["app_url"]="http://127.0.0.1:22/"
        with self.assertRaises(ValueError):
            render(self.config)
