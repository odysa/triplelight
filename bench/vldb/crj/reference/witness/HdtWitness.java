import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Base64;
import java.util.BitSet;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.function.IntConsumer;

import org.apache.jena.graph.Node;
import org.apache.jena.query.QueryFactory;
import org.apache.jena.query.Syntax;
import org.apache.jena.sparql.core.TriplePath;
import org.apache.jena.sparql.path.P_Link;
import org.apache.jena.sparql.path.P_OneOrMore1;
import org.apache.jena.sparql.path.P_Seq;
import org.apache.jena.sparql.path.P_ZeroOrMore1;
import org.apache.jena.sparql.syntax.ElementGroup;
import org.apache.jena.sparql.syntax.ElementPathBlock;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;
import org.rdfhdt.hdtjena.NodeDictionary;

import static org.rdfhdt.hdt.enums.TripleComponentRole.*;

/** Enumerate one original SELECT occurrence per hidden intermediate and ordinary assignment.
 * No candidate-engine inputs, cardinalities, path rewrites or threshold answers. */
public final class HdtWitness {
    private static final int ROWS = 100_000, BYTES = 32 << 20, LIVE = 1 << 26;
    private static final long NANOS = 60_000_000_000L;

    private record Edge(String subject, String predicate, String object, int column) {}

    private record Query(List<Edge> edges, String p, boolean star, String q, boolean plus, String end, int width) {
        private static void check(boolean valid) {
            if (!valid) throw new IllegalArgumentException("outside registered path fragment");
        }

        private static boolean root(Node n) {
            return n.isVariable() && n.getName().equals("x1");
        }

        static Query parse(String text) {
            var query = QueryFactory.create(text, Syntax.syntaxSPARQL_11);
            check(query.isSelectType() && query.isQueryResultStar() && !query.isDistinct() && !query.isReduced()
                    && !query.hasLimit() && !query.hasOffset() && !query.hasOrderBy() && !query.hasDatasetDescription()
                    && !query.hasGroupBy() && !query.hasHaving() && !query.hasAggregators() && !query.hasValues());
            if (!(query.getQueryPattern() instanceof ElementGroup group) || group.getElements().size() != 1
                    || !(group.getElements().get(0) instanceof ElementPathBlock block))
                throw new IllegalArgumentException("expected a single path block");
            var atoms = new ArrayList<TriplePath>();
            block.patternElts().forEachRemaining(atoms::add);
            check(atoms.size() >= 2 && atoms.size() <= 4 && root(atoms.get(0).getSubject()));
            var path = atoms.remove(atoms.size() - 1);
            check(root(path.getSubject()) && path.getObject().isURI());
            if (!(path.getPath() instanceof P_Seq seq)) throw new IllegalArgumentException("expected sequence");
            var first = seq.getLeft();
            var second = seq.getRight();
            boolean star = first instanceof P_ZeroOrMore1;
            boolean plus = second instanceof P_OneOrMore1;
            if (star) first = ((P_ZeroOrMore1)first).getSubPath();
            if (plus) second = ((P_OneOrMore1)second).getSubPath();
            else if (second instanceof P_ZeroOrMore1 suffix) second = suffix.getSubPath();
            else throw new IllegalArgumentException("expected final closure");
            if (!(first instanceof P_Link p) || !(second instanceof P_Link q) || (star && plus))
                throw new IllegalArgumentException("expected two forward links");

            var edges = new ArrayList<Edge>();
            int width = 1;
            for (var atom : atoms) {
                var s = atom.getSubject();
                var o = atom.getObject();
                check(atom.isTriple() && atom.getPredicate().isURI() && (s.isURI() || root(s)));
                check(o.isURI() || (o.isVariable() && o.getName().equals("x" + (width + 1))));
                edges.add(new Edge(s.isURI() ? s.getURI() : null, atom.getPredicate().getURI(),
                        o.isURI() ? o.getURI() : null, o.isURI() ? -1 : width++));
            }
            check(query.getResultVars().size() == width);
            for (int i = 1; i <= width; i++) check(query.getResultVars().contains("x" + i));
            // Test fixed objects before expanding any projected branch.
            edges.sort(Comparator.comparingInt(e -> e.object() == null ? 1 : 0));
            return new Query(edges, p.getNode().getURI(), star, q.getNode().getURI(), plus,
                             path.getObject().getURI(), width);
        }

