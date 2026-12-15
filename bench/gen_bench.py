#!/usr/bin/env python3
"""Generate synthetic, well-formed benchmark instances for the refinement kernel (v2).

Each instance is a directory with
  program.dl    kernel (generated for the level chain) + constraint program + model
                facts + policy. It contains NO req/2 facts: the runner adds them
                (all pending requests in batch mode, one request in single mode).
  requests.txt  one request per line:  subject object action
  expected.txt  expected outcome per request, computed by the set-based reference
                semantics (scripts/oracle.py), independent of Datalog:
                  subject object action decision conflict n_app n_eff
  meta.txt      key=value description and workload statistics

Design (v2)
  * Well-formed by construction (W1-W4). Two hierarchies (subjects, objects).
    The levels above the request level form a FIXED backbone (48 nodes per side on
    the level just above the individuals, a quarter of that per level further up); only the bottom level (the individuals that
    requests are about) and the relationship facts grow with --facts. A
    declaration is anchored at a requested subject and object and scoped at an
    ancestor; the (subject level, object level) pairs are assigned round-robin. Hence the number of applicable
    declarations per request does not depend on the model size.
  * Conflicts are controlled. By default the policy is repaired until no request
    is a conflict (effects of effective declarations are flipped where a request
    has both a grant and a denial in its effective set). With --conflict-rate p,
    opposite-effect duplicates of effective declarations are added until about a
    fraction p of the requests are conflicts.
  * Constraints are request-guarded by req/2.
  * Annotations equal the derived level, so annotation_mismatch/3 is empty.

Usage
  python3 gen_bench.py --sweep --out instances
  python3 gen_bench.py --levels 4 --facts 10000 --decls 100 --out instances/one
"""
import argparse, os, random, statistics as st, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, SCRIPTS)
from oracle import Instance  # noqa: E402

ACTIONS = ["view", "add"]
CONSTRAINT_WEIGHTS = {"c_true": 4, "c_rel": 2, "c_attr": 2, "c_join": 2}
CONSTRAINTS = r"""
% Request-guarded constraint program (four constraint shapes).
satisfies(c_true, S, O) :- req(S, O).
satisfies(c_rel,  S, O) :- req(S, O), triple(S, assigned, O).
satisfies(c_attr, S, O) :- req(S, O), has_attribute(O, class, low).
satisfies(c_join, S, O) :- req(S, O), triple(S, memberOf, G), triple(O, ownedBy, G).
"""
BACKBONE_BOTTOM = 48     # nodes per side on the level just above the individuals, for every k
LEAF_FRACTION = 10       # one bottom-level individual per side per LEAF_FRACTION facts


class Up(dict):
    """Lazily computed strict ancestor sets (declared typing and specialization)."""
    def __init__(self, parents):
        super().__init__()
        self.parents = parents

    def __missing__(self, x):
        out = set()
        for p in self.parents.get(x, ()):
            out.add(p)
            out |= self[p]
        self[x] = out
        return out


