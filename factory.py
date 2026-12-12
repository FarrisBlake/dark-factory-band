#!/usr/bin/env python3
"""Dark Factory: a 3-seat coding-agent pipeline (planner -> builder -> checker).

The same three generic mandates in mandates/ drive every run; only the job
brief changes. Seats hand work to each other with no human steering: the
checker runs the builder's tests, and a failure goes back to the builder
for one repair round before the final verdict.

LLM backend (first match wins), keys never touch disk or logs:
  1. OpenAI-compatible API: LLM_BASE_URL + LLM_API_KEY + LLM_MODEL env vars.
  2. A local ask-style CLI: ASK_PY=/path/to/ask.py (prompt as argv,
     answer on stdout; optional ASK_PROVIDER passes --provider).

Usage:
  python3 factory.py --job job.example.txt --out service --log runs/run.jsonl
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ALLOWED_FILES = {"app.py", "test_app.py", "Dockerfile", "README-service.md",
                 "requirements.txt"}
MAX_FILE_BYTES = 60_000


def llm_call(prompt, timeout=300):
    """One model call. Returns (text, backend_label)."""
    base = os.environ.get("LLM_BASE_URL")
    if base:
        body = json.dumps({
            "model": os.environ["LLM_MODEL"],
            "messages": [{"role": "user", "content": prompt}],
        }).encode()
        req = urllib.request.Request(
            base.rstrip("/") + "/chat/completions", data=body,
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + os.environ["LLM_API_KEY"]},
            method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode())
        return data["choices"][0]["message"]["content"], \
            "openai-compatible:" + os.environ["LLM_MODEL"]
    ask = os.environ.get("ASK_PY")
    if ask:
        cmd = [sys.executable, ask, "--timeout", str(timeout)]
        if os.environ.get("ASK_PROVIDER"):
            cmd += ["--provider", os.environ["ASK_PROVIDER"]]
        cmd.append(prompt)
        p = None
        for attempt in range(3):  # free-tier endpoints drop connections
            p = subprocess.run(cmd, capture_output=True, text=True,
                               timeout=timeout + 30)
            if p.returncode == 0:
                break
            time.sleep(5 * (attempt + 1))
        if p.returncode != 0:
            raise RuntimeError("ask backend failed: " + p.stderr[-400:])
        label = p.stderr.strip().splitlines()[-1] if p.stderr.strip() else "ask"
        return p.stdout.strip(), label
    raise RuntimeError("no LLM backend: set LLM_BASE_URL/LLM_API_KEY/LLM_MODEL "
                       "or ASK_PY")


def mandate(seat):
    with open(os.path.join(HERE, "mandates", seat + ".md")) as f:
        return f.read()


def parse_files(text):
    """Builder output format: ===FILE: name=== ... ===END=== blocks."""
    files = {}
    for name, body in re.findall(
            r"===FILE:\s*([A-Za-z0-9_.\-]+)===\n(.*?)\n===END===", text, re.S):
        if name not in ALLOWED_FILES:
            raise ValueError("builder tried to write disallowed file: " + name)
        if len(body.encode()) > MAX_FILE_BYTES:
            raise ValueError("file too large: " + name)
        files[name] = body.rstrip() + "\n"
    if "app.py" not in files:
        raise ValueError("builder output has no app.py block")
    return files


def write_files(files, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    for name, body in files.items():
        with open(os.path.join(out_dir, name), "w") as f:
            f.write(body)


def run_tests(out_dir):
    p = subprocess.run([sys.executable, "-m", "unittest", "-v"],
                       cwd=out_dir, capture_output=True, text=True,
                       timeout=120)
    return p.returncode == 0, (p.stdout + p.stderr)[-3000:]


def smoke(out_dir):
    """Start the service on a scratch port, hit /health, stop it."""
    env = dict(os.environ, PORT="18765")
    proc = subprocess.Popen([sys.executable, "app.py"], cwd=out_dir, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True)
    try:
        for _ in range(50):
            time.sleep(0.2)
            if proc.poll() is not None:
                return False, "service exited early: " + (proc.stdout.read() or "")[-500:]
            try:
                with urllib.request.urlopen(
                        "http://127.0.0.1:18765/health", timeout=2) as r:
                    return r.status == 200, "GET /health -> %s %s" % (
                        r.status, r.read().decode()[:200])
            except Exception:
                continue
        return False, "service did not answer /health in 10s"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


class Log:
    def __init__(self, path):
        self.path = path
        self.events = []
        if path:
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            open(path, "w").close()

    def emit(self, seat, event, detail=""):
        row = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "seat": seat,
               "event": event, "detail": detail[:2000]}
        self.events.append(row)
        print("[%s] %s: %s" % (seat, event, detail.splitlines()[0][:160]
                                if detail else ""), flush=True)
        if self.path:
            with open(self.path, "a") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")


BUILD_FORMAT = """
Output ONLY file blocks in exactly this format, no prose outside blocks:
===FILE: app.py===
<complete file>
===END===
===FILE: test_app.py===
<complete unittest file>
===END===
===FILE: Dockerfile===
<complete Dockerfile: python:3.12-slim, copy app, CMD python app.py>
===END===
===FILE: README-service.md===
<how to build/run/test>
===END===
The service must read its port from the PORT env var (default 8000),
use only the Python standard library, and need no outbound network.
"""


def build(job, plan, log, repair_note=""):
    prompt = (mandate("builder") + "\n\nJOB BRIEF:\n" + job +
              "\n\nPLAN:\n" + plan + BUILD_FORMAT +
              ("\n\nCHECKER FAILURE TO FIX:\n" + repair_note if repair_note else ""))
    text, backend = llm_call(prompt)
    log.emit("builder", "build_output", backend + " chars=%d" % len(text))
    return parse_files(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--out", default="service")
    ap.add_argument("--log", default="")
    args = ap.parse_args()
    job = open(args.job).read().strip()
    log = Log(args.log or None)
    log.emit("driver", "job_posted", job)

    plan, backend = llm_call(
        mandate("planner") + "\n\nJOB BRIEF:\n" + job +
        "\n\nDELIVERABLE CONTRACT (fixed by the factory, plan within it): "
        "one flat directory containing exactly app.py, test_app.py, "
        "Dockerfile, README-service.md. No subdirectories, no other files."
        "\n\nWrite the plan: goal, ordered stages, observable done-criteria "
        "per stage, risks. Under 60 lines.")
    log.emit("planner", "plan_ready", backend + "\n" + plan)

    def check(files, tag):
        ok, test_out = run_tests(args.out)
        log.emit("checker", tag + "tests_" + ("pass" if ok else "fail"),
                 test_out)
        smoke_ok, smoke_out = (smoke(args.out) if ok else (False, "skipped"))
        log.emit("checker", tag + "smoke_" + ("pass" if smoke_ok else "fail"),
                 smoke_out)
        evidence = "\n".join(
            "--- %s ---\n%s" % (n, files[n][:1500])
            for n in ("Dockerfile", "README-service.md") if n in files)
        verdict, backend = llm_call(
            mandate("checker") + "\n\nJOB BRIEF:\n" + job + "\n\nPLAN:\n" + plan +
            "\n\nTEST RESULT: " + ("PASS" if ok else "FAIL") + "\n" + test_out +
            "\nSMOKE RESULT: " + ("PASS" if smoke_ok else "FAIL") + " " +
            smoke_out +
            "\nFILES PRESENT: " + ", ".join(sorted(files)) +
            "\nFILE EVIDENCE:\n" + evidence +
            "\n\nJudge only against the brief and the deliverable contract. "
            "Give the verdict: first line exactly PASS or FAIL, then one "
            "line per done-criterion with its evidence. Under 30 lines.")
        log.emit("checker", tag + "verdict", backend + "\n" + verdict)
        return ok, smoke_ok, verdict

    files = build(job, plan, log)
    write_files(files, args.out)
    log.emit("builder", "files_written", ", ".join(sorted(files)))
    ok, smoke_ok, verdict = check(files, "")

    if not (ok and smoke_ok and verdict.strip().upper().startswith("PASS")):
        log.emit("checker", "repair_requested", verdict)
        files = build(job, plan, log, repair_note=verdict)
        write_files(files, args.out)
        log.emit("builder", "files_rewritten", ", ".join(sorted(files)))
        ok, smoke_ok, verdict = check(files, "re")
    passed = ok and smoke_ok and verdict.strip().upper().startswith("PASS")
    log.emit("driver", "run_closed", "PASS" if passed else "FAIL")
    print("\n=== PLAN ===\n" + plan)
    print("\n=== VERDICT ===\n" + verdict)
    print("\nRESULT:", "PASS" if passed else "FAIL")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
