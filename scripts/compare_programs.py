#!/usr/bin/env python3
"""Compare a candidate program with a baseline on the same test cases.

Input: two JSON files, each a list of rows like
  {"id": "case-1", "topic": "billing", "score": 1.0, "error": false,
   "cost": 0.0012}
"cost" (dollars or tokens per call) is optional. Several rows with the same
id (repeat runs) are averaged per case. Scores must be on the same scale
(for example 0 to 1).

Error rows: a row with "error": true and "error_kind": "infrastructure"
(timeout, rate limit, connection drop; measure_runs.py writes this) is left
out, because it says nothing about the prompt. If that leaves a case with
no usable trial, the script stops and tells you to rerun the errors
(measure_runs.py --rerun-errors FILE). Any other row with "error": true
(for example a program crash or a metric exception) counts as scored, and
a warning says how many there were.

Method: paired difference per case, then a cluster bootstrap that resamples
whole topics, because cases from one topic are not independent.

Usage:
  # Is the candidate clearly better than the baseline?
  python compare_programs.py baseline.json candidate.json \
      --min-gain 0.02 --n-candidates 2

  # Is a cheaper setting (candidate) as good as the best one (baseline),
  # within a margin of 1 point?
  python compare_programs.py best.json cheaper.json \
      --noninferior-margin 0.01 --n-candidates 5
"""
import argparse
import json
import math
import sys
from collections import defaultdict
from statistics import NormalDist

import numpy as np


def load(path):
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    per_id = defaultdict(list)
    per_cost = defaultdict(list)
    topic = {}
    errors = infra = 0
    for r in rows:
        if r.get("topic") in (None, ""):
            sys.exit(f"Row with id {r.get('id')!r} in {path} has no 'topic'. "
                     "Every row must carry a topic: without it all cases "
                     "count as one cluster and the interval is far too "
                     "narrow.")
        topic[r["id"]] = r["topic"]
        if r.get("error"):
            errors += 1
            if r.get("error_kind") == "infrastructure":
                infra += 1          # says nothing about the prompt: leave out
                continue
        per_id[r["id"]].append(float(r["score"]))
        if r.get("cost") is not None:
            per_cost[r["id"]].append(float(r["cost"]))
    lost = sorted(i for i in topic if i not in per_id)
    if lost:
        sys.exit(f"{path}: {len(lost)} case(s) have only infrastructure "
                 f"errors and no usable trial, for example {lost[:5]}. "
                 "Rerun them: measure_runs.py --rerun-errors FILE")
    if infra:
        print(f"warning: {path}: {infra} infrastructure error trial(s) "
              "were left out of the means (rerun them if many).",
              file=sys.stderr)
    if errors - infra:
        print(f"warning: {path}: {errors - infra} other error trial(s) "
              "count as scored (program crash or metric exception).",
              file=sys.stderr)
    means = {i: float(np.mean(v)) for i, v in per_id.items()}
    costs = {i: float(np.mean(v)) for i, v in per_cost.items()}
    reps = {len(v) for v in per_id.values()}
    return means, topic, errors, reps, costs


