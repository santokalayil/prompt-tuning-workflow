"""Smoke test for scripts/build_report_xlsx.py. Run: python tests/check_report.py"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def sh(args, cwd):
    p = subprocess.run([sys.executable] + args, cwd=cwd, text=True,
                       capture_output=True)
    assert p.returncode == 0, (args, p.stdout, p.stderr)
    return p


def rows(scores, fb=None):
    return [{"id": i, "topic": i[0], "score": s, "error": False,
             "prompt_hash": "abc123",
             **({"feedback": fb} if fb and s < 1 else {})}
            for i, s in scores.items()]


def main():
    from openpyxl import load_workbook
    S = os.path.join(ROOT, "scripts")
    with tempfile.TemporaryDirectory() as d:
        runs = {"r1": rows({"a1": 1, "a2": 0, "b1": 1}, "missed R2"),
                "r2": rows({"a1": 0, "a2": 1, "b1": 1}, "broke R1"),
                "r3": rows({"a2": 1})}
        for k, v in runs.items():
            json.dump(v, open(os.path.join(d, k + ".json"), "w"))
        log = os.path.join(d, "it.jsonl")
        for k, kind in (("r1", "baseline"), ("r2", "full"), ("r3", "stress")):
            sh([os.path.join(S, "iteration_log.py"), "add", "--log", log,
                "--kind", kind, "--label", k, "--run", k + ".json",
                "--change", "p.txt|edit " + k + "|why"], d)
        out = os.path.join(d, "out", "rep.xlsx")
        sh([os.path.join(S, "build_report_xlsx.py"), "--log", log, "--out",
            out, "--title", "T", "--open-item", "R2 still weak"], d)
        wb = load_workbook(out)
        assert wb.sheetnames == ["Summary", "Iterations", "Changes",
                                 "Results", "Row progression", "Failures"]
        sm = wb["Summary"]
        assert sm["A1"].value == "T" and "change" in sm["A2"].value
        assert len(sm._charts) == 1
        texts = [c.value for row in sm.iter_rows() for c in row if c.value]
        assert "R2 still weak" in texts
        fl = [[c.value for c in r] for r in wb["Failures"].iter_rows(min_row=2)]
        assert any(r[1] == "a1" and "broke R1" in str(r[3]) for r in fl), fl
        rp = wb["Row progression"]
        assert rp["B2"].value == 1.0 and rp["C2"].value == 0.0
    print("report checks passed")


if __name__ == "__main__":
    main()
