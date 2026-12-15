#!/usr/bin/env bash
# Regenerates every number reported in the paper. Run from artifact/.
set -euo pipefail
mkdir -p results
python3 scripts/gen_kernel.py o0 o1 o2 o3 > kernel.dl
python3 scripts/wf.py kernel.dl export.dl domain_emr.dl | tee results/wellformedness.txt
python3 scripts/run.py               | tee results/emr_results.txt        # EMR: coverage, per-level table, provenance sizes
python3 scripts/emr_oracle.py        | tee results/emr_oracle.txt       # conformance (EMR)
python3 scripts/diff_test.py 3000    | tee results/diff_3000.txt        # conformance (random), incl. witness sets
python3 scripts/scen.py              | tee results/evolution.txt        # evolution table
python3 scripts/scenarios.py > results/scenarios.json     # comparison semantics, discriminating scenarios, baseline
python3 scripts/loo.py               | tee results/loo.txt              # leave-one-out table
python3 scripts/oracle.py 20000      | tee results/oracle_20000.txt     # property-check table
python3 scripts/check_witnesses.py   | tee results/witnesses.txt        # necessity proposition, minimal witness
python3 scripts/gen_appendix_c.py                                       # Appendix C tables
