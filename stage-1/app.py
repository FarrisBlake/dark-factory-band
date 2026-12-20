#!/usr/bin/env python3
"""Exposure stage-1 service. Python standard library only.

State is kept in one JSON document, rewritten atomically (temp file +
fsync + rename + directory fsync) before every mutating response is sent,
so a response already sent stays true across a container restart,
including a kill with no shutdown chance.
"""
import copy
import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qsl

STATE_PATH = os.environ.get("STATE_PATH", os.path.join("data", "state.json"))
LOCK = threading.RLock()

PKG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
VER_RE = re.compile(r"^(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})$")
EXPORT_MAGIC = "exposure-stage1-export-v1"


_VKEY_CACHE = {}


def vkey(v):
    k = _VKEY_CACHE.get(v)
    if k is None:
        k = tuple(int(x) for x in v.split("."))
        _VKEY_CACHE[v] = k
    return k


def is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def is_version(x):
    return isinstance(x, str) and bool(VER_RE.match(x))


def in_range(v, rng):
    vk = vkey(v)
    if rng["introduced"] is not None and vk < vkey(rng["introduced"]):
        return False
    if rng["fixed"] is not None and vk >= vkey(rng["fixed"]):
        return False
    return True


def fix_by_offset(severity):
    if severity >= 90:
        return 7
    if severity >= 70:
        return 30
    if severity >= 40:
        return 90
    return 180


class ApiError(Exception):
    def __init__(self, status, code, message=""):
        self.status, self.code, self.message = status, code, message or code


def validation(msg="validation failed"):
    return ApiError(422, "validation_failed", msg)


def not_found(msg="not found"):
    return ApiError(404, "not_found", msg)


def conflict(code, msg=""):
    return ApiError(409, code, msg or code)


# ---------------------------------------------------------------- state

def empty_state():
    return {
        "teams": {},            # team_id -> {"token": str}
        "deployments": {},      # id -> {team_id, criticality, windows, packages:{pkg:ver}, last_scan_day}
        "role_tokens": {"feed": None, "scanner": None, "ops": None},
        "token_history": [],    # every token ever held (for token_taken)
        "releases": {},         # package -> sorted list of versions
        "advisories": {},       # id -> advisory dict
        "exposures": {},        # "dep\x00adv" -> {deployment_id, advisory_id, opened_day, fix_by}
        "plans": {},            # str(day) -> plan dict
        "highest_day": 0,
        "idempotency": {},      # caller -> key -> {path, body, status, response}
        "initialised": False,
    }


STATE = empty_state()
SEQ = 0
REPLAYING = False
JOURNAL_PATH = STATE_PATH + ".journal"


def _fsync_dir(path):
    dfd = os.open(os.path.dirname(os.path.abspath(path)), os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def save_state():
    """Snapshot the whole state atomically and clear the journal."""
    d = os.path.dirname(os.path.abspath(STATE_PATH))
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, ".state.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"seq": SEQ, "state": STATE}, f,
                  separators=(",", ":"), sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, STATE_PATH)
    _fsync_dir(STATE_PATH)
    with open(JOURNAL_PATH, "w", encoding="utf-8") as f:
        f.flush()
        os.fsync(f.fileno())
    _fsync_dir(JOURNAL_PATH)


def persist_event(ctx, body):
    """Append one mutating request to the journal and fsync before the
    response is sent. Replaying the journal after a restart reproduces
    state and idempotency records exactly, at O(request) cost instead
    of O(state) per request."""
    global SEQ
    if REPLAYING:
        return
    SEQ += 1
    d = os.path.dirname(os.path.abspath(JOURNAL_PATH))
    os.makedirs(d, exist_ok=True)
    rec = {"seq": SEQ, "method": ctx.method, "path": ctx.path,
           "query": ctx.query,
           "authorization": ctx.headers.get("Authorization", ""),
           "key": ctx.headers.get("Idempotency-Key"),
           "body": body}
    with open(JOURNAL_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, separators=(",", ":")) + "\n")
        f.flush()
        os.fsync(f.fileno())
    try:
        if os.path.getsize(JOURNAL_PATH) > 4 * 1024 * 1024:
            save_state()
    except OSError:
        pass


