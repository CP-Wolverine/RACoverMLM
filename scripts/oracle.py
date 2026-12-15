"""Set-based reference semantics (independent of Datalog) + property tests.

The oracle implements the definitions of the paper's semantics section directly with Python sets.
It is used (i) as a differential oracle for the Datalog kernel and (ii) to
property-test the theorems and propositions on randomly generated well-formed instances.
"""
import itertools
import random
from dataclasses import dataclass, field


@dataclass
class Instance:
    levels: list                      # most abstract first, e.g. ["o0","o1","o2"]
    lvl: dict                         # node -> level
    typ: dict                         # node -> declared type (one level up)
    gen: set                          # within-level specialization edges (x, y): x ⊑ y
    decls: dict                       # id -> (effect, S, O, action)
    app_sat: set = field(default_factory=set)  # (decl_id, s, o, a) for which the constraint holds

    # ---- scope order --------------------------------------------
    def closure(self):
        up = {n: set() for n in self.lvl}
        for x, t in self.typ.items():
            up[x].add(t)
        for x, y in self.gen:
            up[x].add(y)
        changed = True
        while changed:
            changed = False
            for x in up:
                new = set().union(*(up[y] for y in up[x])) if up[x] else set()
                if not new <= up[x]:
                    up[x] |= new
                    changed = True
        self._lt = up
        return up

    def lt(self, x, y):
        return y in self._lt[x]

    def leq(self, x, y):
        return x == y or self.lt(x, y)

    def rank(self, L):
        return self.levels.index(L)

    # ---- derived level ------------------------------------------
    def dlevel(self, d):
        _, S, O, _ = self.decls[d]
        return max(self.lvl[S], self.lvl[O], key=self.rank)

    # ---- specificity and guard --------------------------------------------
    def spec(self, d1, d2):
        _, S1, O1, _ = self.decls[d1]
        _, S2, O2, _ = self.decls[d2]
        return self.leq(S1, S2) and self.leq(O1, O2) and (S1, O1) != (S2, O2)

    def narrower_somewhere(self, d1, d2):
        _, S1, O1, _ = self.decls[d1]
        _, S2, O2, _ = self.decls[d2]
        return self.lt(S1, S2) or self.lt(O1, O2)

    # ---- applicability -------------------------------------------
    def app(self, r):
        s, o, a = r
        out = set()
        for d, (e, S, O, act) in self.decls.items():
            if act == a and self.leq(s, S) and self.leq(o, O) and (d, s, o, a) in self.app_sat:
                out.add(d)
        return out

    # ---- winners, effective set (top-down along levels) ---------
    def evaluate(self, r, preempt="effective"):
        A = self.app(r)
        W = {d for d in A if not any(self.dlevel(d2) == self.dlevel(d) and self.spec(d2, d) for d2 in A)}
        E, removed_by = set(), {}
        for d in A - W:
            removed_by[d] = ("shadow", next(d2 for d2 in A if self.dlevel(d2) == self.dlevel(d) and self.spec(d2, d)))
        for L in reversed(self.levels):  # deepest first
            for d in sorted(x for x in W if self.dlevel(x) == L):
                pool = E if preempt == "effective" else {w for w in W if self.rank(self.dlevel(w)) > self.rank(L)}
                blockers = [w for w in pool if self.rank(self.dlevel(w)) > self.rank(L) and not self.narrower_somewhere(d, w)]
                if blockers:
                    removed_by[d] = ("preempt", sorted(blockers)[0])
                else:
                    E.add(d)
        effs = {self.decls[d][0] for d in E}
        decision = "grant" if effs == {"grant"} else "deny"
        return decision, A, W, E, removed_by

    # ---- full provenance slice (all witness pairs) -----------------
    def slice(self, r):
        dec, A, W, E, _ = self.evaluate(r)
        Sh = {(p, q) for p in A - W for q in A
              if self.dlevel(q) == self.dlevel(p) and self.spec(q, p)}
        Pre = {(p, q) for p in W - E for q in E
               if self.rank(self.dlevel(q)) > self.rank(self.dlevel(p))
               and not self.narrower_somewhere(p, q)}
        return dec, A, W, E, Sh, Pre

    # ---- v1 semantics: nearest level with a winner, levels as annotated ----
    def evaluate_levels(self, r, ann):
        A = self.app(r)
        def spec_nl(d2, d):
            return self.spec(d2, d)
        W = {d for d in A if not any(ann[d2] == ann[d] and spec_nl(d2, d) for d2 in A)}
        if not W:
            return "deny"
        Lstar = max((ann[d] for d in W), key=self.rank)
        effs = {self.decls[d][0] for d in W if ann[d] == Lstar}
        return "grant" if effs == {"grant"} else "deny"


    # ---- comparison semantics ------------------------------------------------
    def evaluate_ms(self, r, closed_world_default=()):
        """Most-specific-takes-precedence over the scope order, levels ignored.
        Denials take precedence among the most specific applicable declarations;
        no applicable declaration means denial. Declarations listed in
        closed_world_default are read as the closed-world default and ignored."""
        A = {d for d in self.app(r) if d not in closed_world_default}
        S = {p for p in A if not any(self.spec(q, p) for q in A if q != p)}
        return "grant" if {self.decls[p][0] for p in S} == {"grant"} else "deny"

    def evaluate_nl(self, r, levels=None):
        """Nearest-level precedence (Def. nearest-level): shadowing within a level,
        then only the winners at the deepest level that has a winner decide.
        levels defaults to the derived levels."""
        return self.evaluate_levels(r, levels or {d: self.dlevel(d) for d in self.decls})


