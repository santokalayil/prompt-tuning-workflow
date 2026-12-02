#!/usr/bin/env python3
"""Turn the results of any test harness into rows for compare_programs.py.

Input: a CSV or JSONL file with one line per trial (or per case). Output:
a JSON list of rows {"id", "topic", "score", "error", "cost"}.

Pick the columns with flags. The score comes from ONE of:
  --score-col NAME            numeric score (0..1)
  --passed-col NAME           true/false, pass/fail, 1/0, yes/no
  --passes-col P --trials-col T   counts per case: score = P / T (one row
                              per case; trials with errors should be
                              excluded from both counts first)
The topic (the group a case belongs to) comes from --topic-col, or is cut
out of the id with --topic-regex (first group), for example
--topic-regex '^(REQ-\\d+)' to group cases by the requirement they came
from. Cases from one source are not independent, so group them.

Examples:
  python to_rows.py trials.csv --id-col case --passed-col ok \
      --topic-col source --out results/test/baseline.json
  python to_rows.py counts.jsonl --id-col id --passes-col passes \
      --trials-col n --topic-regex '^([a-z]+)-' --out base.json

Optional: --error-col (true = infrastructure error such as a timeout or
429, written as "error": true, "error_kind": "infrastructure", so
compare_programs.py leaves it out), --cost-col, --status-col (only rows
whose status is "confirmed" are kept; the others are counted and listed
as skipped). Rows without a topic stop the script, as in
compare_programs.py. An empty pass/fail or score cell stops the script:
it is never read as a failure.
"""
import argparse
import csv
from collections import Counter
import json
import re
import sys

TRUE = {"1", "true", "t", "yes", "y", "pass", "passed", "ok"}
FALSE = {"0", "false", "f", "no", "n", "fail", "failed"}


def read_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        if path.lower().endswith((".jsonl", ".ndjson")):
            return [json.loads(x) for x in f if x.strip()]
        return list(csv.DictReader(f))


def as_bool(v, col, n):
    if isinstance(v, bool):
        return v
    t = str(v).strip().lower()
    if t in TRUE:
        return True
    if t in FALSE:
        return False
    sys.exit(f"row {n}: cannot read {v!r} in column {col!r} as pass/fail")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("infile")
    ap.add_argument("--out", required=True)
    ap.add_argument("--id-col", required=True)
    ap.add_argument("--topic-col")
    ap.add_argument("--topic-regex")
    ap.add_argument("--score-col")
    ap.add_argument("--passed-col")
    ap.add_argument("--passes-col")
    ap.add_argument("--trials-col")
    ap.add_argument("--error-col")
    ap.add_argument("--cost-col")
    ap.add_argument("--status-col")
    a = ap.parse_args()

    ways = [bool(a.score_col), bool(a.passed_col),
            bool(a.passes_col and a.trials_col)]
    if sum(ways) != 1:
        sys.exit("give exactly one of: --score-col, --passed-col, "
                 "--passes-col with --trials-col")
    if bool(a.topic_col) == bool(a.topic_regex):
        sys.exit("give exactly one of: --topic-col, --topic-regex")
    rx = re.compile(a.topic_regex) if a.topic_regex else None
    if rx and rx.groups < 1:
        sys.exit("--topic-regex needs one capture group, for example "
                 "'^(REQ-\\d+)'")

    out, skipped = [], Counter()
    for n, r in enumerate(read_rows(a.infile), 1):
        for col in (a.id_col, a.topic_col, a.score_col, a.passed_col,
                    a.passes_col, a.trials_col, a.error_col,
                    a.status_col):
            if col and col not in r:
                sys.exit(f"row {n}: no column {col!r}; columns are "
                         f"{sorted(r)}")
        if a.status_col:
            st = str(r[a.status_col]).strip().lower() or "confirmed"
            if st != "confirmed":
                skipped[st] += 1
                continue
        cid = str(r[a.id_col])
        if rx:
            m = rx.search(cid)
            if not m or not m.group(1):
                sys.exit(f"row {n}: id {cid!r} does not match --topic-regex")
            topic = m.group(1)
        else:
            topic = str(r.get(a.topic_col, "")).strip()
            if not topic:
                sys.exit(f"row {n}: empty topic for id {cid!r}")
        if a.score_col:
            if str(r[a.score_col]).strip() in ("", "None", "null"):
                sys.exit(f"row {n}: empty score for {cid!r}")
            score = float(r[a.score_col])
        elif a.passed_col:
            score = 1.0 if as_bool(r[a.passed_col], a.passed_col, n) else 0.0
        else:
            t = float(r[a.trials_col])
            if t <= 0:
                sys.exit(f"row {n}: {a.trials_col} must be > 0 for {cid!r}")
            score = float(r[a.passes_col]) / t
        is_err = bool(a.error_col and as_bool(r[a.error_col], a.error_col,
                                              n))
        row = {"id": cid, "topic": topic, "score": score, "error": is_err}
        if is_err:
            row["error_kind"] = "infrastructure"
        if a.cost_col and str(r.get(a.cost_col, "")).strip() != "":
            row["cost"] = float(r[a.cost_col])
        out.append(row)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    if skipped:
        print("skipped (not confirmed): " +
              ", ".join(f"{k}={v}" for k, v in skipped.items()))
    cases = len({x["id"] for x in out})
    topics = len({x["topic"] for x in out})
    print(f"wrote {len(out)} rows: {cases} cases in {topics} topics -> "
          f"{a.out}")
    if topics < 20:
        print("note: fewer than ~20 topics; the interval from "
              "compare_programs.py will be too narrow", file=sys.stderr)


if __name__ == "__main__":
    main()
