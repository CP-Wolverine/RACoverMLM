import sys, json, statistics as st
import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dl import Program, parse
SUBJ=["bobSmith","aliceMorgan","charlieRhodes","jamesMoreau","jordanDoletta","manoDelon","fatimaLoren"]
RECS=["orthoRecJ","generalRecK","generalRecT","hivRecL"]
ACTS=["view","add"]
REQS=[(s,o,a) for s in SUBJ for o in RECS for a in ACTS]
def run(files, extra=""):
    text="\n".join(open(f).read() for f in files)+"\n"+extra
    return Program(parse(text)).evaluate()
def decisions(db): return {r: (r in db['has_access']) for r in REQS}
def summary(db, version):
    dec=decisions(db); out={}
    out['allow']=sum(dec.values()); out['view_allow']=sum(v for r,v in dec.items() if r[2]=='view'); out['add_allow']=sum(v for r,v in dec.items() if r[2]=='add')
    R=set(REQS)
    if version=='main':
        app=[t for t in db['app'] if (t[3],t[4],t[5]) in R]
        sh=[t for t in db['shadowed'] if (t[1],t[2],t[3]) in R]
        pre=[t for t in db['preempted'] if (t[2],t[3],t[4]) in R]
        eff=[t for t in db['eff'] if (t[3],t[4],t[5]) in R]
        out['per_level']={L:{'applicable':sum(1 for t in app if t[1]==L),'shadowed':sum(1 for t in sh if any(a[0]==t[0] and a[1]==L and (a[3],a[4],a[5])==(t[1],t[2],t[3]) for a in app)),'preempted':len({(t[0],t[2],t[3],t[4]) for t in pre if t[1]==L}),'effective':sum(1 for t in eff if t[1]==L)} for L in ['o0','o1','o2','o3']}
        shb=[t for t in db['shadowed_by'] if (t[2],t[3],t[4]) in R]
        # compact slice: one removal reason per removed declaration  = |App| + |App \ Eff|
        sizes=sorted(sum(1 for t in app if (t[3],t[4],t[5])==r)+sum(1 for t in sh if (t[1],t[2],t[3])==r)+len({(t[0]) for t in pre if (t[2],t[3],t[4])==r}) for r in REQS)
        # full slice: every witness pair                              = |App| + |Sh| + |Pre|
        fsizes=sorted(sum(1 for t in app if (t[3],t[4],t[5])==r)+sum(1 for t in shb if (t[2],t[3],t[4])==r)+sum(1 for t in pre if (t[2],t[3],t[4])==r) for r in REQS)
        out['expl_full']={'median':st.median(fsizes),'mean':round(st.mean(fsizes),2),'p95':fsizes[int(round(0.95*len(fsizes)))-1],'max':max(fsizes),'total':sum(fsizes)}
        out['witness_pairs']={'shadow':len(shb),'preempt':len(pre),'removed_shadowed':len(sh),'removed_preempted':len({(t[0],t[2],t[3],t[4]) for t in pre}),'requests_with_extra_witness':sum(1 for a,b in zip(sorted(REQS),sorted(REQS)) if False)}
        multi=0
        for r in REQS:
            c=sum(1 for t in app if (t[3],t[4],t[5])==r)+sum(1 for t in sh if (t[1],t[2],t[3])==r)+len({(t[0]) for t in pre if (t[2],t[3],t[4])==r})
            f=sum(1 for t in app if (t[3],t[4],t[5])==r)+sum(1 for t in shb if (t[2],t[3],t[4])==r)+sum(1 for t in pre if (t[2],t[3],t[4])==r)
            multi+= f>c
        out['witness_pairs']['requests_with_extra_witness']=multi
        out['opposed']=sorted(db.get('opposed',set()))
        out['conflicts']=sum(1 for r in REQS if r in db['conflict'])
        out['mismatch']=sorted(db['annotation_mismatch'])
        out['eff_levels_per_request']=dict(__import__('collections').Counter(len({t[1] for t in eff if (t[3],t[4],t[5])==r}) for r in REQS))
    else:
        app=[t for t in db['applicable_policy'] if (t[3],t[4],t[5]) in R]
        sh=[t for t in db['is_shadowed'] if (t[2],t[3],t[4]) in R]
        pre=[t for t in db['is_preempted'] if (t[1],t[2],t[3]) in R]
        out['per_level']={L:{'applicable':sum(1 for t in app if t[1]==L),'shadowed':sum(1 for t in sh if t[1]==L)} for L in ['o0','o1','o2','o3']}
        # one removal reason per removed declaration: everything applicable except the
        # winners at the deciding (deepest winning) level, comparable with the compact slice
        rank={'o0':0,'o1':1,'o2':2,'o3':3}
        def nl_size(r):
            A={(t[0],t[1]) for t in app if (t[3],t[4],t[5])==r}
            shd={(t[0],t[1]) for t in sh if (t[2],t[3],t[4])==r}
            W=A-shd
            keep={w for w in W if W and rank[w[1]]==max(rank[x[1]] for x in W)}
            return len(A)+len(A-keep)
        sizes=sorted(nl_size(r) for r in REQS)
        out['expl_total']=sum(sizes)
        out['conflicts']=sum(1 for r in REQS if r in db.get('true_conflict',set()))
    out['expl']={'median':st.median(sizes),'mean':round(st.mean(sizes),2),'p95':sizes[int(round(0.95*len(sizes)))-1],'max':max(sizes)}
    return out, dec
if __name__=='__main__':
    import time
    configs={
     'nearest_level': (['kernel_nearest_level.dl','nearest_level_classification.dl','domain_emr.dl'],'nearest_level','isa(S, T) :- isa(S, X), isa(X, T).'),
     'main': (['kernel.dl','export.dl','domain_emr.dl'],'main',''),
    }
    res={}
    for k,(f,v,x) in configs.items():
        t=time.time(); db=run(f,x); s,d=summary(db,v); s['secs']=round(time.time()-t,1); res[k]=(s,d)
        print(k, json.dumps(s))
    d1=res['nearest_level'][1]; d2=res['main'][1]
    print('nearest-level vs this semantics, decision diffs:', [ (r,d1[r],d2[r]) for r in REQS if d1[r]!=d2[r]])
