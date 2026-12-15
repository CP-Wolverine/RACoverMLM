#!/usr/bin/env python3
"""Check benchmark instances on the artifact's reference evaluator (scripts/dl.py).

Evaluates each instance in batch mode (one req/2 fact per pending request) and
compares decision, conflict, |App| and |Eff| of every request with expected.txt,
which the generator computed with the independent set-based semantics.
The reference evaluator is for conformance, not speed.

  python3 bench_reference.py instances results/bench_reference.csv [--max-facts 100000] [--single N]

--single N additionally evaluates the first N requests one at a time.
"""
import csv, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
from dl import Program, parse


def arg(name, default):
    return int(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else default


def outcome(db, r):
    s, o, a = r
    return ("grant" if r in db["has_access"] else "deny", int(r in db["conflict"]),
            sum(1 for t in db.get("app", ()) if (t[3], t[4], t[5]) == r),
            sum(1 for t in db.get("eff", ()) if (t[3], t[4], t[5]) == r))


root, out = sys.argv[1], sys.argv[2]
max_facts, single = arg("--max-facts", 100_000), arg("--single", 0)
os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
meta = lambda d: dict(l.strip().split("=", 1) for l in open(os.path.join(root, d, "meta.txt")) if "=" in l)
dirs = sorted((d for d in os.listdir(root) if os.path.exists(os.path.join(root, d, "program.dl"))),
              key=lambda d: int(meta(d)["facts"]))
rows = []
for d in dirs:
    m = meta(d)
    if int(m["facts"]) > max_facts:
        print(f"{d}: skipped (> --max-facts)"); continue
    text = open(os.path.join(root, d, "program.dl")).read()
    reqs = [tuple(l.split()) for l in open(os.path.join(root, d, "requests.txt")) if l.strip()]
    exp = {}
    if os.path.exists(os.path.join(root, d, "expected.txt")):
        for l in open(os.path.join(root, d, "expected.txt")):
            p = l.split()
            if len(p) >= 4:
                exp[tuple(p[:3])] = (p[3],) + tuple(int(x) for x in p[4:7])
    reqfacts = "\n".join(sorted({f"req({s}, {o})." for s, o, a in reqs}))
    t0 = time.perf_counter(); db = Program(parse(text + "\n" + reqfacts)).evaluate(); t1 = time.perf_counter()
    got = {r: outcome(db, r) for r in reqs}
    mism = sum(1 for r in reqs if r in exp and got[r][:len(exp[r])] != exp[r])
    smism = 0
    for r in reqs[:single]:
        dbs = Program(parse(text + f"\nreq({r[0]}, {r[1]}).")).evaluate()
        smism += outcome(dbs, r) != got[r]
    rows.append(dict(instance=d, engine="reference-python", levels=m["levels"], facts=m["facts"], decls=m["decls"],
                     requests=len(reqs), batch_ms=round((t1 - t0) * 1e3), grants=sum(g[0] == "grant" for g in got.values()),
                     conflicts=sum(g[1] for g in got.values()), expected_checked=len(exp), expected_mismatches=mism,
                     single_checked=min(single, len(reqs)), single_vs_batch_mismatches=smism))
    print(rows[-1], flush=True)
with open(out, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
print("wrote", out)
