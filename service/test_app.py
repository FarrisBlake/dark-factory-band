import json
import unittest
from http.client import HTTPConnection
from threading import Thread
import time
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from app import Handler, run


class TestApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = 18080
        cls.server = None
        cls.thread = Thread(target=cls._run_server, daemon=True)
        cls.thread.start()
        time.sleep(0.5)

    @classmethod
    def _run_server(cls):
        from http.server import HTTPServer
        cls.server = HTTPServer(("", cls.port), Handler)
        cls.server.serve_forever()

    @classmethod
    def tearDownClass(cls):
        if cls.server:
            cls.server.shutdown()

    def _request(self, method: str, path: str):
        conn = HTTPConnection("localhost", self.port, timeout=2)
        conn.request(method, path)
        resp = conn.getresponse()
        body = resp.read().decode()
        conn.close()
        return resp.status, body

    def test_health_ok(self):
        status, body = self._request("GET", "/health")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data, {"status": "ok"})

    def test_add_ok(self):
        status, body = self._request("GET", "/add?a=1&b=2")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data, {"result": 3})

    def test_add_float(self):
        status, body = self._request("GET", "/add?a=1.5&b=2.5")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data, {"result": 4.0})

    def test_add_missing_param(self):
        status, body = self._request("GET", "/add?a=1")
        self.assertEqual(status, 400)
        data = json.loads(body)
        self.assertEqual(data, {"error": "invalid parameters"})

    def test_add_non_numeric(self):
        status, body = self._request("GET", "/add?a=foo&b=2")
        self.assertEqual(status, 400)
        data = json.loads(body)
        self.assertEqual(data, {"error": "invalid parameters"})

    def test_unknown_path(self):
        status, body = self._request("GET", "/unknown")
        self.assertEqual(status, 404)
        data = json.loads(body)
        self.assertEqual(data, {"error": "not found"})


if __name__ == "__main__":
    unittest.main()
