import json
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

from aura_web.server import Handler


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=5) as res:
            return res.status, res.headers, res.read().decode()

    def post_a2a(self, body):
        req = urllib.request.Request(
            self.base + "/a2a", method="POST",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as res:
            return json.loads(res.read())

    def test_health_card_discover_and_page(self):
        status, _, body = self.get("/health")
        self.assertEqual((status, json.loads(body)["agent"]), (200, "aura"))
        _, headers, body = self.get("/agent-card.json")
        self.assertEqual(json.loads(body)["id"], "aura")
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), "*")
        _, _, body = self.get("/discover")
        self.assertEqual(json.loads(body)["agents"][0]["id"], "aura")
        _, _, body = self.get("/")
        self.assertIn("Accelerated Ultimate Robotic Agent", body)

    def test_a2a_approval_flow_over_http(self):
        msg = {"type": "task.request", "from": "judge-1", "to": "aura",
               "capability": "memory.write",
               "payload": {"text": "judges were here", "source": "judge-1"}}
        blocked = self.post_a2a({"message": msg, "approved": False})
        self.assertEqual(blocked["payload"]["status"], "approval_required")
        approved = self.post_a2a({"message": msg, "approved": True})
        self.assertEqual(approved["payload"]["status"], "ok")


if __name__ == "__main__":
    unittest.main()