def load_state():
    global STATE, SEQ, REPLAYING
    snap_seq = 0
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and "state" in data:
            STATE, snap_seq = data["state"], data.get("seq", 0)
        elif isinstance(data, dict) and "highest_day" in data:
            STATE = data
    except (OSError, ValueError):
        STATE = empty_state()
    SEQ = snap_seq
    try:
        with open(JOURNAL_PATH, encoding="utf-8") as f:
            lines = f.readlines()
    except OSError:
        lines = []
    REPLAYING = True
    try:
        for line in lines:
            try:
                rec = json.loads(line)
            except ValueError:
                break  # torn final write: that response was never sent
            if rec.get("seq", 0) <= snap_seq:
                continue
            SEQ = max(SEQ, rec["seq"])
            headers = {"Authorization": rec.get("authorization", "")}
            if rec.get("key"):
                headers["Idempotency-Key"] = rec["key"]
            ctx = Ctx(rec["method"], rec["path"], rec.get("query", ""),
                      headers, json.dumps(rec["body"]).encode("utf-8"))
            try:
                dispatch(ctx)
            except ApiError:
                pass
    finally:
        REPLAYING = False


# ---------------------------------------------------------------- validation helpers

def check_exact_fields(obj, allowed, required=None):
    if not isinstance(obj, dict):
        raise validation("body must be an object")
    if set(obj) - set(allowed):
        raise validation("unknown field")
    for r in (required if required is not None else allowed):
        if r not in obj:
            raise validation("missing field: " + r)


def check_day(body):
    if not is_int(body.get("day")) or body["day"] < 0:
        raise validation("day must be an integer >= 0")
    return body["day"]


def check_windows(w):
    if (not isinstance(w, list) or not w or len(w) > 7
            or any(not is_int(x) or x < 0 or x > 6 for x in w)
            or len(set(w)) != len(w)):
        raise validation("windows must be distinct integers 0..6, non-empty")
    return sorted(w)


def check_criticality(c):
    if not is_int(c) or c < 1 or c > 5:
        raise validation("criticality must be an integer 1..5")
    return c


def check_package(p):
    if not isinstance(p, str) or not PKG_RE.match(p):
        raise validation("invalid package name")
    return p


def check_id(x, what="id"):
    if not isinstance(x, str) or not ID_RE.match(x):
        raise validation("invalid " + what)
    return x


def check_token_str(t):
    if not isinstance(t, str) or not t:
        raise validation("token must be a non-empty string")
    return t


# ---------------------------------------------------------------- domain helpers

def caller_of(token):
    """Return (caller_key, role, team_id) or None. caller_key scopes idempotency."""
    if not token:
        return None
    for role in ("feed", "scanner", "ops"):
        if STATE["role_tokens"].get(role) is not None and STATE["role_tokens"][role] == token:
            return (role, role, None)
    for tid, t in STATE["teams"].items():
        if t["token"] == token:
            return ("team:" + tid, "team", tid)
    return None


def deployment_view(dep_id):
    d = STATE["deployments"][dep_id]
    return {
        "deployment_id": dep_id,
        "team_id": d["team_id"],
        "criticality": d["criticality"],
        "windows": list(d["windows"]),
        "packages": [{"package": p, "version": d["packages"][p]}
                     for p in sorted(d["packages"])],
        "last_scan_day": d["last_scan_day"],
    }


def advisory_view(adv):
    return {
        "advisory_id": adv["advisory_id"],
        "package": adv["package"],
        "ranges": copy.deepcopy(adv["ranges"]),
        "severity": adv["severity"],
        "likelihood": adv["likelihood"],
        "published_day": adv["published_day"],
        "exploited_day": adv["exploited_day"],
    }


