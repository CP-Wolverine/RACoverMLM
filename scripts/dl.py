"""Minimal stratified Datalog evaluator for the refinable-access-control artifact.

Supports: facts, rules, negation-as-failure (`not p(..)`) under stratification,
builtins `X != Y` and `X = Y`, `%` line comments, anonymous `_` variables.
Variables start with an uppercase letter or `_`. Everything else is a constant.
Used as an engine-independent re-execution of the AbcDatalog program.
"""
import re
import sys
from collections import defaultdict

TOKEN = re.compile(r"\s*(?:(:-)|(!=)|(not)\b|([A-Za-z_][A-Za-z0-9_]*)|(-?\d+)|([(),.=]))")


def strip_comments(text):
    out = []
    for line in text.splitlines():
        i = line.find('%')
        out.append(line if i < 0 else line[:i])
    return "\n".join(out)


class Lit:
    __slots__ = ("kind", "pred", "args", "neg")

    def __init__(self, kind, pred=None, args=(), neg=False):
        self.kind, self.pred, self.args, self.neg = kind, pred, tuple(args), neg

    def __repr__(self):
        if self.kind == 'atom':
            return ("not " if self.neg else "") + f"{self.pred}({', '.join(self.args)})"
        return f"{self.args[0]} {self.pred} {self.args[1]}"


def is_var(t):
    return t[0].isupper() or t[0] == '_'


def tokenize(s):
    pos, toks = 0, []
    s = s.rstrip()
    while pos < len(s):
        m = TOKEN.match(s, pos)
        if not m or m.end() == pos:
            if s[pos:].strip() == '':
                break
            raise SyntaxError(f"bad token near: {s[pos:pos+40]!r}")
        pos = m.end()
        toks.append(next(g for g in m.groups() if g is not None))
    return toks


def parse(text):
    text = strip_comments(text).replace('*/', ' ')
    toks = tokenize(text)
    i = 0
    clauses = []
    anon = [0]

    def term():
        nonlocal i
        t = toks[i]; i += 1
        if t == '_':
            anon[0] += 1
            return f"_G{anon[0]}"
        return t

    def atom():
        nonlocal i
        name = toks[i]; i += 1
        args = []
        if i < len(toks) and toks[i] == '(':
            i += 1
            while True:
                args.append(term())
                if toks[i] == ',':
                    i += 1; continue
                if toks[i] == ')':
                    i += 1; break
                raise SyntaxError(f"expected , or ) got {toks[i]}")
        return name, args

    def literal():
        nonlocal i
        if toks[i] == 'not':
            i += 1
            p, a = atom()
            return Lit('atom', p, a, True)
        # builtin?  X != Y / X = Y
        if i + 1 < len(toks) and toks[i + 1] in ('!=', '='):
            l = term(); op = toks[i]; i += 1; r = term()
            return Lit('cmp', op, (l, r))
        p, a = atom()
        return Lit('atom', p, a)

    while i < len(toks):
        hp, ha = atom()
        head = Lit('atom', hp, ha)
        body = []
        if toks[i] == ':-':
            i += 1
            while True:
                body.append(literal())
                if toks[i] == ',':
                    i += 1; continue
                break
        if toks[i] != '.':
            raise SyntaxError(f"expected . after clause {head}, got {toks[i]}")
        i += 1
        clauses.append((head, body))
    return clauses


def order_body(body):
    """Positive atoms first (in order), then builtins/negations once bound."""
    pos = [l for l in body if l.kind == 'atom' and not l.neg]
    rest = [l for l in body if not (l.kind == 'atom' and not l.neg)]
    ordered, bound = [], set()
    pending = list(rest)
    for l in pos:
        ordered.append(l)
        bound |= {a for a in l.args if is_var(a)}
        still = []
        for r in pending:
            if all((not is_var(a)) or a in bound for a in r.args):
                ordered.append(r)
            else:
                still.append(r)
        pending = still
    ordered.extend(pending)
    return ordered


class IDB(dict):
    """predicate -> set of tuples, with per-position hash indexes."""
    def __init__(self):
        super().__init__()
        self.idx = defaultdict(lambda: defaultdict(set))
    def __missing__(self, k):
        s = set(); self[k] = s; return s
    def add(self, p, t):
        self[p].add(t)
        for i, v in enumerate(t):
            self.idx[(p, i)][v].add(t)
    def lookup(self, p, i, v):
        return self.idx[(p, i)].get(v, ())


