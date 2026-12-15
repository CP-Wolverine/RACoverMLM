package lml.intellectualproperty.run;

import edu.harvard.seas.pl.abcdatalog.ast.Clause;
import edu.harvard.seas.pl.abcdatalog.ast.PositiveAtom;
import edu.harvard.seas.pl.abcdatalog.engine.DatalogEngine;
import edu.harvard.seas.pl.abcdatalog.engine.bottomup.sequential.SemiNaiveEngine;
import edu.harvard.seas.pl.abcdatalog.parser.DatalogParser;
import edu.harvard.seas.pl.abcdatalog.parser.DatalogTokenizer;

import java.io.PrintWriter;
import java.io.Reader;
import java.io.StringReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Properties;
import java.util.Set;
import java.util.stream.Collectors;
import java.util.stream.Stream;

/**
 * Performance benchmark for the refinement kernel (paper, Evaluation, "Performance").
 *
 * <p>Input: a directory of instances produced by {@code artifact/bench/gen_bench.py} and
 * {@code make_emr_instance.py}. Each instance has {@code program.dl} (no {@code req/2} facts),
 * {@code requests.txt}, {@code expected.txt}, and {@code meta.txt}.
 *
 * <p>Two modes per instance:
 * <ul>
 *   <li><b>batch</b>: one {@code req(s, o)} fact per pending request; one materialization
 *       ({@code engine.init}) decides all requests. Reported: parse time, materialization time,
 *       materialization time per request. Repeated {@code runs} times after one warm-up run.</li>
 *   <li><b>single</b>: the program is parsed once; for each of the first {@code singleN}
 *       requests a fresh engine is materialized with only that request's {@code req} fact.
 *       Reported: mean, p50, p95 and max of the per-request materialization time, which is
 *       the decision latency of a decision point that re-evaluates per request.
 *       Three warm-up requests precede the measured ones.</li>
 * </ul>
 * Every decided request is checked against {@code expected.txt}: decision, conflict,
 * number of applicable and of effective declarations. The time to look up
 * {@code has_access} after materialization is reported separately as {@code lookup_*};
 * it is not a decision latency.
 *
 * <p>Usage: {@code RefinableBench <instances> <out.csv> [runs=5] [maxFacts] [singleN=50] [singleRuns=1]}.
 * Instances run from small to large; the CSV is flushed after every row.
 */
public final class RefinableBench {

    private RefinableBench() {}

    private static final String HEADER = "instance,mode,engine,jvm,levels,facts,decls,requests,measured_requests,run,"
            + "parse_ms,materialize_ms,per_request_ms,latency_mean_ms,latency_p50_ms,latency_p95_ms,latency_max_ms,"
            + "lookup_p50_us,lookup_p95_us,grants,conflicts,mean_app,mean_eff,"
            + "workload_mean_app,workload_conflicts,workload_only_default,expected_match,mismatches,heap_mb";

    /** Outcome of one request: decision, conflict flag, |App|, |Eff|. */
    private record Outcome(String decision, int conflict, int app, int eff) {
        String key() {
            return decision + " " + conflict + " " + app + " " + eff;
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("usage: RefinableBench <instances> <out.csv> [runs=5] [maxFacts] [singleN=50] [singleRuns=1]");
            System.exit(2);
        }
        Path root = Paths.get(args[0]);
        Path out = Paths.get(args[1]);
        int runs = args.length > 2 ? Integer.parseInt(args[2]) : 5;
        long maxFacts = args.length > 3 ? Long.parseLong(args[3]) : Long.MAX_VALUE;
        int singleN = args.length > 4 ? Integer.parseInt(args[4]) : 50;
        int singleRuns = args.length > 5 ? Integer.parseInt(args[5]) : 1;
        if (out.toAbsolutePath().getParent() != null) {
            Files.createDirectories(out.toAbsolutePath().getParent());
        }

        List<Path> instances;
        try (Stream<Path> s = Files.list(root)) {
            instances = s.filter(p -> Files.exists(p.resolve("program.dl"))).collect(Collectors.toList());
        }
        Map<Path, Properties> meta = new HashMap<>();
        for (Path p : instances) {
            Properties m = new Properties();
            try (Reader r = Files.newBufferedReader(p.resolve("meta.txt"), StandardCharsets.UTF_8)) {
                m.load(r);
            }
            meta.put(p, m);
        }
        instances.sort(Comparator.comparingLong((Path p) -> Long.parseLong(meta.get(p).getProperty("facts", "0")))
                .thenComparing(p -> p.getFileName().toString()));

