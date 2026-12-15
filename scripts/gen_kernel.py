"""Generate the v2 refinement kernel (stratified Datalog) for a given level chain.

Semantics (paper, Section "Refinement Semantics"):
  * scope order  x <= t  : reflexive-transitive closure of declared typing and
                           within-level specialization;
  * derived level        : lambda(p) = the more concrete of lvl(scopeS), lvl(scopeO);
  * applicability        : scopes match, action matches, constraint satisfied;
  * intra-level shadowing: a strictly more specific applicable declaration at the
                           same level removes the broader one;
  * guarded preemption   : an *effective* declaration at a more concrete level
                           removes a winner at a more abstract level unless the
                           abstract winner is strictly narrower on some axis;
  * decision             : grant iff some effective grant and no effective deny.

Effective-only preemption recurses through negation across levels. The
recursion is well-founded along the finite level chain (local stratification),
so the generator unrolls it into one stratum per level, deepest first. The
result is an ordinary stratified program usable in any Datalog engine.
"""
import sys

LEVELS = sys.argv[1:] or ["o0", "o1", "o2", "o3"]  # most abstract first

common = r"""
% K1  Scope order (deep classification). WF: acyclic, so up/2 is a strict order.
level(L) :- characterizes(L, M).
level(M) :- characterizes(L, M).
above(LA, LC) :- characterizes(LA, LC).
above(LA, LC) :- characterizes(LA, LM), above(LM, LC).
lvl(X, L) :- hasCustodian(X, L), level(L).

%     The kernel consults the order only from a request endpoint or from a
%     declaration scope, so it computes the strict order up/2 for those nodes
%     ("needed") only. Pending requests are given as req(S, O); without any req
%     fact every node is needed. Decisions are the same in both modes.
%     The full classification isa/2, which constraint programs may use, is part
%     of the export layer (export.dl), not of the kernel.
edge(X, Y) :- hasDeclaredType(X, Y).
edge(X, Y) :- subTypeOf(X, Y).
has_req(yes) :- req(X, Y).
needed(X) :- req(X, Y).
needed(Y) :- req(X, Y).
needed(S) :- declared_policy(R, Ann, E, S, O, A, C).
needed(O) :- declared_policy(R, Ann, E, S, O, A, C).
needed(X) :- lvl(X, L), not has_req(yes).
needed(X) :- edge(X, Y), not has_req(yes).
up(X, Y) :- needed(X), edge(X, Y).
up(X, Z) :- up(X, Y), edge(Y, Z).

leq(X, X) :- needed(X), lvl(X, L).
leq(X, Y) :- up(X, Y).
lt(X, Y)  :- up(X, Y).

% K2  Derived declaration level and well-formedness of the annotation.
dlevel(R, LS) :- declared_policy(R, Ann, E, S, O, A, C), lvl(S, LS), lvl(O, LS).
dlevel(R, LS) :- declared_policy(R, Ann, E, S, O, A, C), lvl(S, LS), lvl(O, LO), above(LO, LS).
dlevel(R, LO) :- declared_policy(R, Ann, E, S, O, A, C), lvl(S, LS), lvl(O, LO), above(LS, LO).
annotation_mismatch(R, Ann, L) :- declared_policy(R, Ann, E, S, O, A, C), dlevel(R, L), Ann != L.
% Authoring diagnostic: a grant and a denial with identical scopes and action.
% They are scope-equivalent, so neither can remove the other (Prop. "Scope-equivalent declarations"); whenever
% both apply to a request and survive, the request is a reported conflict.
opposed(G, D) :- declared_policy(G, AnnG, grant, S, O, A, CG), declared_policy(D, AnnD, deny, S, O, A, CD).

% K3  Applicability (request-local).
%     satisfies/3 comes first: with a request-guarded constraint program it binds
%     (Sq, Oq) to the pending requests, so engines that join left to right never
%     enumerate all pairs below a broad scope.
app(R, L, E, Sq, Oq, A) :-
    satisfies(C, Sq, Oq), declared_policy(R, Ann, E, S, O, A, C), dlevel(R, L),
    leq(Sq, S), leq(Oq, O).

% K4  Specificity between declarations (scope-wise).
dscope(R, S, O) :- declared_policy(R, Ann, E, S, O, A, C).
spec(R1, R2) :- dscope(R1, S1, O1), dscope(R2, S2, O2), leq(S1, S2), lt(O1, O2).
spec(R1, R2) :- dscope(R1, S1, O1), dscope(R2, S2, O2), lt(S1, S2), leq(O1, O2).
% R1 is strictly narrower than R2 on at least one axis (guard violation if R1 is abstract).
narrower_somewhere(R1, R2) :- dscope(R1, S1, O1), dscope(R2, S2, O2), lt(S1, S2).
narrower_somewhere(R1, R2) :- dscope(R1, S1, O1), dscope(R2, S2, O2), lt(O1, O2).

% K5  Intra-level shadowing and level winners.
% shadowed_by keeps every shadowing witness R2 (the Sh component of the slice).
shadowed_by(R, R2, Sq, Oq, A) :- app(R, L, E, Sq, Oq, A), app(R2, L, E2, Sq, Oq, A), spec(R2, R).
shadowed(R, Sq, Oq, A) :- shadowed_by(R, R2, Sq, Oq, A).
winner(R, L, E, Sq, Oq, A) :- app(R, L, E, Sq, Oq, A), not shadowed(R, Sq, Oq, A).
"""

lines = [common,
         "% K6  Guarded, effective-only preemption (unrolled along the level chain)."]
deep_first = list(reversed(LEVELS))
for i, L in enumerate(deep_first):
    deeper = deep_first[:i]
    if not deeper:
        lines.append(f"eff_{L}(R, E, Sq, Oq, A) :- winner(R, {L}, E, Sq, Oq, A).")
    else:
        for D in deeper:
            lines.append(
                f"preempted_{L}(R, Sq, Oq, A, W) :- winner(R, {L}, E, Sq, Oq, A), "
                f"eff_{D}(W, EW, Sq, Oq, A), not narrower_somewhere(R, W).")
        lines.append(f"blocked_{L}(R, Sq, Oq, A) :- preempted_{L}(R, Sq, Oq, A, W).")
        lines.append(
            f"eff_{L}(R, E, Sq, Oq, A) :- winner(R, {L}, E, Sq, Oq, A), not blocked_{L}(R, Sq, Oq, A).")
    lines.append(f"eff(R, {L}, E, Sq, Oq, A) :- eff_{L}(R, E, Sq, Oq, A).")
    if deeper:
        lines.append(f"preempted(R, {L}, Sq, Oq, A, W) :- preempted_{L}(R, Sq, Oq, A, W).")

lines.append(r"""
% K7  Decision (closed world) and provenance views.
eff_grant(Sq, Oq, A) :- eff(R, L, grant, Sq, Oq, A).
eff_deny(Sq, Oq, A)  :- eff(R, L, deny, Sq, Oq, A).
has_access(Sq, Oq, A) :- eff_grant(Sq, Oq, A), not eff_deny(Sq, Oq, A).
conflict(Sq, Oq, A)   :- eff_grant(Sq, Oq, A), eff_deny(Sq, Oq, A).
""")
print("\n".join(lines))
