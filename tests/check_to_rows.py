"""Smoke test for scripts/to_rows.py and the demo in docs/integration.md.
Run: python tests/check_to_rows.py"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def sh(args, cwd=ROOT, ok=(0,)):
    p = subprocess.run([sys.executable] + args, cwd=cwd, text=True,
                       capture_output=True)
    assert p.returncode in ok, (args, p.returncode, p.stdout, p.stderr)
    return p


def main():
    with tempfile.TemporaryDirectory() as d:
        csvp = os.path.join(d, "t.csv")
        open(csvp, "w").write("case,ok,source,cost\n"
                              "a,yes,r1,0.1\na,no,r1,0.1\nb,1,r2,\n")
        out = os.path.join(d, "o.json")
        sh(["scripts/to_rows.py", csvp, "--id-col", "case", "--passed-col",
            "ok", "--topic-col", "source", "--cost-col", "cost",
            "--out", out])
        rows = json.load(open(out))
        assert [r["score"] for r in rows] == [1.0, 0.0, 1.0], rows
        assert rows[0]["cost"] == 0.1 and "cost" not in rows[2]

        jl = os.path.join(d, "c.jsonl")
        open(jl, "w").write('{"id":"REQ-1-a","passes":3,"n":4}\n'
                            '{"id":"REQ-2-b","passes":4,"n":4}\n')
        sh(["scripts/to_rows.py", jl, "--id-col", "id", "--passes-col",
            "passes", "--trials-col", "n", "--topic-regex",
            r"^(REQ-\d+)", "--out", out])
        rows = json.load(open(out))
        assert rows[0]["score"] == 0.75 and rows[0]["topic"] == "REQ-1"

        # missing topic stops the script; bad flag combination stops it
        open(csvp, "w").write("case,ok,source\na,yes,\n")
        sh(["scripts/to_rows.py", csvp, "--id-col", "case", "--passed-col",
            "ok", "--topic-col", "source", "--out", out], ok=(1,))
        sh(["scripts/to_rows.py", csvp, "--id-col", "case", "--out", out],
           ok=(1,))

        # the demo from docs/integration.md
        run1 = os.path.join(d, "demo", "run1.json")
        p = sh(["scripts/measure_runs.py", "--cases", "examples/cases.jsonl",
                "--runner", "examples.demo_runner:run", "--repeats", "5",
                "--workers", "4", "--setting", "demo", "--out", run1])
        assert "TOTAL cases=7 trials=35" in p.stdout, p.stdout
        sh(["scripts/iteration_log.py", "add", "--log",
            os.path.join(d, "it.jsonl"), "--kind", "baseline", "--label",
            "demo", "--run", run1])
    print("to_rows and demo checks passed")


if __name__ == "__main__":
    main()
