import importlib.util, json, sys, tempfile, os
import numpy as np
spec = importlib.util.spec_from_file_location("cp", ""+os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","scripts","compare_programs.py")+"")
cp = importlib.util.module_from_spec(spec); spec.loader.exec_module(cp)

def make(rng, T=30, per=6, delta=0.0, topic_sd=0.05, clustered_noise=True):
    ids, topics, b, c, true = [], [], [], [], []
    for t in range(T):
        p = rng.beta(5, 3)                 # topic difficulty
        dt = delta + (rng.normal(0, topic_sd) if clustered_noise else 0)
        for k in range(per):
            u = rng.random()
            pb, pc = p, min(1, max(0, p + dt))
            ids.append(f"t{t}-{k}"); topics.append(f"t{t}")
            b.append(float(u < pb)); c.append(float(u < pc)); true.append(pc - pb)
    return ids, topics, b, c, float(np.mean(true))

def pack(ids, topics, s):
    sc = {i: x for i, x in zip(ids, s)}; tp = dict(zip(ids, topics))
    return (sc, tp, 0, {1}, {})

def run(delta, reps, naive=False, B=1000, seed=1, min_gain=0.02):
    rng = np.random.default_rng(seed)
    acc = rej = cover = excl0 = 0
    for r in range(reps):
        ids, topics, b, c, true = make(rng, delta=delta)
        tp = ids if naive else topics          # naive: each case its own cluster
        res = cp.compare(pack(ids, tp, b), pack(ids, tp, c), min_gain=min_gain, n_boot=B, seed=r)
        acc += res["decision"] == "ACCEPT"
        rej += res["decision"] == "REJECT"
        cover += res["ci_low"] <= true <= res["ci_high"]
        excl0 += (res["ci_low"] > 0) or (res["ci_high"] < 0)
    return dict(accept=acc/reps, reject=rej/reps, coverage=cover/reps, ci_excludes_zero=excl0/reps)

reps = 400
null = run(0.0, reps)
print("NULL (true gain 0), cluster bootstrap :", null)
print("NULL (true gain 0), naive per-case    :", run(0.0, reps, naive=True))
real = run(0.08, reps)
print("REAL gain +0.08, cluster bootstrap    :", real)

# checks (bounds leave room for simulation noise)
assert null["accept"] <= 0.03, null
assert null["ci_excludes_zero"] <= 0.09, null
assert 0.90 <= null["coverage"] <= 0.995, null
assert real["accept"] >= 0.75 and real["reject"] <= 0.02, real
assert real["coverage"] >= 0.90, real
print("sim checks passed")

# CLI + file path test and McNemar
rng = np.random.default_rng(5)
ids, topics, b, c, true = make(rng, delta=0.08)
d = tempfile.mkdtemp()
for name, s in (("base", b), ("cand", c)):
    rows = [{"id": i, "topic": t, "score": x, "error": False} for i, t, x in zip(ids, topics, s)]
    json.dump(rows + rows[:0], open(os.path.join(d, name + ".json"), "w"))
print(os.popen(f"python3 "+os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","scripts","compare_programs.py")+f" {d}/base.json {d}/cand.json --min-gain 0.02 --n-candidates 2").read())
print("true gain in this sample:", round(true, 4))