def build(levels, facts, decls, requests, seed, conflict_rate):
    rng = random.Random(seed)
    k = levels
    L = [f"o{i}" for i in range(k)]
    lines = [f"characterizes({L[i]}, {L[i+1]})." for i in range(k - 1)]
    lvl, typ, gen = {}, {}, set()
    parents = {}
    by_level = {"s": [], "o": []}
    width = [max(2, BACKBONE_BOTTOM // 4 ** (k - 2 - i)) for i in range(k - 1)]   # e.g. k=4: 3, 12, 48
    backbone = 2 * (1 + sum(width))
    # ~7 facts per pair of individuals (custodian, type, membership/ownership, attribute);
    # leave room for the backbone (~3 facts per node), the policy and the assignments
    n_leaf = max(20, min(facts // LEAF_FRACTION, (facts - 3 * backbone - decls - requests) // 7))

    def add_node(x, i):
        lvl[x] = L[i]
        lines.append(f"hasCustodian({x}, {L[i]}).")

    for side in "so":
        root = f"{side}root"
        add_node(root, 0)
        prev = None
        for i in range(k):
            if i < k - 1:
                cur = [f"{side}{i}n{j}" for j in range(width[i])]
            else:
                cur = [f"{side}{i}n{j}" for j in range(n_leaf)]
            n_general = max(1, len(cur) // 10)
            for j, x in enumerate(cur):
                add_node(x, i)
                ps = []
                if prev:                                         # W2: typed one level up
                    t = rng.choice(prev)
                    typ[x] = t
                    ps.append(t)
                    lines.append(f"hasDeclaredType({x}, {t}).")
                if i == 0:                                       # W3: within-level specialization
                    gen.add((x, root)); ps.append(root)
                    lines.append(f"subTypeOf({x}, {root}).")
                elif i < k - 1 and j >= n_general and rng.random() < 0.3:
                    g = cur[rng.randrange(n_general)]
                    gen.add((x, g)); ps.append(g)
                    lines.append(f"subTypeOf({x}, {g}).")
                parents[x] = ps
            by_level[side].append(cur)
            prev = cur
    subj, obj = by_level["s"][-1], by_level["o"][-1]
    up = Up(parents)

    # requests
    reqs, seen = [], set()
    while len(reqs) < requests:
        r = (rng.choice(subj), rng.choice(obj), rng.choice(ACTIONS))
        if r not in seen:
            seen.add(r); reqs.append(r)

    # context read by the constraints
    groups = [f"g{j}" for j in range(max(2, len(subj) // 20))]
    member = {s: rng.choice(groups) for s in subj}
    owner = {o: rng.choice(groups) for o in obj}
    attr = {o: rng.choice(["low", "low", "high"]) for o in obj}
    assigned = {(s, o) for (s, o, a) in reqs if rng.random() < 0.5}
    for s in subj:
        lines.append(f"triple({s}, memberOf, {member[s]}).")
    for o in obj:
        lines.append(f"triple({o}, ownedBy, {owner[o]}).")
        lines.append(f"has_attribute({o}, class, {attr[o]}).")
    for (s, o) in sorted(assigned):
        lines.append(f"triple({s}, assigned, {o}).")

    def sat(c, s, o):
        return (c == "c_true" or (c == "c_rel" and (s, o) in assigned)
                or (c == "c_attr" and attr[o] == "low") or (c == "c_join" and member[s] == owner[o]))

    def ancestor_at(x, i):
        cands = sorted(y for y in up[x] | {x} if lvl[y] == L[i] and not y.endswith("root"))  # roots: defaults only; sorted: reproducible
        return rng.choice(cands)

    # policy: explicit deny-by-default + declarations anchored at requests
    pol = {"d_default_view": ("deny", "sroot", "oroot", "view", "c_true"),
           "d_default_add": ("deny", "sroot", "oroot", "add", "c_true")}
    cnames, cw = list(CONSTRAINT_WEIGHTS), list(CONSTRAINT_WEIGHTS.values())

    # scope levels are assigned round-robin over all (subject level, object level)
    # pairs, so every instance has the same mix of broad and narrow declarations
    pairs = [(i, j) for i in range(k) for j in range(k)]
    counter = [0]

    def draw():
        i, j = pairs[counter[0] % len(pairs)]
        counter[0] += 1
        s, o, a = rng.choice(reqs)
        S, O = ancestor_at(s, i), ancestor_at(o, j)
        return ("grant" if rng.random() < 0.6 else "deny", S, O, a, rng.choices(cnames, cw)[0])

    for n in range(max(0, decls - 2)):
        pol[f"d{n}"] = draw()

    def evaluate():
        inst = Instance(L, lvl, typ, gen, {d: v[:4] for d, v in pol.items()})
        inst._lt = up
        inst.app_sat = {(d, s, o, a) for (s, o, a) in reqs for d, v in pol.items()
                        if v[3] == a and sat(v[4], s, o)}
        out = {}
        for r in reqs:
            dec, A, W, E, _ = inst.evaluate(r)
            effs = {pol[d][0] for d in E}
            out[r] = (dec, effs == {"grant", "deny"}, A, E)
        return out

    res = evaluate()
    target = round(conflict_rate * len(reqs))
    repair_rounds = 0
    while sum(res[r][1] for r in reqs) > target:          # remove conflicts beyond the target
        repair_rounds += 1
        if repair_rounds > 1000:
            raise RuntimeError("conflict repair did not converge; try another --seed")
        conf = [r for r in reqs if res[r][1]]
        touched = set()
        for r in conf[: len(conf) - target]:
            E = sorted(d for d in res[r][3] if not d.startswith("d_default") and d not in touched)
            grants = [d for d in E if pol[d][0] == "grant"]
            denies = [d for d in E if pol[d][0] == "deny"]
            minority = grants if (len(grants) <= len(denies) and grants) or not denies else denies
            if minority:                                  # replace one declaration by a fresh draw
                d = rng.choice(minority)
                pol[d] = draw()
                touched.add(d)
        res = evaluate()
    n_extra = 0
    while sum(res[r][1] for r in reqs) < target:          # add conflicts up to the target
        cands = [r for r in reqs if not res[r][1] and any(not d.startswith("d_default") for d in res[r][3])]
        if not cands:
            break
        r = rng.choice(cands)
        d = rng.choice(sorted(x for x in res[r][3] if not x.startswith("d_default")))
        e, S, O, a, c = pol[d]
        pol[f"x{n_extra}"] = ("deny" if e == "grant" else "grant", S, O, a, "c_true")
        n_extra += 1
        res = evaluate()

    for d, (e, S, O, a, c) in pol.items():
        lines.append(f"declared_policy({d}, {max(lvl[S], lvl[O], key=L.index)}, {e}, {S}, {O}, {a}, {c}).")
    lines = list(dict.fromkeys(lines))
    deep = subj + obj
    while len(lines) < facts:                             # relationship facts up to --facts
        lines.append(f"triple({rng.choice(deep)}, r{rng.randrange(10)}, {rng.choice(deep)}).")
        if len(lines) == facts:
            lines = list(dict.fromkeys(lines))
    napp = [len(res[r][2]) for r in reqs]
    neff = [len(res[r][3]) for r in reqs]
    stats = dict(
        grants=sum(res[r][0] == "grant" for r in reqs),
        conflicts=sum(res[r][1] for r in reqs),
        mean_app=round(st.mean(napp), 2), max_app=max(napp), mean_eff=round(st.mean(neff), 2),
        only_default=sum(all(d.startswith("d_default") for d in res[r][2]) for r in reqs),
        nodes=len(lvl), backbone_nodes=len(lvl) - len(subj) - len(obj), repair_rounds=repair_rounds)
    return L, lines, reqs, res, len(pol), stats


def write(path, levels, facts, decls, requests, seed, conflict_rate=0.0):
    os.makedirs(path, exist_ok=True)
    L, lines, reqs, res, ndecl, stats = build(levels, facts, decls, requests, seed, conflict_rate)
    kernel = subprocess.run([sys.executable, os.path.join(SCRIPTS, "gen_kernel.py")] + L,
                            capture_output=True, text=True, check=True).stdout
    with open(os.path.join(path, "program.dl"), "w") as f:
        f.write(kernel + "\n" + CONSTRAINTS + "\n" + "\n".join(lines) + "\n")
    with open(os.path.join(path, "requests.txt"), "w") as f:
        f.write("".join(f"{s} {o} {a}\n" for s, o, a in reqs))
    with open(os.path.join(path, "expected.txt"), "w") as f:
        for r in reqs:
            dec, conf, A, E = res[r]
            f.write(f"{r[0]} {r[1]} {r[2]} {dec} {int(conf)} {len(A)} {len(E)}\n")
    rules = sum(1 for l in (kernel + CONSTRAINTS).splitlines() if ":-" in l and not l.lstrip().startswith("%"))
    with open(os.path.join(path, "meta.txt"), "w") as f:
        f.write(f"name={os.path.basename(path)}\nlevels={levels}\nfacts={len(lines)}\ndecls={ndecl}\n"
                f"requests={len(reqs)}\nrules={rules}\nseed={seed}\nconflict_rate_target={conflict_rate}\n"
                + "".join(f"{k}={v}\n" for k, v in stats.items()))
    return len(lines), ndecl, stats


# one factor at a time around the base point (4 levels, 1e5 facts, 100 declarations, no conflicts)
SWEEP = ([(4, f, 100, 0.0) for f in (1_000, 10_000, 100_000, 1_000_000)]
         + [(k, 100_000, 100, 0.0) for k in (2, 3, 5)]
         + [(4, 100_000, d, 0.0) for d in (10, 1_000)]
         + [(4, 100_000, 100, 0.05)])


def name_of(k, f, d, c):
    return f"L{k}_F{f}_D{d}" + (f"_C{round(100 * c)}" if c else "")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--sweep", action="store_true")
    ap.add_argument("--levels", type=int, default=4)
    ap.add_argument("--facts", type=int, default=10_000)
    ap.add_argument("--decls", type=int, default=100)
    ap.add_argument("--requests", type=int, default=200)
    ap.add_argument("--conflict-rate", type=float, default=0.0)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--max-facts", type=int, default=10 ** 9, help="skip sweep points above this size")
    a = ap.parse_args()
    points = SWEEP if a.sweep else [(a.levels, a.facts, a.decls, a.conflict_rate)]
    for (k, f, d, c) in points:
        if f > a.max_facts:
            continue
        path = os.path.join(a.out, name_of(k, f, d, c)) if a.sweep else a.out
        nf, nd, s = write(path, k, f, d, a.requests, a.seed, c)
        print(f"{os.path.basename(path)}: {nf} facts, {nd} declarations, grants {s['grants']}, "
              f"conflicts {s['conflicts']}, mean |App| {s['mean_app']}, mean |Eff| {s['mean_eff']}", flush=True)
