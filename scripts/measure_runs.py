#!/usr/bin/env python3
"""Run a prompt or program over cases, several times, and write rows that
compare_programs.py can read. No DSPy needed: the runner is any Python
function.

Cases file (JSONL), one case per line:
  {"id": "c1", "topic": "billing", "input": "...", "expected": "...",
   "rule": "R3", "status": "confirmed"}
"id" and "topic" are required (topic is what compare_programs.py clusters
on). "status" is optional and defaults to "confirmed": cases that are
exploratory, blocked or invalid are NOT run unless you pass --all-status
(they are counted and listed as skipped). Other keys go to the runner.

Runner: "module:function", found in the current directory. It receives one
case (a dict, plus "_setting" = the --setting value, so one runner can
serve several setups) and returns a score (number or bool, same scale for
all cases) or {"score": 1.0, "cost": 0.0012, "feedback": "why"}. It runs in
worker threads: it must be thread-safe, and anything that must happen in
the main thread (for example dspy.configure) belongs at import time.

Errors. A timeout, rate limit (429/502/503/504) or connection/TLS drop is
retried with backoff (set --retries 0 if the runner is not safe to repeat).
If it still fails, the trial is written with "error": true and
"error_kind": "infrastructure". Any other exception from the runner is
written with "error_kind": "runner" and is not retried. compare_programs.py
leaves infrastructure errors out of the means; rerun them with
--rerun-errors FILE, which replaces them in the same file. Never switch
off certificate verification to get rid of a TLS error; lower --workers.

Usage:
  python measure_runs.py --cases val.jsonl --runner myprog:run \
      --repeats 3 --workers 8 --prompt-file prompt.txt --model gpt-x \
      --setting baseline --out results/val/baseline.json
  python measure_runs.py ... --rows c4,c9 --repeats 25   # stress a family
  python measure_runs.py --cases val.jsonl --runner myprog:run \
      --rerun-errors results/val/baseline.json            # fill the gaps
  python measure_runs.py ... --aggregate-only --out results/test/x.json
      # test split: prints only the TOTAL line, stores no feedback text.
      # Do not open the output file; only compare_programs.py reads it.

Exit code 3 if infrastructure or runner errors remain (file still written).
"""
import argparse
import datetime
import hashlib
import importlib
import json
import os
import random
import re
import ssl
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

TRANSIENT_CLASSES = {
    "timeouterror", "connectionerror", "connecterror", "readtimeout",
    "connecttimeout", "apitimeouterror", "apiconnectionerror",
    "ratelimiterror", "internalservererror", "serviceunavailableerror",
    "sslerror", "remoteprotocolerror", "connectionreseterror",
    "connectionabortederror", "brokenpipeerror"}
TRANSIENT_TEXT = re.compile(
    r"\b(429|502|503|504)\b|rate.?limit|timed? ?out|"
    r"connection (reset|aborted|refused|error|closed)|"
    r"temporarily unavailable|service unavailable|overloaded|"
    r"eof occurred in violation of protocol|server disconnected", re.I)


PROGRAMMING_ERRORS = (KeyError, AttributeError, TypeError, ValueError,
                      AssertionError, NameError, IndexError, ImportError)


def load_cases(path):
    cases, seen = [], set()
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            c = json.loads(line)
            for k in ("id", "topic"):
                if c.get(k) in (None, ""):
                    sys.exit(f"{path}:{n}: case has no '{k}'")
            if c["id"] in seen:
                sys.exit(f"{path}:{n}: duplicate id {c['id']!r}")
            seen.add(c["id"])
            cases.append(c)
    return cases


def is_transient(exc):
    """By exception type first, then by word-bounded message patterns. A
    bare substring such as 'eof' or 'tls' is not used: it would also match
    a JSON parse error from truncated model output, which is a prompt or
    setting problem and must not be hidden as infrastructure."""
    if isinstance(exc, (TimeoutError, ConnectionError, ssl.SSLError)):
        return True
    if any(c.__name__.lower() in TRANSIENT_CLASSES
           for c in type(exc).__mro__):
        return True
    if isinstance(exc, PROGRAMMING_ERRORS):
        return False        # a bug or bad data, whatever its message says
    return bool(TRANSIENT_TEXT.search(str(exc)))


def normalize(res):
    if isinstance(res, dict):
        return float(res["score"]), res.get("cost"), res.get("feedback")
    return float(res), None, None


def one_trial(runner, case, retries, backoff):
    t0, last, tried = time.time(), None, 0
    for attempt in range(retries + 1):
        tried = attempt + 1
        try:
            score, cost, fb = normalize(runner(dict(case)))
            return {"score": score, "error": False, "cost": cost,
                    "feedback": fb, "attempts": tried,
                    "latency": round(time.time() - t0, 3)}
        except Exception as e:  # noqa: BLE001 - classified below
            last = e
            if not is_transient(e) or attempt == retries:
                break
            time.sleep(backoff * (2 ** attempt) * (1 + random.random()))
    kind = "infrastructure" if is_transient(last) else "runner"
    return {"score": 0.0, "error": True, "error_kind": kind,
            "error_text": f"{type(last).__name__}: {str(last)[:200]}",
            "cost": None, "feedback": None, "attempts": tried,
            "latency": round(time.time() - t0, 3)}


