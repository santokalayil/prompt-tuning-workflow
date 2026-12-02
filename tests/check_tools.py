"""Behaviour checks for the fixes in measure_runs, compare_programs,
iteration_log, to_rows, lint_prompt and judge_agreement.
Run: python tests/check_tools.py"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
S = os.path.join(ROOT, "scripts")


def sh(args, cwd, ok=(0,)):
    p = subprocess.run([sys.executable] + args, cwd=cwd, text=True,
                       capture_output=True)
    assert p.returncode in ok, (args, p.returncode, p.stdout, p.stderr)
    return p


def wj(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(obj, open(path, "w"))


def check_transient():
    spec = importlib.util.spec_from_file_location(
        "mr", os.path.join(S, "measure_runs.py"))
    mr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mr)
    yes = [RuntimeError("HTTP 429 Too Many Requests"),
           ConnectionResetError("x"), TimeoutError("x"),
           RuntimeError("Read timed out"),
           RuntimeError("EOF occurred in violation of protocol"),
           RuntimeError("503 Service Unavailable")]
    no = [ValueError("Invalid JSON: EOF while parsing a value"),
          KeyError("connection_id"), ValueError("expected 4290"),
          ValueError("got 1502 tokens"), KeyError("classless"),
          KeyError("timeout_policy")]
    assert all(mr.is_transient(e) for e in yes), "missed a transient error"
    assert not any(mr.is_transient(e) for e in no), "false positive"


def check_runner_flow(d):
    open(os.path.join(d, "flaky_runner.py"), "w").write(
        "import os\n"
        "def run(case):\n"
        "    if os.path.exists('down.flag'):\n"
        "        raise ConnectionError('network down')\n"
        "    if case['id'] == 'x1':\n"
        "        return {'score': 0.0, 'feedback': 'secret reason'}\n"
        "    return 1.0\n")
    with open(os.path.join(d, "cases.jsonl"), "w") as f:
        for i, st in (("a1", None), ("a2", None), ("x1", None),
                      ("e1", "exploratory")):
            c = {"id": i, "topic": i[0], "input": "t"}
            if st:
                c["status"] = st
            f.write(json.dumps(c) + "\n")
    base = ["--cases", "cases.jsonl", "--runner", "flaky_runner:run",
            "--repeats", "2", "--retries", "0", "--workers", "2"]
    open(os.path.join(d, "down.flag"), "w").write("1")
    p = sh([os.path.join(S, "measure_runs.py")] + base +
           ["--out", "r/a.json"], d, ok=(3,))
    assert "skipped (not confirmed): exploratory=1" in p.stdout, p.stdout
    assert "infrastructure=6" in p.stdout, p.stdout        # 3 cases x 2
    os.remove(os.path.join(d, "down.flag"))
    p = sh([os.path.join(S, "measure_runs.py")] + base +
           ["--rerun-errors", "r/a.json"], d)
    rows = json.load(open(os.path.join(d, "r", "a.json")))
    assert len(rows) == 6 and not any(r["error"] for r in rows), rows
    assert "errors=0" in p.stdout, p.stdout
    # test-split mode: no per-case lines, no feedback stored
    p = sh([os.path.join(S, "measure_runs.py")] + base +
           ["--aggregate-only", "--out", "r/t.json"], d)
    assert "x1" not in p.stdout and "secret reason" not in p.stdout, p.stdout
    assert "TOTAL" in p.stdout
    assert all("feedback" not in r for r in json.load(
        open(os.path.join(d, "r", "t.json"))))
    p = sh([os.path.join(S, "measure_runs.py")] + base +
           ["--out", "r/n.json"], d)
    assert "x1" in p.stdout and "secret reason" in p.stdout


def check_compare(d):
    def rows(err_ids=()):
        out = []
        for t in range(30):
            for k in range(2):
                cid = f"t{t}-{k}"
                for rep in range(2):
                    bad = cid in err_ids and rep == 0
                    out.append({"id": cid, "topic": f"t{t}", "repeat": rep,
                                "score": 0.0 if bad else 1.0, "error": bad,
                                **({"error_kind": "infrastructure"}
                                   if bad else {})})
        return out
    wj(os.path.join(d, "c", "base.json"), rows())
    wj(os.path.join(d, "c", "cand.json"),
       rows({f"t{t}-0" for t in range(10)}))
    p = sh([os.path.join(S, "compare_programs.py"), "c/base.json",
            "c/cand.json", "--min-gain", "0.02", "--exit-code"], d,
           ok=(2,))
    res = json.loads(p.stdout)
    assert res["decision"] == "INCONCLUSIVE" and abs(res["diff"]) < 1e-9, res
    assert "infrastructure error" in p.stderr, p.stderr
    # a case with only infrastructure errors stops the script
    only = [r for r in rows() if r["id"] != "t0-0"] + [
        {"id": "t0-0", "topic": "t0", "score": 0.0, "error": True,
         "error_kind": "infrastructure"}]
    wj(os.path.join(d, "c", "lost.json"), only)
    p = sh([os.path.join(S, "compare_programs.py"), "c/base.json",
            "c/lost.json"], d, ok=(1,))
    assert "--rerun-errors" in p.stderr, p.stderr


def check_log(d):
    def r(a1):
        return [{"id": "a1", "topic": "a", "score": a1, "error": False,
                 "prompt_hash": "h"},
                {"id": "b1", "topic": "b", "score": 1.0, "error": False,
                 "prompt_hash": "h"}]
    for k, v in (("l0", 1.0), ("l1", 0.0), ("l2", 0.33)):
        wj(os.path.join(d, "l", k + ".json"), r(v))
    log = os.path.join(d, "l", "it.jsonl")
    for k, kind, out in (("l0", "baseline", "kept"), ("l1", "full",
                         "reverted"), ("l2", "full", "kept")):
        sh([os.path.join(S, "iteration_log.py"), "add", "--log", log,
            "--kind", kind, "--label", k, "--run",
            os.path.join(d, "l", k + ".json"), "--outcome", out], d)
    assert not os.path.exists(log + ".lock")
    p = sh([os.path.join(S, "iteration_log.py"), "show", "--log", log], d)
    assert "Cases that dropped in iteration 2" in p.stdout, p.stdout
    assert "a1: 1.00 -> 0.33" in p.stdout, p.stdout
    ns = [json.loads(x)["n"] for x in open(log)]
    assert ns == [0, 1, 2], ns


def check_rows_lint_judge(d):
    c = os.path.join(d, "t.csv")
    open(c, "w", encoding="utf-8-sig").write(
        "case,ok,src,status,err\na,yes,r1,confirmed,no\n"
        "b,no,r2,exploratory,no\nc,1,r3,confirmed,yes\n")
    o = os.path.join(d, "rows.json")
    p = sh([os.path.join(S, "to_rows.py"), c, "--id-col", "case",
            "--passed-col", "ok", "--topic-col", "src", "--status-col",
            "status", "--error-col", "err", "--out", o], d)
    rows = json.load(open(o))
    assert [r["id"] for r in rows] == ["a", "c"], rows
    assert rows[1]["error"] and rows[1]["error_kind"] == "infrastructure"
    assert "exploratory=1" in p.stdout
    open(c, "w").write("case,ok,src\na,,r1\n")
    sh([os.path.join(S, "to_rows.py"), c, "--id-col", "case", "--passed-col",
        "ok", "--topic-col", "src", "--out", o], d, ok=(1,))

    good = os.path.join(d, "good.txt")
    open(good, "w").write("R1 The reply must name the order.\n"
                          "R2 Answer only if the order exists.\n")
    sh([os.path.join(S, "lint_prompt.py"), "--prompt", good], d)
    bad = os.path.join(d, "bad.txt")
    open(bad, "w").write("You may consider the order id.\n"
                         "Check where is my parcel today please now.\n")
    cs = os.path.join(d, "cs.jsonl")
    open(cs, "w").write(json.dumps({"id": "c1", "input":
                                    "where is my parcel today please now"})
                        + "\n")
    p = sh([os.path.join(S, "lint_prompt.py"), "--prompt", bad, "--cases",
            cs], d, ok=(1,))
    assert "soft word 'may'" in p.stdout and "leak: case c1" in p.stdout
    assert "no rule IDs" in p.stdout

    lab = os.path.join(d, "lab.jsonl")
    with open(lab, "w") as f:
        for i in range(60):
            lbl = "pass" if i % 2 else "fail"
            f.write(json.dumps({"id": i, "human": lbl, "judge": lbl}) + "\n")
        f.write(json.dumps({"id": "k", "human": "fail", "judge": "fail",
                            "canary": True}) + "\n")
    sh([os.path.join(S, "judge_agreement.py"), lab], d)
    with open(lab, "a") as f:
        f.write(json.dumps({"id": "k2", "human": "fail", "judge": "pass",
                            "canary": True}) + "\n")
    sh([os.path.join(S, "judge_agreement.py"), lab], d, ok=(1,))


def main():
    check_transient()
    for fn in (check_runner_flow, check_compare, check_log,
               check_rows_lint_judge):
        with tempfile.TemporaryDirectory() as d:
            fn(d)
    print("tool checks passed")


if __name__ == "__main__":
    main()
