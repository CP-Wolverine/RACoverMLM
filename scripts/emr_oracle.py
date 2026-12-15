import sys, json; import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run import run, REQS
from oracle import Instance
db=run(['kernel.dl','export.dl','domain_emr.dl'])
levels=['o0','o1','o2','o3']
lvl={x:L for (x,L) in db['lvl']}
typ={x:t for (x,t) in db['hasDeclaredType'] if x in lvl and t in lvl}
gen={(x,y) for (x,y) in db['subTypeOf'] if x in lvl and y in lvl}
decls={r:(e,s,o,a) for (r,ann,e,s,o,a,c) in db['declared_policy']}
cons={r:c for (r,ann,e,s,o,a,c) in db['declared_policy']}
sat=set()
for (c,s,o) in db['satisfies']:
    for r,cc in cons.items():
        if cc==c:
            for a in ['view','add']: sat.add((r,s,o,a))
inst=Instance(levels,lvl,typ,gen,decls,sat); inst.closure()
mism=[r for r in REQS if inst.evaluate(r)[0]!=('grant' if r in db['has_access'] else 'deny')]
effm=[r for r in REQS if inst.evaluate(r)[3]!={t[0] for t in db['eff'] if (t[3],t[4],t[5])==r}]
print(json.dumps({"emr_requests":len(REQS),"decision_mismatches":len(mism),"effective_set_mismatches":len(effm)}))