def random_instance(rng, k=None, per_level=None, ndecl=None, multi_gen=True):
    k = k or rng.randint(2, 4)
    levels = [f"o{i}" for i in range(k)]
    lvl, typ, gen = {}, {}, set()
    by_level = {}
    for i, L in enumerate(levels):
        n = per_level or rng.randint(2, 4)
        by_level[L] = [f"{L}n{j}" for j in range(n)]
        for x in by_level[L]:
            lvl[x] = L
            if i > 0 and rng.random() < 0.8:
                typ[x] = rng.choice(by_level[levels[i - 1]])
        # random DAG specialization within level (j -> m only if m < j index: acyclic)
        nodes = by_level[L]
        for j, x in enumerate(nodes):
            for m in range(j):
                if rng.random() < (0.35 if multi_gen else 0.2):
                    gen.add((x, nodes[m]))
    allnodes = list(lvl)
    decls = {}
    for i in range(ndecl or rng.randint(2, 7)):
        decls[f"d{i}"] = (rng.choice(["grant", "deny"]), rng.choice(allnodes), rng.choice(allnodes), "a")
    inst = Instance(levels, lvl, typ, gen, decls)
    inst.closure()
    deep = by_level[levels[-1]]
    reqs = [(s, o, "a") for s in deep for o in deep]
    for d in decls:
        for (s, o, a) in reqs:
            if rng.random() < 0.85:
                inst.app_sat.add((d, s, o, a))
    return inst, reqs


