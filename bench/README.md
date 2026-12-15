# Performance benchmark (paper: Evaluation, "Performance")

This directory produces the numbers for the Performance subsection. It is
self-contained: the Maven build is `java/pom.xml` (AbcDatalog 0.8.0, Java 21);
the GitHub repository is not needed.

## Run

Requirements: JDK 21+, Maven 3.8+, Python 3.8+, internet access for the first
Maven run (it downloads AbcDatalog 0.8.0 and two Maven plugins).

```bash
unzip refinable-ac-artifact.zip
bash artifact/bench/run_abcdatalog.sh                                # full sweep
bash artifact/bench/run_abcdatalog.sh --max-facts 100000 --single 20 # quicker trial
```

Options: `--runs N` (batch runs per instance, default 5), `--single N`
(requests decided one at a time per instance, default 50), `--single-runs N`
(default 1), `--max-facts N` (skip larger sweep points).

The full sweep takes roughly half an hour on a laptop, most of it in the
single-request mode of the 10^6-fact instance. The script regenerates all
instances, builds and runs `RefinableBench` with Maven, and writes

- `artifact/bench/results/bench_abcdatalog.csv`
- `artifact/bench/results/bench_env.txt`

Send both files back. The CSV is flushed after every row and instances run
from small to large, so an interrupted run still yields usable rows. The JVM
heap defaults to 12 GB (`MAVEN_OPTS=-Xmx12g`).

## What is measured

Each instance is measured in two modes.

| Mode | What happens | Reported |
|---|---|---|
| `batch` | one `req(s, o)` fact per pending request; one materialization decides all requests; 1 warm-up + 5 measured runs | `parse_ms`, `materialize_ms`, `per_request_ms` (= materialization / requests) |
| `single` | program parsed once; for each of the first 50 requests a fresh engine is materialized with only that request's `req` fact; 3 warm-up requests first | `latency_mean_ms`, `latency_p50_ms`, `latency_p95_ms`, `latency_max_ms` |

`single` is the decision latency of a decision point that evaluates each
request on its own; AbcDatalog has no incremental evaluation, so each request
pays for loading the snapshot into a fresh engine.

`lookup_p50_us` and `lookup_p95_us` time the `has_access` query after
materialization. They are lookups in an already computed relation and must not
be reported as decision latency.

Every decided request is checked against `expected.txt`: decision, conflict,
number of applicable declarations, number of effective declarations.
`expected_match` is `true` only if all four agree for every decided request.

Columns: `grants` and `conflicts` count decided requests (a conflict is
counted per request, with its action); `mean_app` and `mean_eff` are measured
by the engine; `workload_*` are the generator's statistics from `meta.txt`.

## Instances

`make_emr_instance.py` adds the EMR domain (56 requests; expected results are
the paper's reference results). `gen_bench.py --sweep` writes ten synthetic
instances, one factor at a time around a base point of 4 levels, 100,000
facts, 100 declarations and no conflicts:

| Dimension | Values |
|---|---|
| ground facts | 1,000; 10,000; 100,000; 1,000,000 |
| levels | 2; 3; 4; 5 |
| declarations | 10; 100; 1,000 |
| conflict rate | 0% (all instances); 5% (`L4_F100000_D100_C5`) |

Each has 200 requests. How the generator builds them:

- **Model.** Two hierarchies (subjects, objects), well formed by construction.
  The levels above the individuals form a fixed backbone: 48 nodes per side on
  the level just above the individuals, a quarter of that per level further
  up. Only the individuals and their relationships grow with the fact count.
- **Policy.** An explicit deny-by-default pair at the roots. Every other
  declaration is anchored at a requested subject and object and scoped at
  ancestors; the (subject level, object level) pairs are assigned round-robin.
  So the number of applicable declarations per request does not depend on the
  model size (about 2 at 10^3–10^6 facts, as in EMR, where it is 2.27).
- **Conflicts.** The policy is evaluated with the set-based reference
  semantics (`scripts/oracle.py`). Declarations that cause conflicts are
  redrawn until none is left. For a nonzero target, opposite-effect duplicates
  of effective declarations are added until the target is reached.
- **Expected results.** `expected.txt` comes from the same set-based reference
  semantics, which is independent of Datalog. This gives an expected result
  for every instance, including 10^6 facts.

## Request-restricted evaluation

The kernel computes the scope order only for the nodes it consults: request
endpoints (`req/2`) and declaration scopes. Without `req` facts, every node is
included. The full classification `isa/2`, which constraint programs
may use, is in the export layer (`export.dl`). Decisions are identical in all
modes; `scripts/diff_test.py` checks this against the set-based semantics on
3,000 random instances.

## What to check in the output

- `expected_match` is `true` in every row. For EMR, `grants` is 35 and
  `conflicts` 0 in batch mode.
- If AbcDatalog reports a parse error or runs out of memory, send the message.

## Troubleshooting

- `... is missing; unzip the complete artifact/ directory`: the script also
  needs `artifact/scripts/` and `artifact/kernel.dl`.
- Maven cannot resolve `io.github.harvardpl:AbcDatalog:0.8.0`: the first run
  needs internet access (or a Maven mirror).
- `$'\r': command not found` (Windows): the script got Windows line endings;
  run `sed -i 's/\r$//' artifact/bench/run_abcdatalog.sh`, or use Git Bash/WSL.
- Python is looked up as `python3`, `python`, then `py -3`.

## Paper table

```bash
python3 summarize.py ../results/bench/bench_abcdatalog.csv ../../sections/09_bench_table.tex
```

The measured files of 20 Nov 2026 are in `artifact/results/bench/`.

## Reference evaluator (optional, slow)

```bash
python3 gen_bench.py --sweep --max-facts 100000 --out instances
python3 make_emr_instance.py instances/EMR
python3 bench_reference.py instances results/bench_reference.csv --max-facts 100000 --single 5
```
