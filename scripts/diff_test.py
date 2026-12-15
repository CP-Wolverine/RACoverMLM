import random, subprocess, sys, json
import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from oracle import random_instance, Instance
from dl import Program, parse
kernels={}
def kernel(k):
    if k not in kernels:
        kernels[k]=subprocess.run([sys.executable,__import__('os').path.join(__import__('os').path.dirname(__file__),'gen_kernel.py')]+[f"o{i}" for i in range(k)],capture_output=True,text=True).stdout
    return kernels[k]
def to_facts(inst, reqs):
    f=[]
    for i in range(len(inst.levels)-1): f.append(f"characterizes({inst.levels[i]}, {inst.levels[i+1]}).")
    for x,L in inst.lvl.items(): f.append(f"hasCustodian({x}, {L}).")
    for x,t in inst.typ.items(): f.append(f"hasDeclaredType({x}, {t}).")
    for x,y in inst.gen: f.append(f"subTypeOf({x}, {y}).")
    for d,(e,S,O,a) in inst.decls.items():
        f.append(f"declared_policy({d}, {inst.dlevel(d)}, {e}, {S}, {O}, {a}, c_{d}).")
    for (d,s,o,a) in inst.app_sat: f.append(f"satisfies(c_{d}, {s}, {o}).")
    return "\n".join(f)
rng=random.Random(11); srng=random.Random(12); N=int(sys.argv[1]) if len(sys.argv)>1 else 300
mism=0; reqn=0; effmism=0; shmism=0; premism=0; gmism=0; smism=0; sreq=0
for t in range(N):
    inst,reqs=random_instance(rng)
    db=Program(parse(kernel(len(inst.levels))+"\n"+to_facts(inst,reqs))).evaluate()
    for r in reqs:
        reqn+=1
        dec,A,W,E,_=inst.evaluate(r)
        ddec='grant' if r in db['has_access'] else 'deny'
        dE={t[0] for t in db['eff'] if (t[3],t[4],t[5])==r}
        if dec!=ddec: mism+=1
        if dE!=E: effmism+=1
        _,_,_,_,Sh,Pre=inst.slice(r)
        if {(t[0],t[1]) for t in db['shadowed_by'] if (t[2],t[3],t[4])==r}!=Sh: shmism+=1
        if {(t[0],t[5]) for t in db['preempted'] if (t[2],t[3],t[4])==r}!=Pre: premism+=1
    # request-restricted mode: the same requests as req/2 facts (batch), and one request alone
    reqfacts="\n".join(sorted({f"req({s}, {o})." for s,o,a in reqs}))
    dbg=Program(parse(kernel(len(inst.levels))+"\n"+to_facts(inst,reqs)+"\n"+reqfacts)).evaluate()
    for r in reqs:
        dec,A,W,E,_=inst.evaluate(r)
        if ('grant' if r in dbg['has_access'] else 'deny')!=dec or {t[0] for t in dbg['eff'] if (t[3],t[4],t[5])==r}!=E: gmism+=1
    if t % 5 == 0 and reqs:
        r=reqs[srng.randrange(len(reqs))]; sreq+=1
        dbs=Program(parse(kernel(len(inst.levels))+"\n"+to_facts(inst,reqs)+f"\nreq({r[0]}, {r[1]}).")).evaluate()
        dec,A,W,E,_=inst.evaluate(r)
        if ('grant' if r in dbs['has_access'] else 'deny')!=dec or {t[0] for t in dbs['eff'] if (t[3],t[4],t[5])==r}!=E: smism+=1
print(json.dumps({"instances":N,"requests":reqn,"decision_mismatches":mism,"effective_set_mismatches":effmism,"shadow_witness_mismatches":shmism,"preemption_witness_mismatches":premism,"restricted_batch_mismatches":gmism,"single_requests_checked":sreq,"restricted_single_mismatches":smism}))
