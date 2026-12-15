#!/usr/bin/env python3
"""Summarize a benchmark CSV (version 2) into the paper's Performance table.

  python3 summarize.py ../results/bench/bench_abcdatalog.csv ../../sections/09_bench_table.tex

Batch figures are medians over the measured runs; single-request figures are
the p50/p95 over the measured requests. Also prints the checks and key ratios.
"""
import csv, statistics as st, sys
rows = list(csv.DictReader(open(sys.argv[1])))
out = sys.argv[2] if len(sys.argv) > 2 else None
by = {}
for r in rows:
    by.setdefault(r["instance"], {}).setdefault(r["mode"], []).append(r)
assert all(r["expected_match"] == "true" for r in rows), "some row has expected_match != true"
med = lambda rs, k: st.median(float(r[k]) for r in rs)
order = [("EMR", "EMR"),
         ("L4_F1000_D100", "facts $10^3$"), ("L4_F10000_D100", "facts $10^4$"),
         ("L4_F100000_D100", "base"), ("L4_F1000000_D100", "facts $10^6$"),
         ("L2_F100000_D100", "2 levels"), ("L3_F100000_D100", "3 levels"), ("L5_F100000_D100", "5 levels"),
         ("L4_F100000_D10", "10 declarations"), ("L4_F100000_D1000", "1{,}000 declarations"),
         ("L4_F100000_D100_C5", "with conflicts")]
def num(x, d=0):
    s = f"{x:,.{d}f}"
    return s.replace(",", "{,}")
lines = []
summary = {}
for inst, label in order:
    if inst not in by:
        continue
    b, s = by[inst]["batch"], by[inst]["single"][0]
    m = b[0]
    conf = int(m["conflicts"]); req = int(m["requests"])
    summary[inst] = dict(batch=med(b, "materialize_ms"), per=med(b, "per_request_ms"),
                         p50=float(s["latency_p50_ms"]), p95=float(s["latency_p95_ms"]), parse=med(b, "parse_ms"),
                         heap=max(int(r["heap_mb"]) for r in b))
    v = summary[inst]
    facts = int(m["facts"])
    fact_s = num(facts) if facts < 10**4 else {10**4: "$10^4$", 10**5: "$10^5$", 10**6: "$10^6$"}.get(facts, num(facts))
    lines.append(f"{label} & {fact_s} & {m['levels']} & {num(int(m['decls']))} & {float(m['mean_app']):.2f} & "
                 f"{round(100 * conf / req)}\\% & {num(v['batch'])} & {v['per']:.2f} & {num(v['p50'])} & {num(v['p95'])} \\\\")
tex = r"""\begin{table*}[t]
\centering
\caption{AbcDatalog~0.8.0 on a laptop (AMD Ryzen~7 PRO 7840U, 32\,GB, Windows, OpenJDK~21). Batch: one materialization decides all requests (median of five runs). Single: one materialization per request (median and 95th percentile over 50 requests). Every request of every instance agreed with the set-based oracle on decision, conflict, $|\App(r)|$, and $|\Eff(r)|$.}
\label{tab:perf}
\footnotesize
\begin{tabular}{@{}lrrrrrrrrr@{}}
\toprule
 & & & & & & \multicolumn{2}{c}{Batch} & \multicolumn{2}{c}{Single request} \\
\cmidrule(lr){7-8}\cmidrule(l){9-10}
Instance & Facts & Levels & Decl. & $|\App|$ & Confl. & ms & ms/req. & p50 ms & p95 ms \\
\midrule
""" + "\n".join(lines[:1]) + "\n\\midrule\n" + "\n".join(lines[1:]) + r"""
\bottomrule
\end{tabular}
\end{table*}
"""
if out:
    open(out, "w").write(tex)
    print("wrote", out)
for k, v in summary.items():
    print(f"{k:20} batch {v['batch']:8.1f} ms  per-req {v['per']:6.2f}  single p50 {v['p50']:8.1f} p95 {v['p95']:8.1f}  parse {v['parse']:7.1f}  heap {v['heap']}")
print("rows", len(rows), "all expected_match true; requests checked:",
      sum(int(r["measured_requests"]) for r in rows))
