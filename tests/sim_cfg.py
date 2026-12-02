import importlib.util, json, os, subprocess, sys, tempfile
import numpy as np
spec = importlib.util.spec_from_file_location("cp", ""+os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","scripts","compare_programs.py")+"")
cp = importlib.util.module_from_spec(spec); spec.loader.exec_module(cp)

def make(rng, T=30, per=6, delta=0.0, topic_sd=0.03):
    ids, topics, b, c = [], [], [], []
    for t in range(T):
        p = rng.beta(5, 3); dt = delta + rng.normal(0, topic_sd)
        for k in range(per):
            u = rng.random()
            ids.append(f"t{t}-{k}"); topics.append(f"t{t}")
            b.append(float(u < p)); c.append(float(u < min(1, max(0, p + dt))))
    return ids, topics, b, c

def pack(ids, topics, s):
    return (dict(zip(ids, s)), dict(zip(ids, topics)), 0, {1}, {})

def run(delta, reps=300, margin=0.03, T=30, per=6):
    rng = np.random.default_rng(7); cnt = {}
    for r in range(reps):
        ids, topics, b, c = make(rng, T=T, per=per, delta=delta)
        res = cp.compare(pack(ids, topics, b), pack(ids, topics, c),
                         n_boot=1000, seed=r, margin=margin)
        cnt[res["decision"]] = cnt.get(res["decision"], 0) + 1
    return {k: v / reps for k, v in sorted(cnt.items())}

r0 = run(0.0); r1 = run(-0.01); r6 = run(-0.06); r0big = run(0.0, T=60, per=10)
print("true diff  0.00, margin 0.03, 180 cases:", r0)
print("true diff -0.01, margin 0.03, 180 cases:", r1)
print("true diff -0.06, margin 0.03, 180 cases:", r6)
print("true diff  0.00, margin 0.03, 600 cases:", r0big)
assert r0.get("INFERIOR", 0) == 0 and r0big.get("NON_INFERIOR", 0) >= 0.85
assert r6.get("NON_INFERIOR", 0) <= 0.03 and r6.get("INFERIOR", 0) >= 0.2

# CLI with cost column and margin
rng = np.random.default_rng(3)
ids, topics, b, c = make(rng, delta=-0.005)
d = tempfile.mkdtemp()
rows = lambda s, cost: [{"id": i, "topic": t, "score": x, "cost": cost, "error": False}
                         for i, t, x in zip(ids, topics, s)]
json.dump(rows(b, 0.010), open(f"{d}/best.json", "w"))
json.dump(rows(c, 0.002), open(f"{d}/cheap.json", "w"))
out = subprocess.run([sys.executable, ""+os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","scripts","compare_programs.py")+"",
                      f"{d}/best.json", f"{d}/cheap.json", "--noninferior-margin", "0.03",
                      "--n-candidates", "4"], capture_output=True, text=True)
print(out.stdout[-700:], out.stderr[-300:])

e1 = run(-0.03); e2 = run(-0.03, T=60, per=10)
print("EDGE true diff -0.03 (= margin), 180 cases:", e1)
print("EDGE true diff -0.03 (= margin), 600 cases:", e2)
# at the margin the false NON_INFERIOR rate stays near 5% (about 6% seen)
assert e1.get("NON_INFERIOR", 0) <= 0.10 and e2.get("NON_INFERIOR", 0) <= 0.10
print("cfg checks passed")
