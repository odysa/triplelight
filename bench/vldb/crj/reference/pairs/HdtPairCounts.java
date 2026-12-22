import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.List;
import java.util.Locale;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;

/** A mapped SPO traversal plus a distinct incoming-edge pass, with no native evaluator. */
public final class HdtPairCounts {
    private static long bytes(int ids) { return 8L * (ids / 64L + 1); }

    private static long reserve(StrictSpo.Domain d, int power, int width) {
        if (power < 10 || power > 25 || width < 1 || width > (1 << 20)
                || d.subjects() > d.triples() || d.predicates() > d.triples() || d.objects() > d.triples())
            throw new IllegalArgumentException("invalid allocation dimensions");
        long required = 8L * ((1 << power) + (1 << (power - 7)) + width)
                + 2 * bytes(d.objects()) + 4 * bytes(d.shared()) + bytes(d.predicates());
        if (required > (512L << 20)) throw new IllegalArgumentException("array bound");
        return required;
    }

    private static void evaluate(HDT graph, PairPlan plan, int power, int width, boolean partitionCheck) {
        var d = StrictSpo.Domain.of(graph);
        long expected = reserve(d, power, width);
        var table = new PairTable(d.subjects(), d.objects(), power);
        var shared = new SharedValues(plan.shared(), table, width);
        var loop = new LoopProduct(plan.diagonal(), d);
        var one = new SupportedEdges(plan.single(), d.shared());
        var two = new SupportedEdges(plan.compound(), d.shared());
        var scan = new StrictSpo(graph, d);
        long bytes = scan.payload() + shared.payload() + loop.payload() + one.payload() + two.payload();
        if (bytes != expected) throw new IllegalStateException("allocation discrepancy");
        System.out.printf("H %d %d %d %d %d %d %d %d%n", d.triples(), d.subjects(), d.predicates(),
                d.objects(), d.shared(), power, width, bytes);
        scan.read(new StrictSpo.Fold() {
            @Override public void hit(int s, int p, int o) {
                loop.hit(s, p, o);
                shared.hit(s, p, o);
                one.hit(s, p, o);
                two.hit(s, p, o);
            }
            @Override public void end(int s) {
                loop.end(s);
                shared.end(s);
                one.end(s);
                two.end(s);
            }
        });
        loop.write();
        var result = shared.write();
        System.out.flush();

        one.seal();
        two.seal();
        scan.read(new StrictSpo.Fold() {
            @Override public void hit(int s, int p, int o) {
                one.hit(s, p, o);
                two.hit(s, p, o);
            }
            @Override public void end(int s) {
                one.end(s);
                two.end(s);
            }
        });
        one.write(0);
        two.write(1);
        System.out.flush();

        if (partitionCheck || result.retryable()) {
            for (int part = 0; part < 2; part++) {
                shared.reset(part);
                scan.read(shared);
                shared.write();
            }
        }
        System.out.println("E 4");
    }

    public static void main(String[] args) throws Exception {
        Locale.setDefault(Locale.ROOT);
        List<String> queries;
        try (var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8))) {
            queries = input.lines().toList();
        }
        if (args.length == 0) {
            PairPlan.parse(null, queries);
            System.out.println("E 4");
            return;
        }
        try (var base = HDTManager.mapHDT(Path.of(args[0]))) {
            if (base.getTriples().getNumberOfElements() != Long.parseLong(args[1]))
                throw new IllegalStateException("wrong graph");
            if (args.length == 5 && args[2].equals("fixture")) {
                if (base.getTriples().getNumberOfElements() > 100_000)
                    throw new IllegalArgumentException("non-fixture graph");
                evaluate(base, PairPlan.parse(base.getDictionary(), queries), Integer.parseInt(args[3]),
                        Integer.parseInt(args[4]), true);
                return;
            }
            if (args.length < 11 || !args[2].equals("mapped") || !args[3].equals("-")
                    || base.getDictionary().getNsubjects() != Long.parseLong(args[4]))
                throw new IllegalArgumentException("unrecognized mapping");
            HdtIndex.load(base, Path.of(args[5]));
            HDT graph = HdtVariant.checkedView(base, args);
            evaluate(graph, PairPlan.parse(graph.getDictionary(), queries), 25, 1 << 20, false);
        }
    }
}
