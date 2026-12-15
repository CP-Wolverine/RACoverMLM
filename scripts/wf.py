import sys; import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run import run
def wf(files):
    db=run(files)
    lvl={x:L for (x,L) in db['lvl']}; order=['o0','o1','o2','o3']
    bad=[(x,t,lvl[x],lvl[t]) for (x,t) in db['hasDeclaredType'] if x in lvl and t in lvl and order.index(lvl[t])!=order.index(lvl[x])-1]
    multi=[x for x in lvl if sum(1 for (a,b) in db['hasDeclaredType'] if a==x)>1]
    subcross=[(x,y) for (x,y) in db['subTypeOf'] if x in lvl and y in lvl and lvl[x]!=lvl[y]]
    cyc=[x for (x,y) in db.get('up', db.get('isa', set())) if x==y]   # up/2: kernel order (all nodes when no req facts)
    return dict(level_step_violations=bad, multiple_types=multi, cross_level_specialization=subcross, cycles=cyc)
if __name__=='__main__':
    print(wf(sys.argv[1:]))