class Program:
    def __init__(self, clauses):
        self.facts = defaultdict(set)
        self.rules = defaultdict(list)
        for h, b in clauses:
            if not b:
                if any(is_var(a) for a in h.args):
                    raise ValueError(f"non-ground fact {h}")
                self.facts[h.pred].add(h.args)
            else:
                self.rules[h.pred].append((h, order_body(b)))
        self.preds = set(self.facts) | set(self.rules)
        for rs in self.rules.values():
            for _, b in rs:
                for l in b:
                    if l.kind == 'atom':
                        self.preds.add(l.pred)

    def strata(self):
        # stratum numbers via iterative relaxation
        s = {p: 0 for p in self.preds}
        n = len(self.preds)
        changed = True
        it = 0
        while changed:
            changed = False
            it += 1
            if it > n + 2:
                raise ValueError("program is not stratifiable")
            for p, rs in self.rules.items():
                for _, b in rs:
                    for l in b:
                        if l.kind != 'atom':
                            continue
                        need = s[l.pred] + (1 if l.neg else 0)
                        if s[p] < need:
                            s[p] = need; changed = True
        return s

    def evaluate(self):
        db = IDB()
        for p, fs in self.facts.items():
            for t in fs:
                db.add(p, t)
        st = self.strata()
        for level in range(max(st.values()) + 1):
            preds = [p for p in self.rules if st[p] == level]
            # semi-naive per stratum
            delta = {p: set(db[p]) for p in self.preds}
            first = True
            while True:
                new = defaultdict(set)
                for p in preds:
                    for head, body in self.rules[p]:
                        for t in self._fire(head, body, db, delta if not first else None, st, level):
                            if t not in db[p]:
                                new[p].add(t)
                if not any(new.values()):
                    break
                delta = defaultdict(set)
                for p, ts in new.items():
                    for t in ts:
                        db.add(p, t)
                    delta[p] = ts
                first = False
        return db

    def _fire(self, head, body, db, delta, st, level):
        # semi-naive: at least one same-stratum positive atom from delta
        same = [i for i, l in enumerate(body) if l.kind == 'atom' and not l.neg and st.get(l.pred) == level and l.pred in self.rules]
        if delta is None or not same:
            if delta is not None and not same:
                return  # nothing new can be produced
            yield from self._join(head, body, db, None, 0, {})
            return
        for d in same:
            yield from self._join(head, body, db, (d, delta), 0, {})

    def _join(self, head, body, db, dsel, k, env):
        if k == len(body):
            yield tuple(env.get(a, a) if is_var(a) else a for a in head.args)
            return
        l = body[k]
        if l.kind == 'cmp':
            a, b = (env.get(x, x) if is_var(x) else x for x in l.args)
            if l.pred == '=' and (is_var(a) != is_var(b)):
                e2 = dict(env)
                if is_var(a):
                    e2[a] = b
                else:
                    e2[b] = a
                yield from self._join(head, body, db, dsel, k + 1, e2)
                return
            if is_var(a) or is_var(b):
                raise ValueError(f"unbound builtin {l}")
            ok = (a != b) if l.pred == '!=' else (a == b)
            if ok:
                yield from self._join(head, body, db, dsel, k + 1, env)
            return
        if l.neg:
            t = tuple(env.get(a, a) if is_var(a) else a for a in l.args)
            if any(is_var(x) for x in t):
                # negated literal with unbound vars: treat as existential check
                if not any(self._match(l.args, row, env) is not None for row in db[l.pred]):
                    yield from self._join(head, body, db, dsel, k + 1, env)
                return
            if t not in db[l.pred]:
                yield from self._join(head, body, db, dsel, k + 1, env)
            return
        if dsel and dsel[0] == k:
            rel = dsel[1].get(l.pred, set())
        else:
            rel = db[l.pred]
            for pos, a in enumerate(l.args):
                v = env.get(a) if is_var(a) else a
                if v is not None:
                    rel = db.lookup(l.pred, pos, v)
                    break
        for row in rel:
            e2 = self._match(l.args, row, env)
            if e2 is not None:
                yield from self._join(head, body, db, dsel, k + 1, e2)

    @staticmethod
    def _match(args, row, env):
        if len(args) != len(row):
            return None
        e = dict(env)
        for a, v in zip(args, row):
            if is_var(a):
                if a in e:
                    if e[a] != v:
                        return None
                else:
                    e[a] = v
            elif a != v:
                return None
        return e


def load(*paths):
    text = "\n".join(open(p).read() for p in paths)
    return Program(parse(text))


if __name__ == '__main__':
    db = load(*sys.argv[1:]).evaluate()
    for p in sorted(db):
        print(p, len(db[p]))
