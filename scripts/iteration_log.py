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

kind: baseline | full | stress | verify (iteration 0 is the baseline; the
last is a verify run with no change). "--change" is "file|change|reason"
and can be repeated. "--targets" names the cases or rules the change aims
at. "--outcome reverted" (or "rejected") keeps the entry in the log but
later runs are compared with the last entry that was KEPT, so a bad try
that was undone cannot hide a drop. A drop shown here is a candidate
regression: confirm it with a rerun of that case at 15-25 repeats (P15)
before it blocks a change. Do not log runs of the frozen test split. "--updated-cases c3,c8" lists
cases whose expectation was changed on purpose (with the reason in
--notes); they are not counted as drops. Rows come from measure_runs.py
or any file with {"id", "score", "error"} rows.
"""
import argparse
import csv
import datetime
import json
import os
import sys
import time
from collections import defaultdict

UNDONE = ("reverted", "rejected")


def read_log(path):
    try:
        with open(path, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]
    except FileNotFoundError:
        return []


def summarize(run_path):
    with open(run_path, encoding="utf-8") as f:
        rows = json.load(f)
    # Infrastructure errors (timeouts, 429s) are left out of the means, as
    # compare_programs.py does; other error rows count as scored failures.
    per, errors = defaultdict(list), 0
    for r in rows:
        infra = r.get("error") and r.get("error_kind") == "infrastructure"
        if r.get("error"):
            errors += 1
        if not infra:
            per[r["id"]].append(float(r["score"]))
    cases = {i: round(sum(v) / len(v), 4) for i, v in per.items()}
    ok = [x for v in per.values() for x in v]
    mean = round(sum(ok) / len(ok), 4) if ok else None
    hashes = {r.get("prompt_hash") for r in rows if r.get("prompt_hash")}
    models = {r.get("model") for r in rows if r.get("model")}
    reps = max((int(r.get("repeat", 0)) for r in rows), default=-1) + 1
    return {"trials": len(rows), "errors": errors, "mean": mean,
            "cases": cases, "cases_n": len({r["id"] for r in rows}),
            "repeats": reps, "model": ",".join(sorted(models)),
            "prompt_hash": ",".join(sorted(hashes))}


class Lock:
    """Cross-platform lock file, so two parallel 'add' calls cannot write
    the same iteration number."""
    def __init__(self, path):
        self.path = path + ".lock"

    def __enter__(self):
        for _ in range(200):
            try:
                self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL)
                return self
            except FileExistsError:
                time.sleep(0.05)
        sys.exit(f"could not lock the log ({self.path}); remove the file "
                 "if no other 'add' is running")

    def __exit__(self, *exc):
        os.close(self.fd)
        os.remove(self.path)


def cmd_add(a):
    s = summarize(a.run)
    changes = []
    for c in a.change or []:
        parts = (c.split("|") + ["", "", ""])[:3]
        changes.append({"file": parts[0], "change": parts[1],
                        "reason": parts[2]})
    with Lock(a.log):
        log = read_log(a.log)
        entry = {"n": len(log), "date": datetime.date.today().isoformat(),
                 "label": a.label, "kind": a.kind, "run_file": a.run,
                 "run_file_abs": os.path.abspath(a.run),
                 "changes": changes, "targets": a.targets,
                 "outcome": a.outcome, "notes": a.notes,
                 "updated_cases": a.updated_cases.split(",")
                 if a.updated_cases else [], **s}
        if a.prompt_hash:
            entry["prompt_hash"] = a.prompt_hash
        if not entry["prompt_hash"]:
            print("warning: no prompt hash in the rows or --prompt-hash; "
                  "results cannot be tied to a prompt version",
                  file=sys.stderr)
        with open(a.log, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    m = "n/a" if s["mean"] is None else s["mean"]
    print(f"added iteration {entry['n']} ({a.kind}): trials="
          f"{s['trials']} errors={s['errors']} mean={m}")


def drops_for(log):
    """Per entry: cases whose mean fell since the last KEPT run that had
    them. Entries marked reverted/rejected are compared but never become
    the reference for later runs."""
    last, out = {}, []
    for e in log:
        skip = set(e.get("updated_cases", []))
        kept = e.get("outcome") not in UNDONE
        d = []
        for i, m in e["cases"].items():
            if i in last and i not in skip and m < last[i] - 1e-9:
                d.append((i, last[i], m))
            if kept:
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
              f"{e['trials']:>6} {e['errors']:>3} "
              f"{('n/a' if e['mean'] is None else format(e['mean'], '.3f')):>6} "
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
    if any(drops):
        print("\nA drop is a candidate regression: confirm it with a rerun "
              "of that case at 15-25 repeats before it blocks a change.")
    if a.csv:
        with open(a.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["n", "date", "kind", "label", "model",
                        "prompt_hash", "repeats", "trials", "errors",
                        "mean", "drops", "outcome"])
            for e, d in zip(log, drops):
                w.writerow([e["n"], e["date"], e["kind"], e["label"],
                            e.get("model", ""), e.get("prompt_hash", ""),
                            e.get("repeats", ""), e["trials"], e["errors"],
                            "n/a" if e["mean"] is None else e["mean"],
                            len(d), e.get("outcome", "")])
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
    p.add_argument("--targets", default="",
                   help="cases or rule IDs the change aims at")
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
