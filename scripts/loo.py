import sys, json, re; import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dl import Program, parse
from run import REQS
base_text="\n".join(open(f).read() for f in ['kernel.dl','export.dl','domain_emr.dl'])
full=Program(parse(base_text)).evaluate()
dec={r:(r in full['has_access']) for r in REQS}
ids=sorted({t[0] for t in full['declared_policy']})
rows=[]
for pid in ids:
    txt=re.sub(r'^declared_policy\('+pid+r',.*$','',base_text,flags=re.M)
    db=Program(parse(txt)).evaluate()
    d2={r:(r in db['has_access']) for r in REQS}
    changed=[r for r in REQS if dec[r]!=d2[r]]
    appl=[r for r in REQS if any(t[0]==pid and (t[3],t[4],t[5])==r for t in full['app'])]
    rows.append(dict(id=pid, applicable=len(appl), changed=len(changed), within_bound=set(changed)<=set(appl)))
    print(rows[-1], flush=True)
json.dump(rows,open('results/loo.json','w'),indent=1)
r=('jordanDoletta','generalRecK','view')
print("TRACE",r)
for k in ['app','shadowed','winner','preempted','eff']:
    print(k,sorted(t for t in full[k] if r in [tuple(t[i:i+3]) for i in range(len(t)-2)]))
print('access', r in full['has_access'])