        try (PrintWriter csv = new PrintWriter(Files.newBufferedWriter(out, StandardCharsets.UTF_8))) {
            csv.println(HEADER);
            csv.flush();
            for (Path inst : instances) {
                Properties m = meta.get(inst);
                if (Long.parseLong(m.getProperty("facts", "0")) > maxFacts) {
                    System.out.println(inst.getFileName() + ": skipped (facts > maxFacts)");
                    continue;
                }
                runInstance(inst, m, runs, singleN, singleRuns, csv);
            }
        }
        System.out.println("wrote " + out);
    }

    private static void runInstance(Path inst, Properties m, int runs, int singleN, int singleRuns,
                                    PrintWriter csv) throws Exception {
        String name = inst.getFileName().toString();
        String text = Files.readString(inst.resolve("program.dl"), StandardCharsets.UTF_8);
        List<String[]> requests = readRows(inst.resolve("requests.txt"), 3);
        Map<String, String> expected = new HashMap<>();
        if (Files.exists(inst.resolve("expected.txt"))) {
            for (String[] e : readRows(inst.resolve("expected.txt"), 4)) {
                expected.put(e[0] + " " + e[1] + " " + e[2], String.join(" ", Arrays.copyOfRange(e, 3, e.length)));
            }
        }
        Set<String> pairs = new LinkedHashSet<>();
        for (String[] r : requests) {
            pairs.add("req(" + r[0] + ", " + r[1] + ").");
        }
        String reqText = String.join("\n", pairs) + "\n";

        // ---- batch mode -------------------------------------------------------------
        for (int run = 0; run <= runs; run++) {                  // run 0 is the warm-up
            System.gc();
            long t0 = System.nanoTime();
            Set<Clause> program = parse(text + "\n" + reqText);
            long t1 = System.nanoTime();
            DatalogEngine engine = new SemiNaiveEngine(false);
            engine.init(program);
            long t2 = System.nanoTime();

            long[] lookup = new long[requests.size()];
            int grants = 0, conflicts = 0, mismatches = 0;
            long sumApp = 0, sumEff = 0;
            for (int i = 0; i < requests.size(); i++) {
                String[] r = requests.get(i);
                long a = System.nanoTime();
                engine.query(atom("has_access(" + r[0] + ", " + r[1] + ", " + r[2] + ")"));
                lookup[i] = System.nanoTime() - a;
                Outcome o = outcome(engine, r);
                grants += o.decision().equals("grant") ? 1 : 0;
                conflicts += o.conflict();
                sumApp += o.app();
                sumEff += o.eff();
                mismatches += mismatch(expected, r, o) ? 1 : 0;
            }
            long heapMb = (Runtime.getRuntime().totalMemory() - Runtime.getRuntime().freeMemory()) >> 20;
            if (run == 0) {
                continue;
            }
            long[] sorted = lookup.clone();
            Arrays.sort(sorted);
            double materializeMs = (t2 - t1) / 1e6;
            emit(csv, name, "batch", m, requests.size(), requests.size(), run,
                    fmt((t1 - t0) / 1e6), fmt(materializeMs), fmt(materializeMs / requests.size()), "", "", "", "",
                    fmt(pct(sorted, 0.50) / 1e3), fmt(pct(sorted, 0.95) / 1e3),
                    grants, conflicts, sumApp, sumEff, expected.isEmpty(), mismatches, heapMb);
        }

        // ---- single-request mode ----------------------------------------------------
        int n = Math.min(singleN, requests.size());
        if (n == 0) {
            return;
        }
        long p0 = System.nanoTime();
        Set<Clause> base = parse(text);
        long p1 = System.nanoTime();
        for (int run = 1; run <= singleRuns; run++) {
            long[] lat = new long[n];
            int grants = 0, conflicts = 0, mismatches = 0;
            long sumApp = 0, sumEff = 0, heapMb = 0;
            for (int i = -3; i < n; i++) {                       // i < 0: warm-up requests
                String[] r = requests.get(Math.floorMod(i, requests.size()));
                Set<Clause> program = new HashSet<>(base);
                program.addAll(parse("req(" + r[0] + ", " + r[1] + ")."));
                System.gc();
                long a = System.nanoTime();
                DatalogEngine engine = new SemiNaiveEngine(false);
                engine.init(program);
                long b = System.nanoTime();
                if (i < 0) {
                    continue;
                }
                lat[i] = b - a;
                Outcome o = outcome(engine, r);
                grants += o.decision().equals("grant") ? 1 : 0;
                conflicts += o.conflict();
                sumApp += o.app();
                sumEff += o.eff();
                mismatches += mismatch(expected, r, o) ? 1 : 0;
                heapMb = Math.max(heapMb, (Runtime.getRuntime().totalMemory() - Runtime.getRuntime().freeMemory()) >> 20);
            }
            long[] sorted = lat.clone();
            Arrays.sort(sorted);
            double mean = Arrays.stream(lat).average().orElse(0) / 1e6;
            emit(csv, name, "single", m, requests.size(), n, run,
                    fmt((p1 - p0) / 1e6), "", fmt(mean), fmt(mean), fmt(pct(sorted, 0.50) / 1e6),
                    fmt(pct(sorted, 0.95) / 1e6), fmt(sorted[sorted.length - 1] / 1e6), "", "",
                    grants, conflicts, sumApp, sumEff, expected.isEmpty(), mismatches, heapMb);
        }
    }

