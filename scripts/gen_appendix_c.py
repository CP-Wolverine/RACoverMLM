"""Regenerate appendix/C_emr_generated.tex from domain_emr.dl (run from artifact/)."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run import run
db=run(['kernel.dl','export.dl','domain_emr.dl'])
lvl={x:L for (x,L) in db['lvl']}
typ={x:t for (x,t) in db['hasDeclaredType'] if x in lvl}
sub=sorted((x,y) for (x,y) in db['subTypeOf'] if x in lvl and y in lvl)
S=set(sub); direct=[(x,y) for (x,y) in sub if not any((x,z) in S and (z,y) in S for z in lvl)]
tt=lambda s:'\\textsf{'+s+'}'
out=['% Generated from artifact/domain_emr.dl by artifact/scripts/gen_appendix_c.py. Do not edit by hand.',
'\\begin{table*}[t]\\centering\\caption{Leveled nodes, declared types (W2), and direct specializations (W3) of the EMR snapshot.}\\label{tab:emr-nodes}\\scriptsize',
'\\begin{tabularx}{\\textwidth}{@{}lY@{}}\\toprule Level & Nodes (\\,$x : \\ty(x)$\\,) \\\\ \\midrule']
for L in ['o0','o1','o2','o3']:
    out.append(f'$O_{L[1]}$ & '+', '.join(tt(x)+(' : '+tt(typ[x]) if x in typ else '') for x in sorted(x for x in lvl if lvl[x]==L))+' \\\\')
out.append('\\midrule Specialization & '+', '.join(tt(x)+' $\\sqsubseteq_0$ '+tt(y) for x,y in direct)+' \\\\')
out.append('\\bottomrule\\end{tabularx}\\end{table*}')
tr=sorted((a,p,b) for (a,p,b) in db['triple'] if lvl.get(a)=='o3' and lvl.get(b)=='o3')
out.append('\\begin{table*}[t]\\centering\\caption{Relationship instances and attribute values among $O_3$ individuals (\\pred{triple/3} and \\pred{has\\_attribute/3} views).}\\label{tab:emr-links}\\scriptsize')
out.append('\\begin{tabularx}{\\textwidth}{@{}Y@{}}\\toprule')
out.append('; '.join(f'{tt(a)} \\emph{{{p}}} {tt(b)}' for a,p,b in tr)+'. \\\\ \\midrule')
att=sorted((x,y,v) for (x,y,v) in db['has_attribute'] if lvl.get(y)=='o3')
out.append('; '.join(f'{tt(y)}.{x}$=${v}' for x,y,v in att)+'. \\\\')
out.append('\\bottomrule\\end{tabularx}\\end{table*}')
open(os.path.join('..','appendix','C_emr_generated.tex'),'w').write('\n'.join(out)+'\n')
print('written')
