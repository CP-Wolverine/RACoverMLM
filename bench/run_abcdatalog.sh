#!/usr/bin/env bash
# Runs the performance benchmark on AbcDatalog 0.8.0.
# Self-contained: the Maven build is bench/java/pom.xml; the GitHub repository is not needed.
# Requirements: JDK 21+, Maven 3.8+, Python 3.8+, internet access for the first Maven run.
#
# Usage (from any directory):
#   bash artifact/bench/run_abcdatalog.sh                               # full sweep, 5 runs each
#   bash artifact/bench/run_abcdatalog.sh --max-facts 100000 --runs 3   # smaller sweep
#   options: --runs N (batch runs, default 5), --single N (requests decided one at a
#            time per instance, default 50), --single-runs N (default 1), --max-facts N
#
# Expect roughly half an hour on a laptop for the full sweep, most of it in the
# single-request mode of the 10^6-fact instance.
#
# Results: artifact/bench/results/bench_abcdatalog.csv and bench_env.txt
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"     # .../artifact/bench
JAVA_PROJECT="$HERE/java"
MAX_FACTS=1000000
RUNS=5
SINGLE=50
SINGLE_RUNS=1
POSITIONAL=()
while [ $# -gt 0 ]; do
  case "$1" in
    --max-facts)  MAX_FACTS="$2"; shift 2 ;;
    --runs)       RUNS="$2"; shift 2 ;;
    --single)     SINGLE="$2"; shift 2 ;;
    --single-runs) SINGLE_RUNS="$2"; shift 2 ;;
    -h|--help)    sed -n '2,16p' "$0"; exit 0 ;;
    *)            POSITIONAL+=("$1"); shift ;;
  esac
done
[ ${#POSITIONAL[@]} -ge 1 ] && MAX_FACTS="${POSITIONAL[0]}"
[ ${#POSITIONAL[@]} -ge 2 ] && RUNS="${POSITIONAL[1]}"

# Python 3 interpreter (python3 on Linux/macOS, often python or py -3 on Windows)
PY=""
for c in python3 python; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' 2>/dev/null; then PY="$c"; break; fi
done
if [ -z "$PY" ] && command -v py >/dev/null 2>&1; then PY="py -3"; fi
[ -n "$PY" ] || { echo "ERROR: Python 3 not found (tried python3, python, py -3)." >&2; exit 1; }
command -v mvn  >/dev/null 2>&1 || { echo "ERROR: mvn not found on PATH (Maven 3.8+ required)." >&2; exit 1; }
command -v java >/dev/null 2>&1 || { echo "ERROR: java not found on PATH (JDK 21+ required)." >&2; exit 1; }
for f in "$JAVA_PROJECT/pom.xml" \
         "$JAVA_PROJECT/src/main/java/lml/intellectualproperty/run/RefinableBench.java" \
         "$HERE/../scripts/gen_kernel.py" "$HERE/../kernel.dl"; do
  [ -f "$f" ] || { echo "ERROR: $f is missing; unzip the complete artifact/ directory." >&2; exit 1; }
done

echo "maven build: $JAVA_PROJECT/pom.xml"
echo "python     : $PY"
echo "max facts  : $MAX_FACTS   batch runs: $RUNS   single-request mode: $SINGLE requests x $SINGLE_RUNS run(s)"

mkdir -p "$HERE/results"
echo "== generating instances =="
rm -rf "$HERE/instances"   # never mix instances of different generator versions
$PY "$HERE/make_emr_instance.py" "$HERE/instances/EMR"
$PY "$HERE/gen_bench.py" --sweep --max-facts "$MAX_FACTS" --out "$HERE/instances"

{
  echo "date=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "os=$(uname -srm 2>/dev/null || echo unknown)"
  echo "cpu=$( (grep -m1 'model name' /proc/cpuinfo 2>/dev/null | cut -d: -f2-) || sysctl -n machdep.cpu.brand_string 2>/dev/null || echo unknown)"
  echo "cores=$( (nproc 2>/dev/null) || sysctl -n hw.ncpu 2>/dev/null || echo unknown)"
  echo "ram=$( (grep MemTotal /proc/meminfo 2>/dev/null | awk '{print $2 " kB"}') || sysctl -n hw.memsize 2>/dev/null || echo unknown)"
  echo "java=$(java -version 2>&1 | head -1)"
  echo "maven=$(mvn -v 2>/dev/null | head -1)"
  echo "maven_opts=${MAVEN_OPTS:--Xmx12g (default set by this script)}"
  echo "runs=$RUNS single=$SINGLE single_runs=$SINGLE_RUNS max_facts=$MAX_FACTS"
  echo "bench_version=2"
} > "$HERE/results/bench_env.txt"

# Maven runs inside bench/java; exec.args is split on spaces, so the paths are
# given relative to it (../instances, ../results), which contain no spaces.
echo "== running AbcDatalog benchmark (the first run downloads AbcDatalog and plugins) =="
cd "$JAVA_PROJECT"
MAVEN_OPTS="${MAVEN_OPTS:--Xmx12g}" mvn -q -B -ntp compile exec:java \
  "-Dexec.args=../instances ../results/bench_abcdatalog.csv $RUNS $MAX_FACTS $SINGLE $SINGLE_RUNS"

echo
echo "Done. Please send back:"
echo "  $HERE/results/bench_abcdatalog.csv"
echo "  $HERE/results/bench_env.txt"
