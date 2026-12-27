"""Test token writes with an in-memory upstream."""
import unittest
from unittest.mock import patch

from guard import app


class GroupTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        patcher = patch("guard.requests.Session")
        self.addCleanup(patcher.stop)
        self.session = patcher.start().return_value.__enter__.return_value
        self.session.get.return_value.json.return_value = {
            "success": True,
            "data": {"default": "Default", "local": "Local"},
        }
        reply = self.session.request.return_value
        reply.content = b"{}"
        reply.status_code = 200
        reply.headers = {}

    def test_default(self):
        response = self.client.post("/api/token/", json={"name": "test"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.session.request.call_args.kwargs["json"]["group"], "default")

    def test_blocked(self):
        for body in ({"group": "internal"}, {"group": "medical"},
                     {"group": "auto", "auto_groups": ["local", "medical"]}):
            with self.subTest(body=body):
                self.assertEqual(self.client.put("/api/token/", json=body).status_code, 403)
        self.session.request.assert_not_called()

    def test_authorized(self):
        self.session.get.return_value.json.return_value["data"]["medical"] = "Medical"
        body = {"group": "medical"}
        self.assertEqual(self.client.put("/api/token/", json=body).status_code, 200)
        self.assertEqual(self.session.request.call_args.kwargs["json"], body)

    def test_unavailable(self):
        self.session.get.return_value.ok = False
        self.session.get.return_value.status_code = 503
        response = self.client.post("/api/token/", json={"group": "local"})
        self.assertEqual(response.status_code, 503)
        self.session.request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
