import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.Base64;
import java.util.BitSet;
import java.util.HashMap;

import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;
import org.rdfhdt.hdtjena.NodeDictionary;

import static org.rdfhdt.hdt.enums.TripleComponentRole.OBJECT;
import static org.rdfhdt.hdt.enums.TripleComponentRole.SUBJECT;

/** Original two-column SELECTs with constant-anchored closures and a projected triple.
 * Evaluate each closure once, preserving every hidden intermediate of a sequence. */
public final class HdtPairs {
    private static final int ROWS = 100_000, BYTES = 32 << 20;
    private static final long NANOS = 60_000_000_000L;

    private record Plan(PathBlock.Route output, PathBlock.Atom first, PathBlock.Atom second,
                        PathBlock.Route prefix) {
        static Plan parse(String text) {
            var scope = AnchorPlan.parse("x1,x2\t" + text);
            var branches = PathBlock.parse(text);
            if (branches.size() != 1) throw new IllegalArgumentException("unexpected union");
            var atoms = branches.get(0);
            var edge = atoms.get(0);
            var root = edge.start();
            if (atoms.size() < 2 || atoms.size() > 3 || !forward(edge)
                    || root.slot() != scope.projection()[0] || edge.end().slot() != scope.projection()[1])
                throw new IllegalArgumentException("unexpected projection");
            var next = atoms.get(1);
            if (atoms.size() == 3 && forward(next)) {
                var hidden = next.end();
                if (scope.width() != 3 || !next.start().equals(root) || hidden.constant()
                        || hidden.equals(root) || hidden.equals(edge.end()))
                    throw new IllegalArgumentException("expected one private sequence slot");
                return new Plan(edge.route(), anchored(atoms.get(2), hidden), null, next.route());
            }
            if (scope.width() != 2) throw new IllegalArgumentException("unexpected private slot");
            return new Plan(edge.route(), anchored(next, root),
                    atoms.size() == 3 ? anchored(atoms.get(2), root) : null, null);
        }

        private static boolean forward(PathBlock.Atom atom) {
            return atom.route().direct() && !atom.route().choices().get(0).inverse();
        }

        private static PathBlock.Atom anchored(PathBlock.Atom atom, PathBlock.Term endpoint) {
            var a = atom.start().constant() ? atom : atom.turn();
            var kind = a.route().kind();
            if (!a.start().constant() || !a.end().equals(endpoint) || a.route().pair() != PathBlock.Pair.NONE
                    || !(kind == PathBlock.Operation.STAR || kind == PathBlock.Operation.PLUS))
                throw new IllegalArgumentException("expected an anchored link closure");
            return a;
        }

        String shape() {
            if (prefix != null) return "sequence";
            return second == null ? "closure" : "intersection";
        }
    }

    private final VolumeMeter meter = new VolumeMeter();
    private final VolumeGraph graph;
    private final VolumeReach reach;
    private final NodeDictionary dictionary;
    private final int subjects;

    private HdtPairs(HDT mapped) {
        graph = new VolumeGraph(mapped, meter);
        reach = new VolumeReach(graph, meter);
        dictionary = new NodeDictionary(mapped.getDictionary());
        subjects = Math.toIntExact(mapped.getDictionary().getNsubjects());
    }

    private static String token(String value) {
        return Base64.getEncoder().encodeToString(value.getBytes(StandardCharsets.UTF_8));
    }

    private String term(int id) {
        if (!graph.active(id)) throw new IllegalStateException("inactive output term");
        var node = id <= subjects ? dictionary.getNode(id, SUBJECT) : dictionary.getNode(id - subjects, OBJECT);
        if (node.isURI()) return "U," + token(node.getURI());
        if (node.isBlank()) return "B," + token(node.getBlankNodeLabel());
        if (!node.isLiteral()) throw new IllegalStateException("unknown output term");
        String datatype = node.getLiteralDatatypeURI();
        return "L," + token(node.getLiteralLexicalForm()) + "," + token(node.getLiteralLanguage())
                + "," + token(datatype == null ? "" : datatype);
    }

    private final class Answer {
        private final StringBuilder wire = new StringBuilder();
        private final HashMap<Integer, String> terms = new HashMap<>();
        private int rows;

