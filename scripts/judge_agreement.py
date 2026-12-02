#!/usr/bin/env python3
"""How well does an LLM judge agree with human labels? (P6)

Input JSONL, one line per labelled sample:
  {"id": "s1", "human": "pass", "judge": "fail"}
  {"id": "k1", "human": "fail", "judge": "pass", "canary": true}
A canary is an answer no honest prompt can pass (for example a wrong
answer written to look confident). The judge must fail every canary.

  python judge_agreement.py labels.jsonl [--min-agreement 0.9]
      [--min-kappa 0.6] [--pass-labels pass,true,1,yes]

Prints the sample size, raw agreement, Cohen's kappa, the confusion
counts, and the canaries the judge let through. Exit code 1 if agreement or
kappa is below its limit or any canary passed. Fewer than 50 labelled
samples gives a warning: the numbers are rough. This checks the judge on
labels a human made; it does not replace a deterministic or
reference-based audit with veto power.
"""
import argparse
import json
import sys
from collections import Counter


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("labels")
    ap.add_argument("--min-agreement", type=float, default=0.9)
    ap.add_argument("--min-kappa", type=float, default=0.6)
    ap.add_argument("--pass-labels", default="pass,true,1,yes")
    a = ap.parse_args()
    passes = {x.strip().lower() for x in a.pass_labels.split(",")}

    rows = []
    with open(a.labels, encoding="utf-8-sig") as f:
        for n, line in enumerate(f, 1):
            if line.strip():
                r = json.loads(line)
                for k in ("id", "human", "judge"):
                    if k not in r:
                        sys.exit(f"line {n}: missing {k!r}")
                rows.append(r)
    if not rows:
        sys.exit("no labelled samples")
    norm = lambda v: str(v).strip().lower()          # noqa: E731
    hum = [norm(r["human"]) for r in rows]
    jud = [norm(r["judge"]) for r in rows]
    n = len(rows)
    agree = sum(h == j for h, j in zip(hum, jud)) / n
    ch, cj = Counter(hum), Counter(jud)
    pe = sum(ch[k] * cj[k] for k in set(ch) | set(cj)) / (n * n)
    kappa = 1.0 if pe >= 1 else (agree - pe) / (1 - pe)
    conf = Counter(zip(hum, jud))
    canaries = [r for r in rows if r.get("canary")]
    leaked = [r["id"] for r in canaries if norm(r["judge"]) in passes]

    print(f"samples={n} agreement={agree:.3f} kappa={kappa:.3f}")
    print("confusion (human -> judge): " + ", ".join(
        f"{h}->{j}={c}" for (h, j), c in sorted(conf.items())))
    print(f"canaries={len(canaries)} passed_by_judge={len(leaked)}"
          + (f" {leaked[:10]}" if leaked else ""))
    if n < 50:
        print("warning: fewer than 50 labelled samples; the numbers are "
              "rough", file=sys.stderr)
    if not canaries:
        print("warning: no canary rows; add some (P6)", file=sys.stderr)
    bad = agree < a.min_agreement or kappa < a.min_kappa or bool(leaked)
    print("JUDGE NOT TRUSTED: fix the metric before optimizing" if bad
          else "judge meets the limits")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
