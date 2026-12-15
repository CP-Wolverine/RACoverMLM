"""Comparison semantics and discriminating scenarios on the EMR model.

1. The level-free rule (most-specific-takes-precedence, denials take precedence,
   the deny-by-default baseline 10 read as the closed-world default) against this
   semantics, on the 56 requests, with and without the evolution declaration 16.
2. Nearest-level precedence with annotated and with derived levels after adding 16.
3. Three scenarios that make derived levels (a), the guard (b), and effective-only
   preemption (c) decisive. This semantics is computed by the Datalog kernel and
   cross-checked with the oracle; the comparison semantics come from the oracle.
4. Per-level counts and provenance with and without the baseline 10.
5. Cross-level overrides that do not involve the baseline, by effect.
6. The trust-assumption examples of the metatheory section: a deeper role type that is
   not narrower in extension (Staff), an instance grant over denial 16, and the emergency
   grant 14 against the trainee denial 1.
"""
import os, sys, json
from collections import Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run import run, REQS
from oracle import Instance

HERE = os.path.dirname(os.path.abspath(__file__))
ART = os.path.join(HERE, "..")
LEVELS = ["o0", "o1", "o2", "o3"]
BASE = ("deny_10_view", "deny_10_add")
D16 = "declared_policy(deny_16, o1, deny, physician, orthopedicRecord, view, always_true).\n"


def load(extra="", drop=()):
    dom = open(os.path.join(ART, "domain_emr.dl")).read()
    if drop:
        dom = "\n".join(l for l in dom.splitlines() if not any(f"declared_policy({d}," in l for d in drop))
    db = run([os.path.join(ART, "kernel.dl"), os.path.join(ART, "export.dl")], dom + "\n" + extra)
    lvl = {x: L for (x, L) in db["lvl"]}
    typ = {x: t for (x, t) in db["hasDeclaredType"] if x in lvl and t in lvl}
    gen = {(x, y) for (x, y) in db["subTypeOf"] if x in lvl and y in lvl}
    decls = {r: (e, s, o, a) for (r, an, e, s, o, a, c) in db["declared_policy"]}
    ann = {r: an for (r, an, e, s, o, a, c) in db["declared_policy"]}
    cons = {r: c for (r, an, e, s, o, a, c) in db["declared_policy"]}
    sat = {(r, s, o, decls[r][3]) for (c, s, o) in db["satisfies"] for r, cc in cons.items() if cc == c}
    inst = Instance(LEVELS, lvl, typ, gen, decls, sat)
    inst.closure()
    return inst, ann, db


def kernel_outcome(db, r):
    dec = "grant" if r in db["has_access"] else "deny"
    return dec + (" (conflict)" if r in db["conflict"] else "")


def oracle_outcome(inst, r, mode="effective"):
    dec, A, W, E, _ = inst.evaluate(r, preempt=mode)
    return dec + (" (conflict)" if {inst.decls[d][0] for d in E} == {"grant", "deny"} else "")


out = {}
inst, ann, db = load()
inst16, ann16, db16 = load(D16)

# 1. level-free rule
out["levelfree_disagreements"] = len([r for r in REQS if inst.evaluate_ms(r, BASE) != inst.evaluate(r)[0]])
out["levelfree_disagreements_with_16"] = len([r for r in REQS if inst16.evaluate_ms(r, BASE) != inst16.evaluate(r)[0]])
out["levelfree_with_baseline_as_declaration_disagreements"] = len(
    [r for r in REQS if inst.evaluate_ms(r) != inst.evaluate(r)[0]])

# 2. nearest level after adding 16
out["nl_annotated_vs_this_with_16"] = [(" ".join(r), inst16.evaluate_nl(r, ann16), inst16.evaluate(r)[0])
                                       for r in REQS if inst16.evaluate_nl(r, ann16) != inst16.evaluate(r)[0]]
out["nl_derived_vs_this_with_16"] = len([r for r in REQS if inst16.evaluate_nl(r) != inst16.evaluate(r)[0]])

# 3. scenarios
SCEN = {
    "a": (D16 + "declared_policy(grant_a, o2, grant, senior, orthopedicRecord, view, always_true).\n",
          [("charlieRhodes", "orthoRecJ", "view"), ("jamesMoreau", "orthoRecJ", "view")]),
    "b": (D16 + "declared_policy(grant_b, o2, grant, senior, medicalRecord, view, always_true).\n",
          [("charlieRhodes", "orthoRecJ", "view"), ("jamesMoreau", "orthoRecJ", "view")]),
    "c": ("declared_policy(deny_c, o1, deny, orthopedic, medicalRecord, view, always_true).\n"
          "declared_policy(grant_c1, o2, grant, senior, orthopedicRec, view, always_true).\n"
          "declared_policy(grant_c2, o3, grant, physician, orthoRecJ, view, always_true).\n",
          [("charlieRhodes", "orthoRecJ", "view")]),
}
out["scenarios"] = {}
for k, (extra, reqs) in SCEN.items():
    i, a, d = load(extra)
    res = {}
    for r in reqs:
        this = kernel_outcome(d, r)
        assert this == oracle_outcome(i, r), (k, r, this, oracle_outcome(i, r))
        res[" ".join(r)] = {"this": this, "level-free": i.evaluate_ms(r, BASE),
                            "nearest-level (derived)": i.evaluate_nl(r), "winner-based": oracle_outcome(i, r, "winner")}
    # how many of the 56 base requests change under this semantics when the scenario is added
    out["scenarios"][k] = {"results": res,
                           "changed_base_requests": len([r for r in REQS if (r in d["has_access"]) != (r in db["has_access"])])}