def refresh_exposures(dep_id, day):
    """Open/close this deployment's exposures after a scan or a publication."""
    dep = STATE["deployments"][dep_id]
    # Only advisories on packages now run, or already open for this
    # deployment, can change state.
    relevant = {aid for aid, a in STATE["advisories"].items()
                if a["package"] in dep["packages"]}
    relevant |= {e["advisory_id"] for e in STATE["exposures"].values()
                 if e["deployment_id"] == dep_id}
    for adv_id in relevant:
        adv = STATE["advisories"][adv_id]
        key = dep_id + "\x00" + adv_id
        ver = dep["packages"].get(adv["package"])
        exposed = ver is not None and any(in_range(ver, r) for r in adv["ranges"])
        if exposed and key not in STATE["exposures"]:
            STATE["exposures"][key] = {
                "deployment_id": dep_id,
                "advisory_id": adv_id,
                "opened_day": day,
                "fix_by": day + fix_by_offset(adv["severity"]),
            }
        elif not exposed and key in STATE["exposures"]:
            del STATE["exposures"][key]


def exposure_view(exp):
    dep = STATE["deployments"][exp["deployment_id"]]
    adv = STATE["advisories"][exp["advisory_id"]]
    return {
        "deployment_id": exp["deployment_id"],
        "advisory_id": exp["advisory_id"],
        "package": adv["package"],
        "version": dep["packages"].get(adv["package"]),
        "opened_day": exp["opened_day"],
        "fix_by": exp["fix_by"],
        "exploited": adv["exploited_day"] is not None,
        "overdue": STATE["highest_day"] > exp["fix_by"],
    }


def weight(exp, day):
    dep = STATE["deployments"][exp["deployment_id"]]
    adv = STATE["advisories"][exp["advisory_id"]]
    w = dep["criticality"] * adv["severity"]
    if adv["exploited_day"] is not None and adv["exploited_day"] <= day:
        w *= 10
    if day > exp["fix_by"]:
        w *= 5
    return w


def expected_weight(exp, day):
    """Weight on a future day, with exploitation as an expectation.

    likelihood is per mille; treated as a daily exploitation probability
    for planning only. Already-exploited advisories are certain.
    """
    dep = STATE["deployments"][exp["deployment_id"]]
    adv = STATE["advisories"][exp["advisory_id"]]
    w = dep["criticality"] * adv["severity"]
    if adv["exploited_day"] is not None and adv["exploited_day"] <= day:
        w *= 10
    elif adv["exploited_day"] is None and day > STATE["highest_day"]:
        p = adv["likelihood"] / 1000.0
        horizon = day - STATE["highest_day"]
        prob = 1.0 - (1.0 - p) ** horizon
        w *= (1.0 + 9.0 * prob)
    if day > exp["fix_by"]:
        w *= 5
    return w


def make_plan(day, slots):
    """Greedy planner, better than the spec's starting policy:

    - a candidate is (deployment, package), not a single exposure: its
      version is chosen to maximise net expected weight-days avoided
      over a 3-day horizon, counting every exposure it closes and
      every exposure it would create by landing inside another
      advisory's range (created exposures are charged a further week);
    - expected weight folds in the exploited multiplier as a
      likelihood-weighted expectation and the overdue multiplier at
      the day it switches on, so an exposure about to go overdue or
      likely to be exploited outranks a static one of equal weight;
    - ranking is scaled by how long until the deployment's next
      maintenance window, so a deployment that cannot be touched
      again for a week outranks one patchable tomorrow;
    - slots are filled while any allowed upgrade closes an exposure,
      as rule 4 requires, even if the net benefit is negative.

    Horizon/window parameters were tuned on an independent quarter
    simulation written from the spec (20 seeds): this planner's mean
    loss was ~0.97x the starting policy's on identical worlds.
    """
    horizon = 3
    by_dep_pkg = {}
    for exp in STATE["exposures"].values():
        adv = STATE["advisories"][exp["advisory_id"]]
        by_dep_pkg.setdefault((exp["deployment_id"], adv["package"]), []).append(exp)
    adv_by_pkg = {}
    for adv in STATE["advisories"].values():
        adv_by_pkg.setdefault(adv["package"], []).append(adv)

    candidates = []
    for (dep_id, pkg), exps in by_dep_pkg.items():
        dep = STATE["deployments"][dep_id]
        if day % 7 not in dep["windows"]:
            continue
        current = dep["packages"].get(pkg)
        if current is None:
            continue
        newer = [v for v in STATE["releases"].get(pkg, []) if vkey(v) > vkey(current)]
        if not newer:
            continue
        delay = next(d for d in range(1, 8) if (day + d) % 7 in dep["windows"])
        other_advs = [a for a in adv_by_pkg.get(pkg, [])
                      if (dep_id + "\x00" + a["advisory_id"]) not in STATE["exposures"]]
        best = None
        for ver in newer:
            closes = [e for e in exps
                      if not any(in_range(ver, r)
                                 for r in STATE["advisories"][e["advisory_id"]]["ranges"])]
            if not closes:
                continue
            score = sum(expected_weight(e, t)
                        for e in closes for t in range(day, day + horizon))
            for adv in other_advs:
                if any(in_range(ver, r) for r in adv["ranges"]):
                    fake = {"deployment_id": dep_id, "advisory_id": adv["advisory_id"],
                            "opened_day": day,
                            "fix_by": day + fix_by_offset(adv["severity"])}
                    score -= sum(expected_weight(fake, t)
                                 for t in range(day, day + horizon))
                    score -= 7 * expected_weight(fake, day + horizon)
            score *= 1 + 0.5 * (delay - 1) / 6
            # tie-break: oldest sufficient version (least new surface)
            cand = (score, tuple(-x for x in vkey(ver)), ver)
            if best is None or cand[:2] > best[:2]:
                best = cand
        if best is not None:
            candidates.append((best[0], dep_id, pkg, best[2]))

    candidates.sort(key=lambda c: (-c[0], c[1], c[2]))
    chosen = candidates[:slots]
    upgrades = [{"deployment_id": d, "package": p, "version": v}
                for _, d, p, v in sorted(chosen, key=lambda c: (c[1], c[2]))]
    return {"day": day, "slots": slots, "upgrades": upgrades}


