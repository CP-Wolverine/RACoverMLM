import random, sys; import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from oracle import random_instance
rng=random.Random(5); best=None; cnt=0
for t in range(400000):
    inst,reqs=random_instance(rng,k=rng.choice([3,4]),per_level=rng.choice([2,3]),ndecl=rng.randint(3,5))
    for r in reqs:
        dw=inst.evaluate(r,'winner')[0]; de=inst.evaluate(r)[0]
        if dw=='grant' and de=='deny':
            cnt+=1
            A=inst.app(r)
            if best is None or len(A)<best[0]: best=(len(A),inst,r)
    if best and best[0]<=3: break
print("found",cnt)
n,inst,r=best; A=inst.app(r)
print("app",n,"req",r)
for d in sorted(A):
    print(d,inst.decls[d],"lvl",inst.dlevel(d))
dec,A_,W,E,rem=inst.evaluate(r); print("effective-mode E",E,rem)
dec,A_,W,E,rem=inst.evaluate(r,'winner'); print("winner-mode E",E,rem)
print("typ",inst.typ,"gen",inst.gen)
print("lt of request:",{x:sorted(inst._lt[x]) for x in r[:2]})