    private static Outcome outcome(DatalogEngine engine, String[] r) throws Exception {
        String sxa = r[0] + ", " + r[1] + ", " + r[2];
        boolean grant = !engine.query(atom("has_access(" + sxa + ")")).isEmpty();
        boolean conflict = !engine.query(atom("conflict(" + sxa + ")")).isEmpty();
        int app = engine.query(atom("app(R, L, E, " + sxa + ")")).size();
        int eff = engine.query(atom("eff(R, L, E, " + sxa + ")")).size();
        return new Outcome(grant ? "grant" : "deny", conflict ? 1 : 0, app, eff);
    }

    /** True if expected.txt has this request and disagrees (on as many columns as it provides). */
    private static boolean mismatch(Map<String, String> expected, String[] r, Outcome o) {
        String exp = expected.get(r[0] + " " + r[1] + " " + r[2]);
        if (exp == null) {
            return false;
        }
        String[] e = exp.split(" ");
        String[] g = o.key().split(" ");
        for (int i = 0; i < Math.min(e.length, g.length); i++) {
            if (!e[i].equals(g[i])) {
                return true;
            }
        }
        return false;
    }

    private static void emit(PrintWriter csv, String name, String mode, Properties m, int requests, int measured,
                             int run, String parseMs, String materializeMs, String perRequestMs,
                             String latMean, String latP50, String latP95, String latMax,
                             String lookupP50, String lookupP95, int grants, int conflicts, long sumApp,
                             long sumEff, boolean noExpected, int mismatches, long heapMb) {
        String line = String.join(",",
                name, mode, "abcdatalog-0.8.0-seminaive", System.getProperty("java.version"),
                m.getProperty("levels", ""), m.getProperty("facts", ""), m.getProperty("decls", ""),
                Integer.toString(requests), Integer.toString(measured), Integer.toString(run),
                parseMs, materializeMs, perRequestMs, latMean, latP50, latP95, latMax, lookupP50, lookupP95,
                Integer.toString(grants), Integer.toString(conflicts),
                fmt((double) sumApp / measured), fmt((double) sumEff / measured),
                m.getProperty("mean_app", ""), m.getProperty("conflicts", ""), m.getProperty("only_default", ""),
                noExpected ? "" : Boolean.toString(mismatches == 0), Integer.toString(mismatches),
                Long.toString(heapMb));
        csv.println(line);
        csv.flush();
        System.out.println(line);
    }

    private static Set<Clause> parse(String text) throws Exception {
        return DatalogParser.parseProgram(new DatalogTokenizer(new StringReader(text)));
    }

    private static PositiveAtom atom(String q) throws Exception {
        return DatalogParser.parseQuery(new DatalogTokenizer(new StringReader(q + "?")));
    }

    private static List<String[]> readRows(Path p, int minCols) throws Exception {
        List<String[]> rows = new ArrayList<>();
        for (String l : Files.readAllLines(p, StandardCharsets.UTF_8)) {
            String[] parts = l.trim().split("\\s+");
            if (parts.length >= minCols) {
                rows.add(parts);
            }
        }
        return rows;
    }

    private static double pct(long[] sorted, double q) {
        if (sorted.length == 0) {
            return 0;
        }
        return sorted[Math.min(sorted.length - 1, Math.max(0, (int) Math.ceil(q * sorted.length) - 1))];
    }

    private static String fmt(double v) {
        return String.format(Locale.ROOT, "%.3f", v);
    }
}