        String shape() {
            return (star ? "double" : plus ? "positive" : "star") + "/" + width + "/" + edges.size()
                    + "/" + edges.stream().filter(e -> e.subject() != null).count();
        }
    }

    private final VolumeMeter meter = new VolumeMeter();
    private final VolumeGraph graph;
    private final Closure suffix, prefix;
    private final NodeDictionary dictionary;
    private final int subjects;

    private HdtWitness(HDT mapped) {
        graph = new VolumeGraph(mapped, meter);
        suffix = new Closure();
        prefix = new Closure();
        dictionary = new NodeDictionary(mapped.getDictionary());
        subjects = Math.toIntExact(mapped.getDictionary().getNsubjects());
    }

    private VolumeGraph.Link link(String iri, boolean reverse) {
        var step = new PathBlock.Step(iri, reverse);
        return graph.route(new PathBlock.Route(PathBlock.Operation.DIRECT, List.of(step))).links()[0];
    }

    /** A queue holds distinct endpoints for just one closure. In a composition,
     * the prefix starts fresh at every intermediate, even if roots overlap. */
    private final class Closure {
        // Each prefix walk can touch just a few high dictionary IDs. Reset
        // only those marks, without rescanning the unused dictionary range.
        private final long[] seen = new long[(graph.limit() >>> 6) + 1];
        private int[] queue = new int[256];
        private int size;
        private boolean cycle;

        private void add(int value, int outer) {
            int word = value >>> 6;
            long bit = 1L << (value & 63);
            if ((seen[word] & bit) != 0) return;
            if (size + outer >= LIVE) throw new VolumeMeter.Refused("frontier");
            if (size == queue.length) queue = Arrays.copyOf(queue, size * 2);
            seen[word] |= bit;
            queue[size++] = value;
            meter.discover(size + outer);
        }

        void walk(VolumeGraph.Link edge, int seed, boolean identity, int outer, IntConsumer emit) {
            cycle = false;
            meter.traverse();
            try {
                add(seed, outer);
                for (int i = 0; i < size; i++) {
                    graph.scan(edge, queue[i], 0, (from, to) -> {
                        if (to == seed) cycle = true;
                        add(to, outer);
                        return 0;
                    });
                }
                for (int i = identity || cycle ? 0 : 1; i < size; i++) emit.accept(queue[i]);
            } finally {
                while (size > 0) {
                    int value = queue[--size];
                    seen[value >>> 6] &= ~(1L << (value & 63));
                }
            }
        }
    }

    private static String token(String value) {
        return Base64.getEncoder().encodeToString(value.getBytes(StandardCharsets.UTF_8));
    }

    private String term(int id) {
        if (!graph.active(id)) throw new IllegalStateException("inactive projection");
        var node = id <= subjects ? dictionary.getNode(id, SUBJECT) : dictionary.getNode(id - subjects, OBJECT);
        if (node.isURI()) return "U," + token(node.getURI());
        if (node.isBlank()) return "B," + token(node.getBlankNodeLabel());
        if (!node.isLiteral()) throw new IllegalStateException("unknown output term");
        var type = node.getLiteralDatatypeURI();
        return "L," + token(node.getLiteralLexicalForm()) + "," + token(node.getLiteralLanguage())
                + "," + token(type == null ? "" : type);
    }

    private record Test(int fixed, VolumeGraph.Link predicate, int target, int column) {}

    private final class Bag {
        final StringBuilder wire = new StringBuilder();
        final HashMap<Integer, String> terms = new HashMap<>();
        final Test[] tests;
        final int[] row;
        final BitSet support;
        int rows;

