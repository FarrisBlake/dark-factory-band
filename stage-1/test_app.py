#!/usr/bin/env python3
"""Own tests for the stage-1 service, written from the spec."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
import urllib.error

PORT = 18741
BASE = f"http://127.0.0.1:{PORT}"


def call(method, path, body=None, token=None, key=None, headers=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    if key:
        req.add_header("Idempotency-Key", key)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        return e.code, (json.loads(raw) if raw else None)


RESET = {
    "teams": [{"team_id": "t1", "token": "team1tok"},
              {"team_id": "t2", "token": "team2tok"}],
    "deployments": [
        {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
        {"deployment_id": "d2", "team_id": "t2", "criticality": 5, "windows": [1]},
    ],
    "feed_token": "feedtok", "scanner_token": "scantok", "ops_token": "opstok",
}


class ServiceTest(unittest.TestCase):
    proc = None
    tmp = None

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.start()

    @classmethod
    def start(cls):
        env = dict(os.environ, PORT=str(PORT),
                   STATE_PATH=os.path.join(cls.tmp, "state.json"))
        cls.proc = subprocess.Popen(
            [sys.executable, os.path.join(os.path.dirname(__file__), "app.py")],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                s, _ = call("GET", "/health")
                if s == 200:
                    return
            except Exception:
                pass
            time.sleep(0.05)
        raise RuntimeError("service did not start")

    @classmethod
    def tearDownClass(cls):
        cls.proc.kill()
        cls.proc.wait()

    def setUp(self):
        s, _ = call("POST", "/_test/reset", RESET)
        self.assertEqual(s, 204)

    def release(self, pkg="libz", ver="1.0.0", day=0, key=None):
        return call("POST", "/releases", {"package": pkg, "version": ver, "day": day},
                    token="feedtok", key=key or f"rel-{pkg}-{ver}-{day}")

    def advisory(self, aid="A1", pkg="libz", day=3, sev=75, like=120, key=None,
                 ranges=None):
        return call("POST", "/advisories",
                    {"advisory_id": aid, "package": pkg,
                     "ranges": ranges or [{"introduced": "1.0.0", "fixed": "1.2.0"}],
                     "severity": sev, "likelihood": like, "day": day},
                    token="feedtok", key=key or f"adv-{aid}")

    def scan(self, dep="d1", day=4, pkgs=None, key=None):
        return call("POST", f"/deployments/{dep}/scans",
                    {"day": day, "packages": pkgs if pkgs is not None
                     else [{"package": "libz", "version": "1.0.0"}]},
                    token="scantok", key=key or f"scan-{dep}-{day}-{len(pkgs or [])}")

    # ---- auth / validation order
    def test_auth(self):
        s, b = call("GET", "/summary")
        self.assertEqual((s, b["error"]["code"]), (401, "unauthenticated"))
        s, b = call("GET", "/summary", token="nope")
        self.assertEqual(s, 401)
        s, b = call("GET", "/summary", token="feedtok")
        self.assertEqual((s, b["error"]["code"]), (403, "forbidden"))
        s, _ = call("GET", "/summary", token="opstok")
        self.assertEqual(s, 200)

    def test_validation(self):
        s, b = self.release(ver="01.0.0")
        self.assertEqual((s, b["error"]["code"]), (422, "validation_failed"))
        s, _ = call("POST", "/releases",
                    {"package": "libz", "version": "1.0.0", "day": 0, "extra": 1},
                    token="feedtok", key="x1")
        self.assertEqual(s, 422)
        s, _ = call("POST", "/releases",
                    {"package": "Libz", "version": "1.0.0", "day": 0},
                    token="feedtok", key="x2")
        self.assertEqual(s, 422)
        s, _ = call("POST", "/releases",
                    {"package": "libz", "version": "1.0.0", "day": True},
                    token="feedtok", key="x3")
        self.assertEqual(s, 422)
        s, _ = call("POST", "/releases",
                    {"package": "libz", "version": "1.0.0", "day": 0},
                    token="feedtok")  # no idempotency key
        self.assertEqual(s, 422)

    def test_reset_invalid_unchanged(self):
        self.release()
        bad = dict(RESET, teams=[{"team_id": "t1", "token": "feedtok"}])
        s, _ = call("POST", "/_test/reset", bad)
        self.assertEqual(s, 422)
        s, b = call("GET", "/summary", token="opstok")
        self.assertEqual(s, 200)  # old state intact

    # ---- releases / advisories / exposures
    def test_exposure_lifecycle(self):
        self.assertEqual(self.release()[0], 201)
        self.assertEqual(self.release(ver="1.2.0")[0], 201)
        s, b = self.release(key="rel-dup")
        self.assertEqual((s, b["error"]["code"]), (409, "already_released"))
        self.assertEqual(self.scan(day=4)[0], 200)
        s, b = self.advisory(day=5)
        self.assertEqual(s, 201)
        self.assertEqual(b["advisory"]["published_day"], 5)
        s, b = call("GET", "/exposures", token="opstok")
        self.assertEqual(len(b["exposures"]), 1)
        exp = b["exposures"][0]
        self.assertEqual(exp["opened_day"], 5)       # opened by publication
        self.assertEqual(exp["fix_by"], 35)          # severity 75 -> +30
        self.assertFalse(exp["exploited"])
        # team sees own, other team does not
        s, b = call("GET", "/exposures", token="team1tok")
        self.assertEqual(len(b["exposures"]), 1)
        s, b = call("GET", "/exposures", token="team2tok")
        self.assertEqual(len(b["exposures"]), 0)
        # scan to fixed version closes it
        self.scan(day=6, pkgs=[{"package": "libz", "version": "1.2.0"}])
        s, b = call("GET", "/exposures", token="opstok")
        self.assertEqual(len(b["exposures"]), 0)
        # scan back reopens as a new exposure
        self.scan(day=7)
        s, b = call("GET", "/exposures", token="opstok")
        self.assertEqual(b["exposures"][0]["opened_day"], 7)
        self.assertEqual(b["exposures"][0]["fix_by"], 37)

    def test_exploited_and_summary(self):
        self.release(); self.release(ver="1.2.0")
        self.advisory(day=3)
        self.scan(day=4)
        s, b = call("GET", "/summary", token="opstok")
        self.assertEqual(b, {"day": 4, "open_exposures": 1, "overdue": 0,
                             "exploited_open": 0, "risk": 3 * 75})
        s, b = call("POST", "/advisories/A1/exploited", {"day": 9},
                    token="feedtok", key="exp1")
        self.assertEqual(b["advisory"]["exploited_day"], 9)
        s, b = call("POST", "/advisories/A1/exploited", {"day": 9},
                    token="feedtok", key="exp2")
        self.assertEqual((s, b["error"]["code"]), (409, "already_exploited"))
        s, b = call("GET", "/summary", token="opstok")
        self.assertEqual(b["risk"], 3 * 75 * 10)
        self.assertEqual(b["exploited_open"], 1)

    def test_scan_unknown_release_and_dup(self):
        self.release()
        s, b = self.scan(pkgs=[{"package": "libz", "version": "9.9.9"}])
        self.assertEqual((s, b["error"]["code"]), (409, "unknown_release"))
        s, b = self.scan(pkgs=[{"package": "libz", "version": "1.0.0"},
                               {"package": "libz", "version": "1.0.0"}])
        self.assertEqual(s, 422)
        s, b = call("POST", "/deployments/nope/scans",
                    {"day": 4, "packages": []}, token="scantok", key="s9")
        self.assertEqual(s, 404)

    def test_deployment_visibility(self):
        s, b = call("GET", "/deployments/d1", token="team2tok")
        self.assertEqual(s, 404)  # another team's is 404, not 403
        s, b = call("GET", "/deployments/d1", token="team1tok")
        self.assertEqual(s, 200)
        self.assertIsNone(b["deployment"]["last_scan_day"])
        s, _ = call("GET", "/deployments/d1", token="feedtok")
        self.assertEqual(s, 403)

    # ---- stale / idempotency
    def test_stale_and_idempotent_retry(self):
        self.release(day=5)
        s, b = self.release(ver="1.1.0", day=4)
        self.assertEqual((s, b["error"]["code"]), (409, "stale_time"))
        # retry of the refused request returns the same refusal
        s2, b2 = self.release(ver="1.1.0", day=4)
        self.assertEqual((s2, b2), (s, b))
        # retry of the accepted request still returns 201 despite stale day
        s, b = self.release(day=5)
        self.assertEqual(s, 201)
        # same key, different body
        s, b = call("POST", "/releases",
                    {"package": "libz", "version": "2.0.0", "day": 5},
                    token="feedtok", key="rel-libz-1.0.0-5")
        self.assertEqual((s, b["error"]["code"]), (409, "idempotency_key_reuse"))

    def test_check_order(self):
        self.release(day=5)
        # same key but a different, invalid body: body validation wins (422)
        s, b = call("POST", "/releases",
                    {"package": "BAD NAME", "version": "2.0.0", "day": 5},
                    token="feedtok", key="rel-libz-1.0.0-5")
        self.assertEqual(s, 422)
        # unknown path id beats malformed body
        s, _ = call("POST", "/deployments/ghost/scans",
                    {"nonsense": True}, token="scantok", key="ord1")
        self.assertEqual(s, 404)
        # auth beats path id
        s, _ = call("POST", "/deployments/ghost/scans",
                    {"nonsense": True}, token="feedtok", key="ord2")
        self.assertEqual(s, 403)
        s, _ = call("POST", "/deployments/ghost/scans",
                    {"nonsense": True}, key="ord3")
        self.assertEqual(s, 401)

    def test_highest_day_only_rises_on_success(self):
        self.release(day=5)
        self.release(ver="1.0.0", day=9)  # duplicate -> 409, day must not rise
        s, b = self.release(ver="1.1.0", day=6)
        self.assertEqual(s, 201)

    # ---- tokens
    def test_token_rotation(self):
        s, b = call("POST", "/tokens",
                    {"team_id": "t1", "token": "newtok", "day": 1},
                    token="opstok", key="tok1")
        self.assertEqual((s, b), (200, {"token": {"team_id": "t1", "day": 1}}))
        s, _ = call("GET", "/deployments/d1", token="team1tok")
        self.assertEqual(s, 401)  # old token unknown
        s, _ = call("GET", "/deployments/d1", token="newtok")
        self.assertEqual(s, 200)
        s, b = call("POST", "/tokens",
                    {"team_id": "t1", "token": "team1tok", "day": 2},
                    token="opstok", key="tok2")
        self.assertEqual((s, b["error"]["code"]), (409, "token_taken"))
        s, b = call("POST", "/tokens",
                    {"team_id": "ghost", "token": "zz", "day": 2},
                    token="opstok", key="tok3")
        self.assertEqual(s, 404)

    # ---- changes / plans
    def test_changes_and_plan(self):
        self.release(); self.release(ver="1.2.0")
        self.advisory(day=3)
        self.scan(day=4)  # d1 windows [0,3]; day 7 is 0 mod 7 -> in window
        s, b = call("POST", "/plans", {"day": 7, "slots": 5},
                    token="opstok", key="plan7")
        self.assertEqual(s, 201)
        self.assertEqual(b["plan"]["upgrades"],
                         [{"deployment_id": "d1", "package": "libz",
                           "version": "1.2.0"}])
        s, b = call("POST", "/plans", {"day": 7, "slots": 5},
                    token="opstok", key="plan7b")
        self.assertEqual((s, b["error"]["code"]), (409, "already_planned"))
        # plan changed nothing the deployment runs
        s, b = call("GET", "/deployments/d1", token="opstok")
        self.assertEqual(b["deployment"]["packages"],
                         [{"package": "libz", "version": "1.0.0"}])

    def test_plan_window_and_fill(self):
        self.release(); self.release(ver="1.2.0")
        self.advisory(day=3)
        self.scan(day=4)
        # day 8: 8 mod 7 = 1, d1 windows [0,3] -> no upgrade allowed
        s, b = call("POST", "/plans", {"day": 8, "slots": 5},
                    token="opstok", key="plan8")
        self.assertEqual(b["plan"]["upgrades"], [])

    def test_plan_avoids_creating_exposure(self):
        # 1.2.0 closes A1 but is inside A2's range; 1.3.0 closes both.
        for v in ("1.0.0", "1.2.0", "1.3.0"):
            self.release(ver=v)
        self.advisory(aid="A1", day=3)
        self.advisory(aid="A2", day=3, sev=90,
                      ranges=[{"introduced": "1.2.0", "fixed": "1.3.0"}])
        self.scan(day=4)
        s, b = call("POST", "/plans", {"day": 7, "slots": 1},
                    token="opstok", key="plan-avoid")
        self.assertEqual(b["plan"]["upgrades"][0]["version"], "1.3.0")

    # ---- pagination
    def test_pagination(self):
        self.release(); self.release(ver="1.2.0")
        for i in range(3):
            self.advisory(aid=f"A{i}", day=3)
        self.scan(day=4)
        s, b = call("GET", "/exposures?limit=2", token="opstok")
        self.assertEqual(len(b["exposures"]), 2)
        self.assertTrue(b["has_more"])
        last = b["exposures"][-1]
        s, b = call("GET",
                    f"/exposures?limit=2&after={last['deployment_id']}/{last['advisory_id']}",
                    token="opstok")
        self.assertEqual(len(b["exposures"]), 1)
        self.assertFalse(b["has_more"])
        s, _ = call("GET", "/exposures?limit=0", token="opstok")
        self.assertEqual(s, 422)
        s, _ = call("GET", "/exposures?after=bad", token="opstok")
        self.assertEqual(s, 422)
        s, _ = call("GET", "/exposures?deployment_id=ghost", token="opstok")
        self.assertEqual(s, 404)

    # ---- export / import / restart
    def test_export_import(self):
        self.release(); self.advisory(day=3); self.scan(day=4)
        s, doc = call("GET", "/_test/export")
        self.assertEqual(s, 200)
        call("POST", "/_test/reset", RESET)
        s, b = call("GET", "/exposures", token="opstok")
        self.assertEqual(len(b["exposures"]), 0)
        s, _ = call("POST", "/_test/import", {"hello": "world"})
        self.assertEqual(s, 422)
        s, _ = call("POST", "/_test/import", doc)
        self.assertEqual(s, 204)
        s, b = call("GET", "/exposures", token="opstok")
        self.assertEqual(len(b["exposures"]), 1)
        # idempotency survives import: replaying the scan returns its response
        s, b = self.scan(day=4)
        self.assertEqual(s, 200)

    def test_restart_persistence(self):
        self.release(); self.advisory(day=3); self.scan(day=4)
        type(self).proc.kill()  # no shutdown chance
        type(self).proc.wait()
        type(self).start()
        s, b = call("GET", "/exposures", token="opstok")
        self.assertEqual(len(b["exposures"]), 1)
        s, b = self.scan(day=4)  # idempotent replay after restart
        self.assertEqual(s, 200)


if __name__ == "__main__":
    unittest.main(verbosity=2)