def execute(jobs, runner, a, common):
    rows = []
    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        futs = {pool.submit(one_trial, runner, c, a.retries, a.backoff):
                (c, r) for c, r in jobs}
        for fut in as_completed(futs):
            c, r = futs[fut]
            row = {"id": c["id"], "topic": c["topic"], "repeat": r, **common}
            if c.get("rule"):
                row["rule"] = c["rule"]
            res = fut.result()
            if a.aggregate_only:
                res["feedback"] = None
            row.update({k: v for k, v in res.items() if v is not None})
            rows.append(row)
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--cases", required=True)
    ap.add_argument("--runner", required=True, help="module:function")
    ap.add_argument("--out")
    ap.add_argument("--rerun-errors", metavar="FILE",
                    help="rerun the infrastructure-error trials in FILE and "
                         "replace them there")
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--retries", type=int, default=2)
    ap.add_argument("--backoff", type=float, default=1.0)
    ap.add_argument("--rows", help="comma-separated case ids to run")
    ap.add_argument("--all-status", action="store_true",
                    help="also run cases that are not 'confirmed'")
    ap.add_argument("--aggregate-only", action="store_true",
                    help="print only the TOTAL line, store no feedback text "
                         "(use for the frozen test split)")
    ap.add_argument("--prompt-file", help="hashed into every row")
    ap.add_argument("--model", default="", help="model/deployment name")
    ap.add_argument("--meta", action="append", default=[],
                    metavar="K=V", help="extra facts stored in every row "
                    "(seed, library version, git commit ...)")
    ap.add_argument("--setting", default="", help="label stored in rows and "
                    "passed to the runner as case['_setting']")
    a = ap.parse_args()
    if bool(a.out) == bool(a.rerun_errors):
        sys.exit("give exactly one of --out or --rerun-errors")

    sys.path.insert(0, os.getcwd())
    mod, _, fn = a.runner.partition(":")
    base_runner = getattr(importlib.import_module(mod), fn)

    def runner(case):
        case["_setting"] = a.setting
        return base_runner(case)

    cases = load_cases(a.cases)
    skipped = Counter(c.get("status", "confirmed") for c in cases
                      if c.get("status", "confirmed") != "confirmed")
    if not a.all_status:
        cases = [c for c in cases if c.get("status", "confirmed")
                 == "confirmed"]
    if skipped and not a.all_status:
        print("skipped (not confirmed): " +
              ", ".join(f"{k}={v}" for k, v in skipped.items()))
    by_id = {c["id"]: c for c in cases}

    phash = ""
    if a.prompt_file:
        with open(a.prompt_file, "rb") as f:
            phash = hashlib.sha256(f.read()).hexdigest()[:12]
    meta = dict(m.split("=", 1) for m in a.meta)
    common = {"prompt_hash": phash, "setting": a.setting, "model": a.model,
              "date": datetime.date.today().isoformat()}
    if meta:
        common["meta"] = meta

    keep = []
    if a.rerun_errors:
        with open(a.rerun_errors, encoding="utf-8") as f:
            old = json.load(f)
        redo = defaultdict(list)
        for r in old:
            if r.get("error") and r.get("error_kind") == "infrastructure":
                redo[r["id"]].append(r.get("repeat", len(redo[r["id"]])))
        missing = set(redo) - set(by_id)
        if missing:
            sys.exit(f"ids not found among runnable cases: "
                     f"{sorted(missing)[:5]}")
        keep = [r for r in old if not (
            r.get("error") and r.get("error_kind") == "infrastructure")]
        jobs = [(by_id[i], rep) for i, reps in redo.items() for rep in reps]
        if not jobs:
            print("no infrastructure errors in the file; nothing to rerun")
            return
        out_path = a.rerun_errors
    else:
        run_cases = cases
        if a.rows:
            want = set(a.rows.split(","))
            missing = want - set(by_id)
            if missing:
                sys.exit(f"unknown or not-run ids in --rows: "
                         f"{sorted(missing)}")
            run_cases = [c for c in cases if c["id"] in want]
        jobs = [(c, r) for c in run_cases for r in range(a.repeats)]
        out_path = a.out

    rows = keep + execute(jobs, runner, a, common)
    rows.sort(key=lambda x: (x["id"], x.get("repeat", 0)))
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)

    per = defaultdict(list)
    for r in rows:
        if not r["error"]:
            per[r["id"]].append(r["score"])
    if not a.aggregate_only:
        low = sorted((sum(v) / len(v), i, len(v)) for i, v in per.items()
                     if sum(v) / len(v) < 1.0 - 1e-9)
        for m, i, n in low:
            print(f"  {i:<20} {m:5.2f}  ({n} ok trials)")
        reasons = Counter(r["feedback"] for r in rows
                          if r.get("feedback") and r["score"] < 1.0)
        if reasons:
            print("distinct failure reasons:")
            for text, k in reasons.most_common(10):
                print(f"  {k:>4} x {str(text)[:100]}")
    ok = [r for r in rows if not r["error"]]
    errs = Counter(r["error_kind"] for r in rows if r["error"])
    mean_ok = sum(r["score"] for r in ok) / max(len(ok), 1)
    ncases = len({r["id"] for r in rows})
    full = sum(1 for v in per.values() if min(v) >= 1.0 - 1e-9)
    print(f"TOTAL cases={ncases} trials={len(rows)} ok={len(ok)} "
          f"errors={sum(errs.values())} mean_ok={mean_ok:.3f} "
          f"cases_always_top={full}/{ncases} model={a.model or '-'} "
          f"prompt_hash={phash or '-'}")
    if errs:
        print("errors by kind: " + ", ".join(f"{k}={v}" for k, v in
                                             errs.items()))
        if errs.get("infrastructure"):
            print("Infrastructure errors are left out of the means by "
                  "compare_programs.py. Fill them with --rerun-errors "
                  f"{out_path}")
        if errs.get("runner"):
            print("Runner errors count as scored failures; look at "
                  "error_text in the file (a bug in the runner or case "
                  "is not evidence about the prompt).")
        sys.exit(3)


if __name__ == "__main__":
    main()