        Bag(Query query) {
            row = new int[query.width()];
            tests = query.edges().stream().map(e -> new Test(e.subject() == null ? 0 : graph.endpoint(e.subject()),
                    link(e.predicate(), false), e.object() == null ? 0 : graph.endpoint(e.object()),
                    e.column())).toArray(Test[]::new);
            // A complete scan of a lone projected predicate yields a necessary
            // subject filter. It never contributes a row or a multiplicity.
            if (tests.length == 1 && tests[0].fixed() == 0 && tests[0].target() == 0) {
                support = new BitSet();
                graph.scan(tests[0].predicate(), 0, 0, (x, y) -> {
                    support.set(x);
                    return 0;
                });
            } else support = null;
        }

        void emit() {
            if (++rows > ROWS) throw new VolumeMeter.Refused("rows");
            meter.check();
            for (int i = 0; i < row.length; i++) {
                if (i > 0) wire.append(' ');
                wire.append(terms.computeIfAbsent(row[i], HdtWitness.this::term));
            }
            wire.append('\n');
            if (wire.length() > BYTES) throw new VolumeMeter.Refused("bytes");
        }

        void expand(int at) {
            if (at == tests.length) {
                emit();
                return;
            }
            var t = tests[at];
            int subject = t.fixed() == 0 ? row[0] : t.fixed();
            graph.scan(t.predicate(), subject, t.target(), (s, value) -> {
                if (t.column() >= 0) row[t.column()] = value;
                expand(at + 1);
                return 0;
            });
        }

        void root(int x) {
            if (support != null && !support.get(x)) return;
            row[0] = x;
            expand(0);
        }

        byte[] execute(Query query) {
            var p = link(query.p(), true);
            var q = link(query.q(), true);
            suffix.walk(q, graph.endpoint(query.end()), !query.plus(), 0, h -> {
                if (query.star()) prefix.walk(p, h, graph.active(h), suffix.size, this::root);
                else graph.scan(p, h, 0, (from, x) -> {
                    root(x);
                    return 0;
                });
            });
            return rows == 0 ? new byte[]{'\n'} : wire.toString().getBytes(StandardCharsets.US_ASCII);
        }
    }

    private void reply(String text, PrintStream out) {
        long start = System.nanoTime();
        meter.begin(NANOS);
        String status = "ok";
        byte[] body = null;
        int rows = 0;
        try {
            var query = Query.parse(text);
            var bag = new Bag(query);
            body = bag.execute(query);
            rows = bag.rows;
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
        out.println(status + " " + elapsed + " " + (ok ? rows : 0) + " " + (ok ? body.length : 0));
        if (ok) out.write(body, 0, body.length);
        out.flush();
    }

    static void serve(HDT mapped, BufferedReader input, PrintStream out) throws Exception {
        var engine = new HdtWitness(mapped);
        out.println("ready " + mapped.getTriples().getNumberOfElements());
        out.flush();
        for (String text; (text = input.readLine()) != null;) engine.reply(text, out);
    }

    public static void main(String[] args) throws Exception {
        Locale.setDefault(Locale.ROOT);
        var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        var out = System.out;
        System.setOut(new PrintStream(OutputStream.nullOutputStream()));
        if (args.length == 0) {
            for (String text; (text = input.readLine()) != null;) out.println(Query.parse(text).shape());
            return;
        }
        try (var source = HDTManager.mapHDT(Path.of(args[0]))) {
            if (source.getTriples().getNumberOfElements() != Long.parseLong(args[1])
                    || !args[2].equals("mapped") || !args[3].equals("-")
                    || source.getDictionary().getNsubjects() != Long.parseLong(args[4]))
                throw new IllegalArgumentException("unexpected source");
            HdtIndex.load(source, Path.of(args[5]));
            serve(HdtVariant.checkedView(source, args), input, out);
        }
    }
}
