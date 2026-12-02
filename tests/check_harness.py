"""Smoke test for scripts/measure_runs.py and scripts/iteration_log.py.

Uses a fake runner (no model calls). Checks: rows carry topic and prompt
hash, a transient error is retried, a permanent error is kept apart from
prompt failures, output feeds compare_programs.py, and the iteration log
names a case that got worse. Run: python tests/check_harness.py
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
S = os.path.join(HERE, "..", "scripts")

RUNNER = '''
import threading
_seen = {}
_lock = threading.Lock()
def run(case):
    k = case["id"]
    if k == "flaky":                      # fails once with a 429, then works
        with _lock:
            n = _seen[k] = _seen.get(k, 0) + 1
        if n == 1:
            raise RuntimeError("429 rate limit")
        return 1.0
    if k == "broken":
        raise ValueError("bad fixture")   # runner bug, not retried
    if k == "hard":
        return {"score": 0.0, "feedback": "missed rule R2"}
    return {"score": 1.0, "cost": 0.001}
'''


def sh(args, cwd, ok=(0,)):
    p = subprocess.run([sys.executable] + args, cwd=cwd, text=True,
                       capture_output=True)
    assert p.returncode in ok, (args, p.returncode, p.stdout, p.stderr)
    return p


def main():
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "fake.py"), "w").write(RUNNER)
        open(os.path.join(d, "prompt.txt"), "w").write("be precise")
        ids = ["a1", "a2", "b1", "b2", "hard", "flaky", "broken"]
        with open(os.path.join(d, "cases.jsonl"), "w") as f:
            for i in ids:
                f.write(json.dumps({"id": i, "topic": i[0] if len(i) == 2
                                    else i, "input": "x"}) + "\n")
        base = ["--cases", "cases.jsonl", "--runner", "fake:run",
                "--repeats", "3", "--workers", "4", "--backoff", "0.01",
                "--prompt-file", "prompt.txt"]
        p = sh([os.path.join(S, "measure_runs.py")] + base +
               ["--out", "r/one.json"], d, ok=(3,))
        assert "TOTAL cases=7 trials=21" in p.stdout, p.stdout
        assert "errors=3" in p.stdout and "runner=3" in p.stdout, p.stdout
        assert "missed rule R2" in p.stdout
        rows = json.load(open(os.path.join(d, "r", "one.json")))
        assert all(r["topic"] and r["prompt_hash"] for r in rows)
        flaky = [r for r in rows if r["id"] == "flaky"]
        assert not any(r["error"] for r in flaky), "429 should be retried"
        broken = [r for r in rows if r["id"] == "broken"]
        assert all(r["error"] and r["error_kind"] == "runner" for r in broken)

        # second run where "a1" gets worse
        rows2 = [dict(r) for r in rows]
        for r in rows2:
            if r["id"] == "a1":
                r["score"] = 0.0
        json.dump(rows2, open(os.path.join(d, "r", "two.json"), "w"))
        log = "it.jsonl"
        sh([os.path.join(S, "iteration_log.py"), "add", "--log", log,
            "--kind", "baseline", "--label", "start", "--run",
            "r/one.json"], d)
        sh([os.path.join(S, "iteration_log.py"), "add", "--log", log,
            "--kind", "full", "--label", "edit R2", "--run",
            "r/two.json", "--change", "prompt.txt|R2|failed on b1"], d)
        p = sh([os.path.join(S, "iteration_log.py"), "show", "--log", log,
                "--csv", "p.csv"], d)
        assert "a1: 1.00 -> 0.00" in p.stdout, p.stdout
        assert os.path.exists(os.path.join(d, "p.csv"))

        # feeds the statistics script (errors dropped: rerun first)
        good = [r for r in rows if not r["error"]]
        better = [dict(r) for r in good]
        json.dump(good, open(os.path.join(d, "r", "g1.json"), "w"))
        json.dump(better, open(os.path.join(d, "r", "g2.json"), "w"))
        sh([os.path.join(S, "compare_programs.py"), "r/g1.json",
            "r/g2.json", "--min-gain", "0.02", "--n-candidates", "1"],
           d, ok=(0, 1, 2))
    print("harness checks passed")


if __name__ == "__main__":
    main()