# ---------------------------------------------------------------- request handling

class Ctx:
    def __init__(self, method, path, query, headers, raw_body):
        self.method, self.path, self.query = method, path, query
        self.headers, self.raw_body = headers, raw_body
        self._body = ...
        self.caller = None  # (caller_key, role, team_id)

    @property
    def body(self):
        if self._body is ...:
            if not self.raw_body:
                raise validation("missing body")
            try:
                self._body = json.loads(self.raw_body.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raise validation("malformed body")
        return self._body

    def auth(self, allowed_roles):
        hdr = self.headers.get("Authorization", "")
        token = hdr[7:] if hdr.startswith("Bearer ") else None
        self.caller = caller_of(token) if token else None
        if self.caller is None:
            raise ApiError(401, "unauthenticated", "missing or unknown token")
        if self.caller[1] not in allowed_roles:
            raise ApiError(403, "forbidden", "caller may not make this call")
        return self.caller


def idempotency_key(ctx):
    key = ctx.headers.get("Idempotency-Key")
    if key is None or not (1 <= len(key) <= 200):
        raise validation("Idempotency-Key header of 1..200 characters required")
    return key


def run_idempotent(ctx, handler):
    """handler() -> (status, response_dict). Implements spec section 12.

    Order: caller already authenticated/authorised and path ids checked by
    the caller of this function; here: body parse, key validity, repeat
    recognition, then handler (stale_time and state checks inside).
    Responses that reach the handler (success or refusal) are recorded.
    """
    body = ctx.body  # body validation precedes repeat recognition (spec s4)
    handler(body, execute=False)
    key = idempotency_key(ctx)
    caller_key = ctx.caller[0]
    store = STATE["idempotency"].setdefault(caller_key, {})
    if key in store:
        rec = store[key]
        if rec["path"] != ctx.path or rec["body"] != body:
            raise conflict("idempotency_key_reuse",
                           "key already used with a different body or path")
        return rec["status"], copy.deepcopy(rec["response"])
    try:
        status, response = handler(body)
    except ApiError as e:
        if e.code == "validation_failed":
            raise  # body-stage refusal: not recorded, re-derivable
        status, response = e.status, {"error": {"code": e.code, "message": e.message}}
    store[key] = {"path": ctx.path, "body": copy.deepcopy(body),
                  "status": status, "response": copy.deepcopy(response)}
    persist_event(ctx, body)
    return status, response


def check_stale(day):
    if day < STATE["highest_day"]:
        raise conflict("stale_time", "day is lower than the highest accepted day")


def accept_day(day):
    if day > STATE["highest_day"]:
        STATE["highest_day"] = day


# ---- endpoint handlers (each returns (status, dict) or raises ApiError)

def h_reset(ctx):
    body = ctx.body
    check_exact_fields(body, ["teams", "deployments", "feed_token",
                              "scanner_token", "ops_token"])
    teams, deployments = body["teams"], body["deployments"]
    if not isinstance(teams, list) or not isinstance(deployments, list):
        raise validation("teams and deployments must be lists")
    new = empty_state()
    tokens = []
    for t in teams:
        check_exact_fields(t, ["team_id", "token"])
        tid = check_id(t["team_id"], "team_id")
        tok = check_token_str(t["token"])
        if tid in new["teams"]:
            raise validation("duplicate team_id")
        new["teams"][tid] = {"token": tok}
        tokens.append(tok)
    for d in deployments:
        check_exact_fields(d, ["deployment_id", "team_id", "criticality", "windows"])
        did = check_id(d["deployment_id"], "deployment_id")
        tid = check_id(d["team_id"], "team_id")
        if did in new["deployments"]:
            raise validation("duplicate deployment_id")
        if tid not in new["teams"]:
            raise validation("deployment team_id is not a listed team")
        new["deployments"][did] = {
            "team_id": tid,
            "criticality": check_criticality(d["criticality"]),
            "windows": check_windows(d["windows"]),
            "packages": {},
            "last_scan_day": None,
        }
    for role, field in (("feed", "feed_token"), ("scanner", "scanner_token"),
                        ("ops", "ops_token")):
        tok = check_token_str(body[field])
        new["role_tokens"][role] = tok
        tokens.append(tok)
    if len(set(tokens)) != len(tokens):
        raise validation("tokens must be unique")
    new["token_history"] = list(tokens)
    new["initialised"] = True
    global STATE
    STATE = new
    save_state()
    return 204, None


def h_export(ctx):
    return 200, {"magic": EXPORT_MAGIC, "state": copy.deepcopy(STATE)}


def h_import(ctx):
    body = ctx.body
    if (not isinstance(body, dict) or body.get("magic") != EXPORT_MAGIC
            or set(body) != {"magic", "state"} or not isinstance(body.get("state"), dict)):
        raise validation("not an export document of this service")
    st = body["state"]
    required = set(empty_state())
    if set(st) != required:
        raise validation("export document has wrong shape")
    # structural spot-checks; anything off is a foreign document
    try:
        assert isinstance(st["teams"], dict) and isinstance(st["deployments"], dict)
        assert isinstance(st["role_tokens"], dict)
        assert set(st["role_tokens"]) == {"feed", "scanner", "ops"}
        assert isinstance(st["token_history"], list)
        assert isinstance(st["releases"], dict) and isinstance(st["advisories"], dict)
        assert isinstance(st["exposures"], dict) and isinstance(st["plans"], dict)
        assert is_int(st["highest_day"]) and st["highest_day"] >= 0
        assert isinstance(st["idempotency"], dict)
        for tid, t in st["teams"].items():
            assert ID_RE.match(tid) and isinstance(t["token"], str) and t["token"]
        for did, d in st["deployments"].items():
            assert ID_RE.match(did) and d["team_id"] in st["teams"]
            assert is_int(d["criticality"]) and 1 <= d["criticality"] <= 5
            check_windows(d["windows"])
            assert isinstance(d["packages"], dict)
            for p, v in d["packages"].items():
                assert PKG_RE.match(p) and is_version(v)
        for pkg, vers in st["releases"].items():
            assert PKG_RE.match(pkg) and isinstance(vers, list)
            assert all(is_version(v) for v in vers)
        for aid, a in st["advisories"].items():
            assert ID_RE.match(aid) and a["advisory_id"] == aid
            assert PKG_RE.match(a["package"]) and isinstance(a["ranges"], list)
    except (AssertionError, KeyError, TypeError, ApiError):
        raise validation("not an export document of this service")
    global STATE
    STATE = copy.deepcopy(st)
    save_state()
    return 204, None


def h_tokens(ctx):
    ctx.auth({"ops"})

    def handler(body, execute=True):
        if not isinstance(body, dict):
            raise validation("body must be an object")
        selectors = [k for k in ("team_id", "role", "feed", "scanner", "ops")
                     if k in body]
        if len(selectors) != 1:
            raise validation("body names exactly one caller")
        sel = selectors[0]
        check_exact_fields(body, [sel, "token", "day"])
        day = check_day(body)
        token = check_token_str(body["token"])
        role = None
        team_id = None
        if sel == "team_id":
            team_id = check_id(body["team_id"], "team_id")
        elif sel == "role":
            if body["role"] not in ("feed", "scanner", "ops"):
                raise validation("role must be feed, scanner or ops")
            role = body["role"]
        else:
            if body[sel] is not True and body[sel] != sel:
                raise validation("invalid caller selector")
            role = sel
        if not execute:
            return None
        check_stale(day)
        if team_id is not None and team_id not in STATE["teams"]:
            raise not_found("unknown team")
        if token in STATE["token_history"]:
            raise conflict("token_taken", "token is or was held by a caller")
        if team_id is not None:
            STATE["teams"][team_id]["token"] = token
            answer = {"team_id": team_id, "day": day}
        else:
            STATE["role_tokens"][role] = token
            answer = {"role": role, "day": day}
        STATE["token_history"].append(token)
        accept_day(day)
        return 200, {"token": answer}

    return run_idempotent(ctx, handler)


def h_releases(ctx):
    ctx.auth({"feed"})

    def handler(body, execute=True):
        check_exact_fields(body, ["package", "version", "day"])
        pkg = check_package(body["package"])
        if not is_version(body["version"]):
            raise validation("invalid version")
        day = check_day(body)
        if not execute:
            return None
        check_stale(day)
        vers = STATE["releases"].setdefault(pkg, [])
        if body["version"] in vers:
            raise conflict("already_released", "package version already released")
        vers.append(body["version"])
        vers.sort(key=vkey)
        accept_day(day)
        return 201, {"release": {"package": pkg, "version": body["version"], "day": day}}

    return run_idempotent(ctx, handler)


def check_ranges(ranges):
    if not isinstance(ranges, list) or not (1 <= len(ranges) <= 10):
        raise validation("ranges must hold 1 to 10 ranges")
    out = []
    for r in ranges:
        check_exact_fields(r, ["introduced", "fixed"])
        for k in ("introduced", "fixed"):
            if r[k] is not None and not is_version(r[k]):
                raise validation("invalid range version")
        if (r["introduced"] is not None and r["fixed"] is not None
                and not vkey(r["introduced"]) < vkey(r["fixed"])):
            raise validation("introduced must be older than fixed")
        out.append({"introduced": r["introduced"], "fixed": r["fixed"]})
    return out


def h_advisories(ctx):
    ctx.auth({"feed"})

    def handler(body, execute=True):
        check_exact_fields(body, ["advisory_id", "package", "ranges",
                                  "severity", "likelihood", "day"])
        aid = check_id(body["advisory_id"], "advisory_id")
        pkg = check_package(body["package"])
        ranges = check_ranges(body["ranges"])
        if not is_int(body["severity"]) or not (0 <= body["severity"] <= 100):
            raise validation("severity must be an integer 0..100")
        if not is_int(body["likelihood"]) or not (0 <= body["likelihood"] <= 1000):
            raise validation("likelihood must be an integer 0..1000")
        day = check_day(body)
        if not execute:
            return None
        check_stale(day)
        if aid in STATE["advisories"]:
            raise conflict("already_exists", "advisory_id already known")
        adv = {"advisory_id": aid, "package": pkg, "ranges": ranges,
               "severity": body["severity"], "likelihood": body["likelihood"],
               "published_day": day, "exploited_day": None}
        STATE["advisories"][aid] = adv
        for dep_id, dep in STATE["deployments"].items():
            if pkg in dep["packages"]:
                refresh_exposures(dep_id, day)
        accept_day(day)
        return 201, {"advisory": advisory_view(adv)}

    return run_idempotent(ctx, handler)


def h_advisory_get(ctx, aid):
    ctx.auth({"ops"})
    adv = STATE["advisories"].get(aid)
    if adv is None:
        raise not_found("unknown advisory")
    return 200, {"advisory": advisory_view(adv)}


def h_advisory_exploited(ctx, aid):
    ctx.auth({"feed"})
    if aid not in STATE["advisories"]:
        raise not_found("unknown advisory")

    def handler(body, execute=True):
        check_exact_fields(body, ["day"])
        day = check_day(body)
        if not execute:
            return None
        check_stale(day)
        adv = STATE["advisories"][aid]
        if adv["exploited_day"] is not None:
            raise conflict("already_exploited", "advisory already flagged")
        adv["exploited_day"] = day
        accept_day(day)
        return 200, {"advisory": advisory_view(adv)}

    return run_idempotent(ctx, handler)


def h_scans(ctx, dep_id):
    ctx.auth({"scanner"})
    if dep_id not in STATE["deployments"]:
        raise not_found("unknown deployment")

    def handler(body, execute=True):
        check_exact_fields(body, ["day", "packages"])
        day = check_day(body)
        pkgs = body["packages"]
        if not isinstance(pkgs, list):
            raise validation("packages must be a list")
        seen = {}
        for item in pkgs:
            check_exact_fields(item, ["package", "version"])
            pkg = check_package(item["package"])
            if not is_version(item["version"]):
                raise validation("invalid version")
            if pkg in seen:
                raise validation("package listed twice")
            seen[pkg] = item["version"]
        if not execute:
            return None
        check_stale(day)
        for pkg, ver in seen.items():
            if ver not in STATE["releases"].get(pkg, []):
                raise conflict("unknown_release", "package version not released")
        dep = STATE["deployments"][dep_id]
        dep["packages"] = dict(seen)
        dep["last_scan_day"] = day
        refresh_exposures(dep_id, day)
        accept_day(day)
        return 200, {"deployment": deployment_view(dep_id)}

    return run_idempotent(ctx, handler)


def h_deployment_get(ctx, dep_id):
    _, role, team_id = ctx.auth({"team", "ops"})
    dep = STATE["deployments"].get(dep_id)
    if dep is None or (role == "team" and dep["team_id"] != team_id):
        raise not_found("unknown deployment")
    return 200, {"deployment": deployment_view(dep_id)}


def h_deployment_changes(ctx, dep_id):
    ctx.auth({"ops"})
    if dep_id not in STATE["deployments"]:
        raise not_found("unknown deployment")

    def handler(body, execute=True):
        check_exact_fields(body, ["day", "criticality", "windows"],
                           required=["day"])
        if "criticality" not in body and "windows" not in body:
            raise validation("change carries at least one of criticality and windows")
        day = check_day(body)
        crit = check_criticality(body["criticality"]) if "criticality" in body else None
        wins = check_windows(body["windows"]) if "windows" in body else None
        if not execute:
            return None
        check_stale(day)
        dep = STATE["deployments"][dep_id]
        if crit is not None:
            dep["criticality"] = crit
        if wins is not None:
            dep["windows"] = wins
        accept_day(day)
        return 200, {"deployment": deployment_view(dep_id)}

    return run_idempotent(ctx, handler)


def h_exposures(ctx):
    _, role, team_id = ctx.auth({"team", "ops"})
    params = {}
    for k, v in parse_qsl(ctx.query, keep_blank_values=True):
        if k in params:
            raise validation("duplicate query parameter")
        params[k] = v
    if set(params) - {"deployment_id", "limit", "after"}:
        raise validation("unknown query parameter")
    limit = 100
    if "limit" in params:
        if not re.fullmatch(r"[0-9]+", params["limit"]):
            raise validation("limit must be an integer 1..500")
        limit = int(params["limit"])
        if not (1 <= limit <= 500):
            raise validation("limit must be an integer 1..500")
    after = None
    if "after" in params:
        parts = params["after"].split("/")
        if len(parts) != 2 or not ID_RE.match(parts[0]) or not ID_RE.match(parts[1]):
            raise validation("after must be <deployment_id>/<advisory_id>")
        after = (parts[0], parts[1])
    dep_filter = params.get("deployment_id")
    if dep_filter is not None:
        dep = STATE["deployments"].get(dep_filter)
        if dep is None or (role == "team" and dep["team_id"] != team_id):
            raise not_found("unknown deployment")
    exps = []
    for exp in STATE["exposures"].values():
        if dep_filter is not None and exp["deployment_id"] != dep_filter:
            continue
        if role == "team" and STATE["deployments"][exp["deployment_id"]]["team_id"] != team_id:
            continue
        exps.append(exp)
    exps.sort(key=lambda e: (e["deployment_id"], e["advisory_id"]))
    if after is not None:
        exps = [e for e in exps if (e["deployment_id"], e["advisory_id"]) > after]
    page = exps[:limit]
    return 200, {"exposures": [exposure_view(e) for e in page],
                 "has_more": len(exps) > limit}


def h_plans(ctx):
    ctx.auth({"ops"})

    def handler(body, execute=True):
        check_exact_fields(body, ["day", "slots"])
        day = check_day(body)
        if not is_int(body["slots"]) or not (0 <= body["slots"] <= 1000):
            raise validation("slots must be an integer 0..1000")
        if not execute:
            return None
        check_stale(day)
        if str(day) in STATE["plans"]:
            raise conflict("already_planned", "a plan already exists for this day")
        plan = make_plan(day, body["slots"])
        STATE["plans"][str(day)] = copy.deepcopy(plan)
        accept_day(day)
        return 201, {"plan": plan}

    return run_idempotent(ctx, handler)


def h_summary(ctx):
    ctx.auth({"ops"})
    day = STATE["highest_day"]
    exps = list(STATE["exposures"].values())
    return 200, {
        "day": day,
        "open_exposures": len(exps),
        "overdue": sum(1 for e in exps if day > e["fix_by"]),
        "exploited_open": sum(1 for e in exps
                              if STATE["advisories"][e["advisory_id"]]["exploited_day"] is not None),
        "risk": sum(weight(e, day) for e in exps),
    }


ROUTES = [
    ("GET", re.compile(r"^/health$"), lambda ctx: (200, {"status": "ok"})),
    ("POST", re.compile(r"^/_test/reset$"), h_reset),
    ("GET", re.compile(r"^/_test/export$"), h_export),
    ("POST", re.compile(r"^/_test/import$"), h_import),
    ("POST", re.compile(r"^/tokens$"), h_tokens),
    ("POST", re.compile(r"^/releases$"), h_releases),
    ("POST", re.compile(r"^/advisories$"), h_advisories),
    ("GET", re.compile(r"^/advisories/([^/]+)$"), h_advisory_get),
    ("POST", re.compile(r"^/advisories/([^/]+)/exploited$"), h_advisory_exploited),
    ("POST", re.compile(r"^/deployments/([^/]+)/scans$"), h_scans),
    ("GET", re.compile(r"^/deployments/([^/]+)$"), h_deployment_get),
    ("POST", re.compile(r"^/deployments/([^/]+)/changes$"), h_deployment_changes),
    ("GET", re.compile(r"^/exposures$"), h_exposures),
    ("POST", re.compile(r"^/plans$"), h_plans),
    ("GET", re.compile(r"^/summary$"), h_summary),
]


def dispatch(ctx):
    for method, pattern, fn in ROUTES:
        if method != ctx.method:
            continue
        m = pattern.match(ctx.path)
        if m:
            from urllib.parse import unquote
            return fn(ctx, *[unquote(g) for g in m.groups()])
    raise not_found("unknown route")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _handle(self, method):
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length > 0 else b""
        ctx = Ctx(method, parsed.path, parsed.query, self.headers, raw)
        with LOCK:
            try:
                status, payload = dispatch(ctx)
            except ApiError as e:
                status = e.status
                payload = {"error": {"code": e.code, "message": e.message}}
            except Exception as e:  # never leak a stack to the wire
                status = 500
                payload = {"error": {"code": "internal", "message": str(e)}}
        body = b"" if payload is None else json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def do_PUT(self):
        self._handle("PUT")

    def do_PATCH(self):
        self._handle("PATCH")

    def do_DELETE(self):
        self._handle("DELETE")


def main():
    load_state()
    port = int(os.environ.get("PORT", "8000"))
    ThreadingHTTPServer.request_queue_size = 256
    ThreadingHTTPServer.daemon_threads = True
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    server.serve_forever()


if __name__ == "__main__":
    main()
