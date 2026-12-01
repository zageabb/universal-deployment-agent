import unittest
from proxy_config import render

class SharedTerminalTests(unittest.TestCase):
    def setUp(self):
        self.app = dict(name="terminalbridge", enabled=True, proxy_enabled=True,
                        proxy_terminal_shared_origin=True, proxy_shared_origin_risk_accepted=True,
                        proxy_preserve_prefix=True, deployment_enabled=False, auto_deploy=False,
                        restart_command=["/usr/bin/false"], app_url="http://127.0.0.1:17862/",
                        health_url="http://127.0.0.1:17862/health",
                        proxy_assertion={"header":"X-TerminalBridge-Assertion",
                                         "environment":"TERMINALBRIDGE_PROXY_ASSERTION"})
        self.config = dict(public_base_url="https://tanyaanne.ddns.net",
                           portal_auth_enabled=True, applications=[self.app])

    def test_explicit_routes(self):
        result = render(self.config)
        self.assertEqual(result.count("tanyaanne.ddns.net {"),1)
        self.assertIn("handle /apps/terminalbridge/* {",result)
        line = next(x for x in result.splitlines() if "@tbAllowed path " in x)
        self.assertEqual(set(line.split()[2:]),{"/apps/terminalbridge/"+x for x in
            ("","token","ws","inventory","session-switch","session-create","session-rename","session-close")})
        self.assertIn("respond 404",result)
        self.assertLess(result.index("request_header -X-UDA-User"),result.index("forward_auth"))
        self.assertLess(result.index("respond @tbBadOrigin 403"),result.index("forward_auth"))
        self.assertIn("not header Origin https://tanyaanne.ddns.net",result)
        self.assertIn("header_up -Cookie",result)
        self.assertIn("header_up -Authorization",result)

    def test_websocket_upgrade_is_removed_only_from_auth_subrequest(self):
        for profile in ("shared", "dedicated"):
            with self.subTest(profile=profile):
                app = dict(self.app)
                if profile == "dedicated":
                    del app["proxy_terminal_shared_origin"]
                    app["proxy_dedicated_host"] = "terminal.example.test"
                site = render(dict(self.config, applications=[app]))
                _, auth = site.split("forward_auth 127.0.0.1:5048 {", 1)
                auth = auth.split("}", 1)[0]
                for header in ("Connection", "Upgrade"):
                    directive = f"header_up -{header}"
                    self.assertIn(directive, [line.strip() for line in auth.splitlines()])
                    self.assertEqual(site.count(directive), 1)
                    self.assertNotIn(f"request_header -{header}", site)

    def test_missing_risk_acceptance(self):
        self.app["proxy_shared_origin_risk_accepted"]=False
        with self.assertRaises(ValueError): render(self.config)

    def test_missing_profile(self):
        del self.app["proxy_terminal_shared_origin"]
        with self.assertRaises(ValueError): render(self.config)

    def test_no_auth(self):
        self.config["portal_auth_enabled"]=False
        with self.assertRaises(ValueError): render(self.config)

    def test_disabled(self):
        self.app["enabled"]=False
        self.assertNotIn("/apps/terminalbridge",render(self.config))

    def test_invalid_target_and_lifecycle(self):
        for key,value in (("app_url","http://127.0.0.1:22/"),("deployment_enabled",True),
                          ("auto_deploy",True),("proxy_preserve_prefix",False),
                          ("restart_command",["true"]),("service_unit","test.service")):
            with self.subTest(key=key):
                original=dict(self.app)
                self.app[key]=value
                with self.assertRaises(ValueError): render(self.config)
                self.app.clear(); self.app.update(original)

    def test_conflicting_profile(self):
        self.app["proxy_dedicated_host"]="terminal.example.test"
        with self.assertRaises(ValueError): render(self.config)

    def test_slug_collision(self):
        self.config["applications"].append(dict(name="other",proxy_slug="terminalbridge",enabled=True,proxy_enabled=True))
        with self.assertRaises(ValueError): render(self.config)

    def test_other_application_unchanged(self):
        other=dict(name="other",enabled=True,proxy_enabled=True,app_url="http://127.0.0.1:9000/")
        baseline=render(dict(self.config,applications=[other]))
        combined=render(dict(self.config,applications=[other,self.app]))
        self.assertIn(baseline.split("  handle {")[0],combined)