def check_properties(trials=20000, seed=7):
    rng = random.Random(seed)
    stats = dict(instances=0, requests=0, nonempty_app=0, dom=0, anti=0, just=0, deny_safety=0,
                 cons_applicable=0, cons=0, order=0, just_winner_violations=0,
                 nl_broadening=0, nl_broadening_requests=0, multi_level_E=0, conflicts=0,
                 slice_bound=0, slice_multi_witness=0, slice_full_total=0, slice_compact_total=0,
                 scope_equiv_pairs=0, scope_equiv=0, scope_equiv_opposed_effective=0, scope_equiv_opposed_not_conflict=0,
                 inert_removals=0, inert_removal_violations=0, inert_additions=0, inert_addition_violations=0,
                 denials_added=0, denial_monotonicity_violations=0, grants_added=0, grant_added_turned_deny=0)
    first_cex = None
    srng = random.Random(seed + 1000)   # separate stream: the random instances stay the same
    for t in range(trials):
        inst, reqs = random_instance(rng)
        stats["instances"] += 1
        for r in reqs:
            stats["requests"] += 1
            dec, A, W, E, rem = inst.evaluate(r)
            if A:
                stats["nonempty_app"] += 1
            if len({inst.dlevel(d) for d in E}) > 1:
                stats["multi_level_E"] += 1
            if {inst.decls[d][0] for d in E} == {"grant", "deny"}:
                stats["conflicts"] += 1
            # P2 slice size: every removed declaration has a witness, and
            #    |A| + |A\E| <= |A| + |Sh| + |Pre| <= |A| + |A|(|A|-1)/2
            _, _, _, _, Sh, Pre = inst.slice(r)
            removed = A - E
            full, compact = len(A) + len(Sh) + len(Pre), len(A) + len(removed)
            stats["slice_full_total"] += full
            stats["slice_compact_total"] += compact
            if full > compact:
                stats["slice_multi_witness"] += 1
            if ({p for p, _ in Sh} | {p for p, _ in Pre}) != removed or ({p for p, _ in Sh} & {p for p, _ in Pre}) \
                    or not (compact <= full <= len(A) + len(A) * (len(A) - 1) // 2):
                stats["slice_bound"] += 1
            # P1 scope-equivalence invariance, and conflicts among opposed equals
            for x in A:
                for y in A:
                    if x < y and inst.decls[x][1:3] == inst.decls[y][1:3]:
                        stats["scope_equiv_pairs"] += 1
                        if (x in W) != (y in W) or (x in E) != (y in E):
                            stats["scope_equiv"] += 1
                        if inst.decls[x][0] != inst.decls[y][0] and x in E:
                            stats["scope_equiv_opposed_effective"] += 1
                            if dec != "deny" or {inst.decls[d][0] for d in E} != {"grant", "deny"}:
                                stats["scope_equiv_opposed_not_conflict"] += 1
            # Inertness: removing a non-effective declaration, or adding one that ends up
            # non-effective, leaves E(r) unchanged. Denial monotonicity: adding a denial
            # never turns deny into grant. Grants are not monotonic (counted, not a violation).
            nonE = sorted(set(inst.decls) - E)
            if nonE:
                d0 = srng.choice(nonE)
                j = Instance(inst.levels, inst.lvl, inst.typ, inst.gen,
                             {k: v for k, v in inst.decls.items() if k != d0},
                             {x for x in inst.app_sat if x[0] != d0})
                j._lt = inst._lt
                stats["inert_removals"] += 1
                stats["inert_removal_violations"] += j.evaluate(r)[3] != E
            nodes = sorted(inst.lvl)
            for eff_new in ("grant", "deny"):
                newd = "zz_added"
                decls2 = dict(inst.decls)
                decls2[newd] = (eff_new, srng.choice(nodes), srng.choice(nodes), r[2])
                sat2 = set(inst.app_sat) | ({(newd,) + tuple(r)} if srng.random() < 0.85 else set())
                j = Instance(inst.levels, inst.lvl, inst.typ, inst.gen, decls2, sat2)
                j._lt = inst._lt
                dec2, A2, W2, E2, _ = j.evaluate(r)
                if newd not in E2:
                    stats["inert_additions"] += 1
                    stats["inert_addition_violations"] += E2 != E
                if eff_new == "deny":
                    stats["denials_added"] += 1
                    stats["denial_monotonicity_violations"] += (dec == "deny" and dec2 == "grant")
                else:
                    stats["grants_added"] += 1
                    stats["grant_added_turned_deny"] += (dec == "grant" and dec2 == "deny")
            # T3 specificity dominance
            for d in A:
                if any(inst.spec(d2, d) for d2 in A) and d in E:
                    stats["dom"] += 1
            # C1 antichain
            if any(inst.spec(x, y) for x in E for y in E):
                stats["anti"] += 1
            # T4 override justification
            for d in A - E:
                if not any(inst.spec(e, d) or (inst.rank(inst.dlevel(e)) > inst.rank(inst.dlevel(d)) and not inst.narrower_somewhere(d, e)) for e in E):
                    stats["just"] += 1
            # C2 deny safety
            if dec == "grant":
                for d in A:
                    if inst.decls[d][0] == "deny" and not any(
                            inst.decls[g][0] == "grant" and (inst.spec(g, d) or (inst.rank(inst.dlevel(g)) > inst.rank(inst.dlevel(d)) and not inst.narrower_somewhere(d, g)))
                            for g in E):
                        stats["deny_safety"] += 1
            # winner-preemption ablation violates justification?
            dec_w, A_w, W_w, E_w, _ = inst.evaluate(r, preempt="winner")
            for d in A_w - E_w:
                if not any(inst.spec(e, d) or (inst.rank(inst.dlevel(e)) > inst.rank(inst.dlevel(d)) and not inst.narrower_somewhere(d, e)) for e in E_w):
                    stats["just_winner_violations"] += 1
                    if first_cex is None:
                        first_cex = (inst, r)
                    break
            # T5 conservative extension
            comparable = all(
                inst.dlevel(x) == inst.dlevel(y)
                or (inst.rank(inst.dlevel(x)) > inst.rank(inst.dlevel(y)) and inst.leq(inst.decls[x][1], inst.decls[y][1]) and inst.leq(inst.decls[x][2], inst.decls[y][2]))
                or (inst.rank(inst.dlevel(y)) > inst.rank(inst.dlevel(x)) and inst.leq(inst.decls[y][1], inst.decls[x][1]) and inst.leq(inst.decls[y][2], inst.decls[x][2]))
                for x in A for y in A)
            if comparable:
                stats["cons_applicable"] += 1
                ann = {d: inst.dlevel(d) for d in inst.decls}
                if inst.evaluate_levels(r, ann) != dec:
                    stats["cons"] += 1
            # Deny-safety (C2) under v1 semantics: authorial levels and derived levels (no guard)
            for tag, ann in (("auth", {d: rng.choice(inst.levels[inst.rank(inst.dlevel(d)):]) for d in inst.decls}),
                             ("derived", {d: inst.dlevel(d) for d in inst.decls})):
                Wv = {d for d in A if not any(ann[d2] == ann[d] and inst.spec(d2, d) for d2 in A)}
                if not Wv:
                    continue
                Ls = max((ann[d] for d in Wv), key=inst.rank)
                D = {d for d in Wv if ann[d] == Ls}
                if {inst.decls[d][0] for d in D} != {"grant"}:
                    continue
                for dd in A:
                    if inst.decls[dd][0] == "deny" and not any(
                            inst.spec(g, dd) or (inst.rank(ann[g]) > inst.rank(ann[dd]) and not inst.narrower_somewhere(dd, g))
                            for g in D):
                        stats["nl_" + tag + "_deny_safety_violations"] = stats.get("nl_" + tag + "_deny_safety_violations", 0) + 1
                        break
        # T2 order independence: permute declaration ids
        ids = list(inst.decls)
        perm = ids[:]
        rng.shuffle(perm)
        ren = dict(zip(ids, perm))
        inst2 = Instance(inst.levels, inst.lvl, inst.typ, inst.gen,
                         {ren[d]: v for d, v in inst.decls.items()},
                         {(ren[d], s, o, a) for (d, s, o, a) in inst.app_sat})
        inst2.closure()
        for r in reqs:
            if inst.evaluate(r)[0] != inst2.evaluate(r)[0]:
                stats["order"] += 1
    return stats, first_cex


if __name__ == "__main__":
    import json, sys
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    s, cex = check_properties(n)
    print(json.dumps(s, indent=1))
    if cex:
        inst, r = cex
        print("winner-preemption counterexample request", r)
        print(" levels", inst.levels)
        print(" decls", inst.decls)
        print(" typ", inst.typ, " gen", inst.gen)
