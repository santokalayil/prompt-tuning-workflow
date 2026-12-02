#!/usr/bin/env python3
"""Run a prompt or program over cases, several times, and write rows that
compare_programs.py can read. No DSPy needed: the runner is any Python
function.

Cases file (JSONL), one case per line:
  {"id": "c1", "topic": "billing", "input": "...", "expected": "...",
   "rule": "R3"}
"id" and "topic" are required (topic is what compare_programs.py clusters
on). Other keys are passed to the runner unchanged.

Runner: "module:function", found in the current directory. It receives one
case (a dict) and returns a score (number or bool, same scale for all
cases) or a dict {"score": 1.0, "cost": 0.0012, "feedback": "why"}.

Errors. A timeout, rate limit (429) or connection/TLS drop is retried with
backoff. If it still fails, or the runner raises any other exception, the
trial is written with "error": true and "error_kind" ("infrastructure" or
"runner"), and is listed separately in the totals line. Such a trial is
not evidence about the prompt: rerun it (--rows with the affected ids)
before comparing. Never switch off certificate verification to get rid of
a TLS error; lower --workers instead.

Usage:
  python measure_runs.py --cases val.jsonl --runner myprog:run \
      --repeats 3 --workers 8 --prompt-file prompt.txt \
      --setting baseline --out results/val/baseline.json
  python measure_runs.py ... --rows c4,c9 --repeats 25   # stress a family

Exit code 3 if errors remain after retries (the file is still written).
"""
import argparse
import hashlib
import importlib
import json
import os
import random
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

HINTS = ("429", "rate limit", "ratelimit", "timeout", "timed out",
         "connection", "eof", "tls", "ssl", "temporarily", "502", "503",
         "overloaded")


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
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return True
    text = f"{type(exc).__name__} {exc}".lower()
    return any(h in text for h in HINTS)


def normalize(res):
    if isinstance(res, dict):
        return float(res["score"]), res.get("cost"), res.get("feedback")
    return float(res), None, None


def one_trial(runner, case, retries, backoff):
    t0, last = time.time(), None
    for attempt in range(retries + 1):
        try:
            score, cost, fb = normalize(runner(dict(case)))
            return {"score": score, "error": False, "cost": cost,
                    "feedback": fb, "attempts": attempt + 1,
                    "latency": round(time.time() - t0, 3)}
        except Exception as e:  # noqa: BLE001 - classified below
            last = e
            if not is_transient(e) or attempt == retries:
                break
            time.sleep(backoff * (2 ** attempt) * (1 + random.random()))
    kind = "infrastructure" if is_transient(last) else "runner"
    return {"score": 0.0, "error": True, "error_kind": kind,
            "error_text": f"{type(last).__name__}: {str(last)[:200]}",
            "cost": None, "feedback": None, "attempts": retries + 1,
            "latency": round(time.time() - t0, 3)}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--cases", required=True)
    ap.add_argument("--runner", required=True, help="module:function")
    ap.add_argument("--out", required=True)
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--retries", type=int, default=2)
    ap.add_argument("--backoff", type=float, default=1.0)
    ap.add_argument("--rows", help="comma-separated case ids to run")
    ap.add_argument("--prompt-file", help="hashed into every row")
    ap.add_argument("--setting", default="", help="label stored in rows")
    a = ap.parse_args()

    sys.path.insert(0, os.getcwd())
    mod, _, fn = a.runner.partition(":")
    runner = getattr(importlib.import_module(mod), fn)

    cases = load_cases(a.cases)
    if a.rows:
        want = set(a.rows.split(","))
        missing = want - {c["id"] for c in cases}
        if missing:
            sys.exit(f"unknown ids in --rows: {sorted(missing)}")
        cases = [c for c in cases if c["id"] in want]
    phash = ""
    if a.prompt_file:
        with open(a.prompt_file, "rb") as f:
            phash = hashlib.sha256(f.read()).hexdigest()[:12]

    jobs = [(c, r) for c in cases for r in range(a.repeats)]
    rows = []
    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        futs = {pool.submit(one_trial, runner, c, a.retries, a.backoff):
                (c, r) for c, r in jobs}
        for fut in as_completed(futs):
            c, r = futs[fut]
            row = {"id": c["id"], "topic": c["topic"], "repeat": r,
                   "prompt_hash": phash, "setting": a.setting}
            if c.get("rule"):
                row["rule"] = c["rule"]
            row.update({k: v for k, v in fut.result().items()
                        if v is not None})
            rows.append(row)
    rows.sort(key=lambda x: (x["id"], x["repeat"]))
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)

    # Report: cases below the top score, distinct failure reasons, totals.
    per = defaultdict(list)
    for r in rows:
        if not r["error"]:
            per[r["id"]].append(r["score"])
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
    mean_all = sum(r["score"] for r in rows) / max(len(rows), 1)
    mean_ok = sum(r["score"] for r in ok) / max(len(ok), 1)
    full = sum(1 for v in per.values() if min(v) >= 1.0 - 1e-9)
    print(f"TOTAL cases={len(cases)} trials={len(rows)} ok={len(ok)} "
          f"errors={sum(errs.values())} "
          f"mean_all={mean_all:.3f} mean_ok={mean_ok:.3f} "
          f"cases_always_top={full}/{len(cases)} prompt_hash={phash or '-'}")
    if errs:
        print("errors by kind: " + ", ".join(f"{k}={v}" for k, v in
                                             errs.items()))
        print("These trials are stored with score 0 and error=true. Rerun "
              "them with --rows before comparing.")
        sys.exit(3)


if __name__ == "__main__":
    main()
