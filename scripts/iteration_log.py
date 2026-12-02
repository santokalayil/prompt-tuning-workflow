#!/usr/bin/env python3
"""Keep a log of tuning iterations and show what got worse.

Append one entry right after each run (do not rebuild the log from
memory). Each entry stores the per-case mean score of that run, so a case
that dropped since an earlier run is listed by name, not hidden in a
total.

  python iteration_log.py add --log iterations.jsonl --kind full \
      --label "baseline" --run results/val/baseline.json
  python iteration_log.py add --log iterations.jsonl --kind stress \
      --label "R4 reworded" --run results/val/r4.json \
      --change "prompt.txt|R4 reworded|3 rows failed on long lists" \
      --outcome kept --notes "paraphrase set still passes"
  python iteration_log.py show --log iterations.jsonl [--csv out.csv]

kind: baseline | full | stress | verify. "--change" is
"file|change|reason" and can be repeated. "--updated-cases c3,c8" lists
cases whose expectation was changed on purpose (with the reason in
--notes); they are not counted as drops. Rows come from measure_runs.py
or any file with {"id", "score", "error"} rows.
"""
import argparse
import csv
import datetime
import json
import sys
from collections import defaultdict


def read_log(path):
    try:
        with open(path, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]
    except FileNotFoundError:
        return []


def summarize(run_path):
    with open(run_path, encoding="utf-8") as f:
        rows = json.load(f)
    per, errors = defaultdict(list), 0
    for r in rows:
        if r.get("error"):
            errors += 1
        else:
            per[r["id"]].append(float(r["score"]))
    cases = {i: round(sum(v) / len(v), 4) for i, v in per.items()}
    allm = sum(float(r["score"]) for r in rows) / max(len(rows), 1)
    hashes = {r.get("prompt_hash") for r in rows if r.get("prompt_hash")}
    return {"trials": len(rows), "errors": errors,
            "mean": round(allm, 4), "cases": cases,
            "prompt_hash": ",".join(sorted(hashes))}


def cmd_add(a):
    log = read_log(a.log)
    s = summarize(a.run)
    changes = []
    for c in a.change or []:
        parts = (c.split("|") + ["", "", ""])[:3]
        changes.append({"file": parts[0], "change": parts[1],
                        "reason": parts[2]})
    entry = {"n": len(log), "date": datetime.date.today().isoformat(),
             "label": a.label, "kind": a.kind, "run_file": a.run,
             "changes": changes, "outcome": a.outcome, "notes": a.notes,
             "updated_cases": a.updated_cases.split(",")
             if a.updated_cases else [], **s}
    if a.prompt_hash:
        entry["prompt_hash"] = a.prompt_hash
    if not entry["prompt_hash"]:
        print("warning: no prompt hash in the rows or --prompt-hash; "
              "results cannot be tied to a prompt version", file=sys.stderr)
    with open(a.log, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"added iteration {entry['n']} ({a.kind}): trials="
          f"{s['trials']} errors={s['errors']} mean={s['mean']}")


def drops_for(log):
    """Per entry: cases whose mean fell since the last run that had them."""
    last, out = {}, []
    for e in log:
        skip = set(e.get("updated_cases", []))
        d = []
        for i, m in e["cases"].items():
            if i in last and i not in skip and m < last[i] - 1e-9:
                d.append((i, last[i], m))
            last[i] = m
        out.append(d)
    return out


def cmd_show(a):
    log = read_log(a.log)
    if not log:
        sys.exit("log is empty")
    drops = drops_for(log)
    print(f"{'n':>2} {'date':<10} {'kind':<8} {'trials':>6} {'err':>3} "
          f"{'mean':>6} {'drops':>5}  label / outcome")
    for e, d in zip(log, drops):
        print(f"{e['n']:>2} {e['date']:<10} {e['kind']:<8} "
              f"{e['trials']:>6} {e['errors']:>3} {e['mean']:>6.3f} "
              f"{len(d):>5}  {e['label']}"
              + (f"  [{e['outcome']}]" if e.get("outcome") else ""))
    for e, d in zip(log, drops):
        if d:
            print(f"\nCases that dropped in iteration {e['n']} "
                  f"({e['label']}):")
            for i, was, now in d:
                print(f"  {i}: {was:.2f} -> {now:.2f}")
        if e.get("updated_cases"):
            print(f"\nIteration {e['n']}: expectation changed on purpose "
                  f"for {', '.join(e['updated_cases'])}")
    if a.csv:
        with open(a.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["n", "date", "kind", "label", "prompt_hash",
                        "trials", "errors", "mean", "drops", "outcome"])
            for e, d in zip(log, drops):
                w.writerow([e["n"], e["date"], e["kind"], e["label"],
                            e.get("prompt_hash", ""), e["trials"],
                            e["errors"], e["mean"], len(d),
                            e.get("outcome", "")])
        print(f"\nwrote {a.csv}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("add")
    p.add_argument("--log", required=True)
    p.add_argument("--run", required=True)
    p.add_argument("--kind", required=True,
                   choices=["baseline", "full", "stress", "verify"])
    p.add_argument("--label", required=True)
    p.add_argument("--change", action="append")
    p.add_argument("--outcome", default="")
    p.add_argument("--notes", default="")
    p.add_argument("--prompt-hash", default="")
    p.add_argument("--updated-cases", default="")
    p.set_defaults(fn=cmd_add)
    p = sub.add_parser("show")
    p.add_argument("--log", required=True)
    p.add_argument("--csv")
    p.set_defaults(fn=cmd_show)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