# scenario (c) without its O3 grant: adding that grant turns a grant into a denial
i_c0, _, d_c0 = load("declared_policy(deny_c, o1, deny, orthopedic, medicalRecord, view, always_true).\n"
                     "declared_policy(grant_c1, o2, grant, senior, orthopedicRec, view, always_true).\n")
out["scenario_c_without_o3_grant"] = kernel_outcome(d_c0, ("charlieRhodes", "orthoRecJ", "view"))


# 4. with and without the baseline
def per_level_and_slices(i):
    per = {L: dict(app=0, shad=0, pre=0, eff=0) for L in LEVELS}
    full = compact = 0
    for r in REQS:
        dec, A, W, E, Sh, Pre = i.slice(r)
        for x in A:
            L = i.dlevel(x)
            per[L]["app"] += 1
            per[L]["shad"] += x not in W
            per[L]["pre"] += x in W and x not in E
            per[L]["eff"] += x in E
        full += len(A) + len(Sh) + len(Pre)
        compact += len(A) + len(A - E)
    return per, full, compact


i_nb, _, db_nb = load(drop=BASE)
out["without_baseline_decision_changes"] = len([r for r in REQS if (r in db_nb["has_access"]) != (r in db["has_access"])])
for tag, i in (("with_baseline", inst), ("without_baseline", i_nb)):
    per, full, compact = per_level_and_slices(i)
    out[tag] = {"per_level": per, "slice_full_total": full, "slice_compact_total": compact,
                "slice_full_mean": round(full / len(REQS), 2), "slice_compact_mean": round(compact / len(REQS), 2)}

# 5. cross-level overrides not involving the baseline
kinds = Counter()
for r in REQS:
    dec, A, W, E, Sh, Pre = inst.slice(r)
    for p in sorted({p for (p, q) in Pre if p not in BASE}):
        ws = sorted({inst.decls[q][0] for (pp, q) in Pre if pp == p})
        kinds[f"{'+'.join(ws)} over {inst.decls[p][0]}"] += 1
out["nonbaseline_overrides"] = dict(kinds)

# 6. trust assumptions
staff = ("hasCustodian(staff, o2).\n" + "".join(f"subTypeOf({x}, staff).\n" for x in
         ["generalResident", "generalTrainee", "orthopedicResident", "orthopedicSenior", "orthopedicTrainee"]) +
         "declared_policy(deny_hiv, o1, deny, physician, hIVRecord, view, always_true).\n"
         "declared_policy(grant_staff, o2, grant, staff, hIVRecord, view, always_true).\n")
i_s, _, d_s = load(staff)
i_h, _, d_h = load("declared_policy(deny_hiv, o1, deny, physician, hIVRecord, view, always_true).\n")
hiv = [r for r in REQS if r[1] == "hivRecL" and r[2] == "view"]
out["trust_staff"] = {"granted_with_staff": sorted(r[0] for r in hiv if r in d_s["has_access"]),
                      "granted_without_staff": sorted(r[0] for r in hiv if r in d_h["has_access"]),
                      "staff_vs_physician_comparable": i_s.leq("staff", "physician") or i_s.leq("physician", "staff")}
i_b, _, d_b = load(D16 + "declared_policy(grant_bob, o3, grant, bobSmith, orthoRecJ, view, always_true).\n")
out["trust_instance_grant_over_16"] = {"with": kernel_outcome(d_b, ("bobSmith", "orthoRecJ", "view")),
                                       "without": kernel_outcome(db16, ("bobSmith", "orthoRecJ", "view"))}
out["trust_emergency"] = {"14_applies_to": [" ".join(r) for r in REQS if "grant_14" in inst.app(r)],
                          "14_vs_1_comparable": inst.spec("grant_14", "deny_1") or inst.spec("deny_1", "grant_14"),
                          "14_narrower_somewhere_than_1": inst.narrower_somewhere("grant_14", "deny_1"),
                          "1_deeper_than_14": inst.rank(inst.dlevel("deny_1")) > inst.rank(inst.dlevel("grant_14"))}

print(json.dumps(out, indent=1))
