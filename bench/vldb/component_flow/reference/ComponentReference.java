import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.List;
import java.util.Set;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;

/** Independent exact cardinality for one timed-out, disconnected SELECT.
 * No TripleLight term, ID, storage code or estimate enters the count. */
public final class ComponentReference {
    private record Product(PathTree active, PathBlock.Route outgoing, PathBlock.Route incoming) {
        static Product parse(String query) {
            var branches = PathBlock.parse(query);
            if (branches.size() != 1 || branches.get(0).size() != 4)
                throw new IllegalArgumentException("expected four mandatory conditions");
            var atoms = branches.get(0);
            var left = atoms.get(0);
            var out = atoms.get(1);
            var in = atoms.get(2);
            var star = atoms.get(3);
            for (var atom : atoms) {
                var link = atom.route();
                if (link.pair() != PathBlock.Pair.NONE || link.choices().size() != 1
                        || link.choices().get(0).inverse() || link.choices().get(0).predicate() == null)
                    throw new IllegalArgumentException("expected one forward label per condition");
            }
            // Set.of rejects aliases, even a hidden dependence between factors.
            var vars = Set.of(left.start(), left.end(), out.start(), out.end(), in.start());
            if (vars.stream().anyMatch(PathBlock.Term::constant)
                    || !left.start().equals(star.start()) || !out.start().equals(in.end())
                    || !left.route().direct() || !out.route().direct() || !in.route().direct()
                    || star.route().kind() != PathBlock.Operation.STAR || !star.end().constant())
                throw new IllegalArgumentException("unexpected dependency");
            var plan = PathTree.parse(query);
            var seeds = plan.branches().get(0);
            if (seeds.size() != 2 || seeds.get(0).mode() != PathTree.Mode.ANCHORED
                    || seeds.get(1).mode() != PathTree.Mode.PAIR)
                throw new IllegalArgumentException("changed anchor");
            return new Product(new PathTree(List.of(List.of(seeds.get(0))), 2, 1),
                               out.route(), in.route());
        }

        // A middle must occur in both roles. HDT assigns all such terms the
        // same prefix of subject and object IDs. A separate scan per role
        // counts every pair once, including loops and coinciding predicates.
        long passive(VolumeGraph graph, int shared) {
            if (shared >= 1 << 27) throw new VolumeMeter.Refused("dictionary");
            var degree = new int[shared + 1];
            graph.scan(graph.route(outgoing).links()[0], 0, 0, (middle, leaf) -> {
                if (middle <= shared) degree[middle] = Math.incrementExact(degree[middle]);
                return 0;
            });
            return graph.scan(graph.route(incoming).links()[0], 0, 0,
                              (src, middle) -> middle <= shared ? degree[middle] : 0);
        }

        void report(HDT hdt) {
            var meter = new VolumeMeter();
            meter.begin(90_000_000_000L);
            var graph = new VolumeGraph(hdt, meter);
            int shared = Math.toIntExact(hdt.getDictionary().getNshared());
            String outcome;
            try {
                long x = new VolumeCount(graph, meter, false).evaluate(active);
                long y = passive(graph, shared);
                meter.check();
                var n = BigInteger.valueOf(x).multiply(BigInteger.valueOf(y));
                outcome = "count " + x + " " + y + " " + n;
            } catch (VolumeMeter.Refused e) {
                outcome = e.getMessage() + " - - -";
            } catch (ArithmeticException e) {
                outcome = "overflow - - -";
            }
            System.out.println("C " + outcome + " " + shared + " " + meter.fields());
        }
    }

    public static void main(String[] args) throws Exception {
        var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        var product = Product.parse(input.readLine());
        if (input.readLine() != null) throw new IllegalArgumentException("only one SELECT");
        if (args.length == 0) {
            System.out.println("ready");
            return;
        }
        try (var base = HDTManager.mapHDT(Path.of(args[0]))) {
            if (base.getTriples().getNumberOfElements() != Long.parseLong(args[1]))
                throw new IllegalStateException("unexpected graph size");
            if (args.length == 3 && args[2].equals("fixture")) {
                product.report(base);
            } else if (args[2].equals("mapped") && args[3].equals("-")
                       && base.getDictionary().getNsubjects() == Long.parseLong(args[4])) {
                HdtIndex.load(base, Path.of(args[5]));
                product.report(HdtVariant.checkedView(base, args));
            } else throw new IllegalArgumentException("unrecognized graph mode");
        }
    }
}
