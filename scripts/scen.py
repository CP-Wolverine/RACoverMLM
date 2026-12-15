import sys; import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run import run, decisions, REQS, summary
ext="declared_policy(deny_16, o1, deny, physician, orthopedicRecord, view, always_true).\n"
base1=run(['kernel_nearest_level.dl','nearest_level_classification.dl','domain_emr.dl'],'isa(S, T) :- isa(S, X), isa(X, T).')
ev1=run(['kernel_nearest_level.dl','nearest_level_classification.dl','domain_emr.dl'],'isa(S, T) :- isa(S, X), isa(X, T).\n'+ext)
base2=run(['kernel.dl','export.dl','domain_emr.dl'])
ev2=run(['kernel.dl','export.dl','domain_emr.dl'],ext)
b1,e1,b2,e2=map(decisions,[base1,ev1,base2,ev2])
print("v1 changes:",[(r,b1[r],e1[r]) for r in REQS if b1[r]!=e1[r]])
print("v2 changes:",[(r,b2[r],e2[r]) for r in REQS if b2[r]!=e2[r]])
print("v1 vs v2 after evolution:",[(r,e1[r],e2[r]) for r in REQS if e1[r]!=e2[r]])
for r in REQS:
    if r[1]=='orthoRecJ' and r[2]=='view':
        a1=sorted((t[0],t[1]) for t in ev1['applicable_policy'] if (t[3],t[4],t[5])==r)
        print(r, 'v1 allow' if e1[r] else 'v1 deny', a1)
        print('   v2 eff', sorted((t[0],t[1],t[2]) for t in ev2['eff'] if (t[3],t[4],t[5])==r), 'pre', sorted((t[0],t[1],t[5]) for t in ev2['preempted'] if (t[2],t[3],t[4])==r))