def exact_mcnemar(b, c):
    """Two-sided exact McNemar p-value from the discordant counts."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def compare(base, cand, min_gain=0.02, n_candidates=1, alpha=0.05,
            n_boot=10000, seed=0, margin=None):
    base_s, base_topic, base_err, base_reps, base_cost = base
    cand_s, cand_topic, cand_err, cand_reps, cand_cost = cand
    if set(base_s) != set(cand_s):
        missing = set(base_s) ^ set(cand_s)
        sys.exit("The two files must contain the same case ids. "
                 f"Mismatch, for example: {sorted(missing)[:5]}")
    ids = sorted(base_s)
    d = np.array([cand_s[i] - base_s[i] for i in ids])
    topics = np.array([base_topic[i] for i in ids])
    if any(cand_topic[i] != base_topic[i] for i in ids):
        sys.exit("The same case id has different topics in the two files.")

    uniq = np.unique(topics)
    sum_d = np.array([d[topics == t].sum() for t in uniq])
    cnt = np.array([(topics == t).sum() for t in uniq], dtype=float)

    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(uniq), size=(n_boot, len(uniq)))
    stats = sum_d[idx].sum(axis=1) / cnt[idx].sum(axis=1)

    a = alpha / max(1, n_candidates)  # Bonferroni
    lo, hi = np.quantile(stats, [a / 2, 1 - a / 2])
    se = float(stats.std(ddof=1))
    z = NormalDist().inv_cdf
    mde = (z(1 - a / 2) + z(0.8)) * se  # about 80% power

    out = {
        "cases": len(ids),
        "topics": int(len(uniq)),
        "baseline_mean": float(np.mean([base_s[i] for i in ids])),
        "candidate_mean": float(np.mean([cand_s[i] for i in ids])),
        "diff": float(d.mean()),
        "ci_level": 1 - a,
        "ci_low": float(lo),
        "ci_high": float(hi),
        "min_detectable_gain": float(mde),
        "errors_baseline": base_err,
        "errors_candidate": cand_err,
        "repeats": sorted(base_reps | cand_reps),
    }

    warnings = []
    if len(uniq) < 20:
        warnings.append(f"Only {len(uniq)} topics: the cluster bootstrap is "
                        "unreliable with fewer than about 20 topics; treat "
                        "the interval as optimistic.")
    if a / 2 * n_boot < 20:
        warnings.append(f"--n-candidates {n_candidates} with --n-boot "
                        f"{n_boot} leaves only {a / 2 * n_boot:.1f} bootstrap "
                        "samples in each tail, so the interval is unstable. "
                        "--n-candidates should be the number of candidates "
                        "compared on this data (finalists on the test "
                        "split, cheaper settings in the configuration "
                        "step), not the number of trials or seeds.")
    if warnings:
        out["warnings"] = warnings

    if len(base_cost) == len(ids) and len(cand_cost) == len(ids):
        mb = float(np.mean([base_cost[i] for i in ids]))
        mc = float(np.mean([cand_cost[i] for i in ids]))
        out["mean_cost_baseline"] = mb
        out["mean_cost_candidate"] = mc
        out["cost_ratio"] = mc / mb if mb > 0 else None

    all_scores = list(base_s.values()) + list(cand_s.values())
    if all(s in (0.0, 1.0) for s in all_scores):
        b = sum(1 for i in ids if base_s[i] == 1 and cand_s[i] == 0)
        c = sum(1 for i in ids if base_s[i] == 0 and cand_s[i] == 1)
        out["mcnemar"] = {"baseline_only_correct": b,
                          "candidate_only_correct": c,
                          "p_value": exact_mcnemar(b, c)}

    if margin is not None:
        # Non-inferiority: is the candidate at most `margin` worse than the
        # baseline? Uses the lower end of the two-sided interval at the same
        # alpha. It is not exactly conservative: tests/sim_cfg.py measured a
        # false NON_INFERIOR rate of about 6% at the margin with 30 topics.
        out["margin"] = margin
        if lo > -margin:
            out["decision"] = "NON_INFERIOR"
            out["note"] = ("The candidate is not worse than the baseline by "
                           "more than the margin. If it is cheaper, prefer it.")
        elif hi < -margin:
            out["decision"] = "INFERIOR"
            out["note"] = "The candidate is worse by more than the margin."
        else:
            out["decision"] = "INCONCLUSIVE"
            out["note"] = ("Not enough data to show the candidate is within "
                           "the margin. This is not proof that it is worse.")
    elif lo > min_gain:
        out["decision"] = "ACCEPT"
        out["note"] = "The whole interval is above the minimum gain."
    elif hi < 0:
        out["decision"] = "REJECT"
        out["note"] = "The candidate is clearly worse than the baseline."
    elif lo > 0:
        out["decision"] = "INCONCLUSIVE"
        out["note"] = ("Better than baseline, but not shown to reach the "
                       "minimum gain.")
    else:
        out["decision"] = "INCONCLUSIVE"
        out["note"] = ("The interval includes zero: this test set cannot "
                       "tell the two apart. This is not proof of no difference.")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("baseline")
    ap.add_argument("candidate")
    ap.add_argument("--min-gain", type=float, default=0.02)
    ap.add_argument("--n-candidates", type=int, default=1)
    ap.add_argument("--noninferior-margin", type=float, default=None)
    ap.add_argument("--alpha", type=float, default=0.05)
    ap.add_argument("--n-boot", type=int, default=10000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--exit-code", action="store_true",
                    help="exit 0 for ACCEPT/NON_INFERIOR, 1 for "
                         "REJECT/INFERIOR, 2 for INCONCLUSIVE (for CI)")
    args = ap.parse_args()
    res = compare(load(args.baseline), load(args.candidate), args.min_gain,
                  args.n_candidates, args.alpha, args.n_boot, args.seed,
                  args.noninferior_margin)
    print(json.dumps(res, indent=2))
    if args.exit_code:
        sys.exit({"ACCEPT": 0, "NON_INFERIOR": 0, "REJECT": 1,
                  "INFERIOR": 1}.get(res["decision"], 2))


if __name__ == "__main__":
    main()
