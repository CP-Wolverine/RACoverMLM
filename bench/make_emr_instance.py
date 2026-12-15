#!/usr/bin/env python3
"""Package the EMR domain as a benchmark instance.

Writes program.dl (kernel + export layer + EMR snapshot and policy, no req/2
facts), requests.txt (the 56 requests), expected.txt (decision, conflict,
|App|, |Eff| per request: the paper's reference results, computed with the
artifact's evaluator) and meta.txt.
"""
import os, statistics as st, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ART = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ART, "scripts"))
from run import REQS
from dl import Program, parse
out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "instances", "EMR")
os.makedirs(out, exist_ok=True)
program = "\n".join(open(os.path.join(ART, f)).read() for f in ("kernel.dl", "export.dl", "domain_emr.dl")) + "\n"
open(os.path.join(out, "program.dl"), "w").write(program)
open(os.path.join(out, "requests.txt"), "w").write("".join(f"{s} {o} {a}\n" for s, o, a in REQS))
db = Program(parse(program)).evaluate()
res = {}
for r in REQS:
    res[r] = ("grant" if r in db["has_access"] else "deny", int(r in db["conflict"]),
              sum(1 for t in db["app"] if (t[3], t[4], t[5]) == r),
              sum(1 for t in db["eff"] if (t[3], t[4], t[5]) == r))
with open(os.path.join(out, "expected.txt"), "w") as f:
    for r in REQS:
        f.write(" ".join(r) + " " + " ".join(str(x) for x in res[r]) + "\n")
napp = [v[2] for v in res.values()]; neff = [v[3] for v in res.values()]
open(os.path.join(out, "meta.txt"), "w").write(
    f"name=EMR\nlevels=4\nfacts=459\ndecls={len(db['declared_policy'])}\nrequests={len(REQS)}\nrules=0\nseed=0\n"
    f"conflict_rate_target=0\ngrants={sum(v[0] == 'grant' for v in res.values())}\nconflicts={sum(v[1] for v in res.values())}\n"
    f"mean_app={round(st.mean(napp), 2)}\nmax_app={max(napp)}\nmean_eff={round(st.mean(neff), 2)}\n"
    f"only_default={sum(1 for v in res.values() if v[2] <= 1)}\n")
print(out, "written;", sum(v[0] == "grant" for v in res.values()), "of", len(REQS), "granted")