        long append(int x, int y, int copies) {
            if (copies == 0) return 0;
            if (copies > ROWS - rows) throw new VolumeMeter.Refused("rows");
            String a = terms.computeIfAbsent(x, HdtPairs.this::term);
            String b = terms.computeIfAbsent(y, HdtPairs.this::term);
            long width = (long)a.length() + b.length() + 2;
            if (width * copies > BYTES - wire.length()) throw new VolumeMeter.Refused("bytes");
            for (int i = 0; i < copies; i++) wire.append(a).append(' ').append(b).append('\n');
            rows += copies;
            return copies;
        }

        byte[] bytes() {
            if (rows == 0) return new byte[]{'\n'};
            return wire.toString().getBytes(StandardCharsets.US_ASCII);
        }
    }

    private void endpoints(PathBlock.Atom closure, VolumeGraph.Weight visit) {
        int anchor = graph.endpoint(closure.start().iri());
        reach.walk(graph.route(closure.route()), anchor, 0, true, visit);
    }

    private void execute(Plan plan, Answer answer) {
        var output = graph.route(plan.output()).links()[0];
        if (plan.prefix() != null) {
            // Each distinct hidden endpoint contributes one witness for each incoming prefix edge.
            // Count them before visiting the projected predicate, avoiding repeated subject searches.
            int[] counts = new int[subjects + 1];
            var prefix = graph.route(plan.prefix()).links()[0];
            endpoints(plan.first(), (anchor, z) -> graph.scan(prefix, 0, z, (x, ignored) -> {
                counts[x] = Math.incrementExact(counts[x]);
                return 0;
            }));
            graph.scan(output, 0, 0, (x, y) -> answer.append(x, y, counts[x]));
            return;
        }
        var roots = new BitSet();
        endpoints(plan.first(), (anchor, x) -> {
            if (x <= subjects) roots.set(x);
            return 0;
        });
        if (plan.second() != null) {
            var other = new BitSet();
            endpoints(plan.second(), (anchor, x) -> {
                if (x <= subjects) other.set(x);
                return 0;
            });
            roots.and(other);
        }
        for (int x = roots.nextSetBit(1); x >= 0; x = roots.nextSetBit(x + 1))
            graph.scan(output, x, 0, (left, right) -> answer.append(left, right, 1));
    }

    private void reply(String text, PrintStream out) {
        long start = System.nanoTime();
        meter.begin(NANOS);
        String status = "ok";
        var answer = new Answer();
        byte[] body = null;
        try {
            execute(Plan.parse(text), answer);
            body = answer.bytes();
            meter.check();
        } catch (VolumeMeter.Refused stop) {
            status = switch (stop.getMessage()) {
                case "rows" -> "oversized_rows";
                case "bytes" -> "oversized_bytes";
                case "timeout" -> "timeout";
                default -> "unsupported";
            };
        } catch (RuntimeException error) {
            status = "error";
        }
        long elapsed = System.nanoTime() - start;
        if ("ok".equals(status) && elapsed > NANOS) status = "timeout";
        boolean ok = "ok".equals(status);
        out.println(status + " " + elapsed + " " + (ok ? answer.rows : 0) + " " + (ok ? body.length : 0));
        if (ok) out.write(body, 0, body.length);
        out.flush();
    }

    public static void main(String[] args) throws Exception {
        var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        var out = System.out;
        System.setOut(new PrintStream(OutputStream.nullOutputStream()));
        if (args.length == 0) {
            for (String text; (text = input.readLine()) != null;) out.println(Plan.parse(text).shape());
            return;
        }
        try (var source = HDTManager.mapHDT(Path.of(args[0]))) {
            long count = source.getTriples().getNumberOfElements();
            if (count != Long.parseLong(args[1]) || !args[2].equals("mapped") || !args[3].equals("-")
                    || source.getDictionary().getNsubjects() != Long.parseLong(args[4]))
                throw new IllegalArgumentException("unexpected source");
            HdtIndex.load(source, Path.of(args[5]));
            var engine = new HdtPairs(HdtVariant.checkedView(source, args));
            out.println("ready " + count);
            out.flush();
            for (String text; (text = input.readLine()) != null;) engine.reply(text, out);
        }
    }
}
