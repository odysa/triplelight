import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.*;
import org.apache.jena.graph.Node;
import org.apache.jena.query.QueryFactory;
import org.apache.jena.query.Syntax;
import org.apache.jena.sparql.core.TriplePath;
import org.apache.jena.sparql.path.*;
import org.apache.jena.sparql.syntax.*;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;
import org.rdfhdt.hdt.triples.TripleID;

import static org.rdfhdt.hdt.enums.TripleComponentRole.PREDICATE;
import static java.lang.Math.addExact;
import static java.lang.Math.multiplyExact;
import static java.lang.Math.toIntExact;

/** Independent cardinalities for two algebra shapes. Validate the syntax
 * before counting on the SPO stream of the separate HDT artifact. */
public final class HdtPathCounts {
    private static List<TriplePath> block(String text, int expected) {
        var q = QueryFactory.create(text, Syntax.syntaxSPARQL_11);
        if (!q.isSelectType() || !q.isQueryResultStar() || q.isDistinct() || q.isReduced()
                || q.hasLimit() || q.hasOffset() || q.hasOrderBy() || q.hasDatasetDescription()
                || q.hasGroupBy() || q.hasHaving() || q.hasAggregators() || q.hasValues()
                || !(q.getQueryPattern() instanceof ElementGroup g) || g.getElements().size() != 1
                || !(g.getElements().get(0) instanceof ElementPathBlock paths))
            throw new IllegalArgumentException("expected a single SELECT * block");
        var ts = new ArrayList<TriplePath>();
        paths.patternElts().forEachRemaining(ts::add);
        if (ts.size() != expected) throw new IllegalArgumentException("unexpected number of paths");
        return ts;
    }

    private static Node star(org.apache.jena.sparql.path.Path p) {
        if (!(p instanceof P_ZeroOrMore1 closure) || !(closure.getSubPath() instanceof P_Link link))
            throw new IllegalArgumentException("expected a star on a forward predicate");
        return link.getNode();
    }

    private record Shape(Node left, Node right, Node extra, Node type, Node ancestor) {
        static Shape parse(String a, String b) {
            var single = block(a, 1).get(0);
            if (!single.getSubject().isVariable() || !single.getSubject().equals(single.getObject())
                    || !(single.getPath() instanceof P_Seq loop))
                throw new IllegalArgumentException("expected a closed sequence");
            var ts = block(b, 4);
            var extra = ts.get(0);
            var type = ts.get(1);
            var repeated = ts.get(2);
            if (!extra.isTriple() || !type.isTriple() || !ts.get(3).equals(repeated)
                    || !(repeated.getPath() instanceof P_Seq seq) || !(seq.getLeft() instanceof P_Link link)
                    || !link.getNode().equals(type.getPredicate())
                    || ts.stream().anyMatch(t -> !t.getSubject().equals(extra.getSubject())))
                throw new IllegalArgumentException("expected two direct links and a duplicated path");
            for (Node v : Set.of(extra.getSubject(), extra.getObject(), type.getObject(), repeated.getObject()))
                if (!v.isVariable()) throw new IllegalArgumentException("expected four distinct variables");
            var shape = new Shape(star(loop.getLeft()), star(loop.getRight()), extra.getPredicate(),
                    type.getPredicate(), star(seq.getRight()));
            for (Node p : Set.of(shape.left, shape.right, shape.extra, shape.type, shape.ancestor))
                if (!p.isURI()) throw new IllegalArgumentException("expected five distinct predicates");
            return shape;
        }
    }

    // Compact adjacency rows, appended by strictly increasing subject.
    private static final class Ints {
        int n;
        int[] a = new int[16];
        void append(int x) {
            if (n == a.length) a = Arrays.copyOf(a, multiplyExact(n, 2));
            a[n++] = x;
        }
    }

    private static final class Edges {
        final Ints sources = new Ints(), starts = new Ints(), targets = new Ints();
        void edge(int x, int y) {
            if (sources.n == 0 || sources.a[sources.n - 1] != x) {
                sources.append(x);
                starts.append(targets.n);
            }
            targets.append(y);
        }
        int end(int i) {
            return i + 1 == sources.n ? targets.n : starts.a[i + 1];
        }
        // Distinct reached terms, including the start exactly once.
        int[] closure(int x) {
            int row = Arrays.binarySearch(sources.a, 0, sources.n, x);
            if (row < 0) return new int[]{x};
            var seen = new HashSet<Integer>();
            var queue = new Ints();
            seen.add(x);
            queue.append(x);
            for (int i = 0; i < queue.n; i++) {
                int s = i == 0 ? row : Arrays.binarySearch(sources.a, 0, sources.n, queue.a[i]);
                if (s < 0) continue;
                for (int j = starts.a[s]; j < end(s); j++) {
                    int y = targets.a[j];
                    if (seen.add(y)) queue.append(y);
                }
            }
            return Arrays.copyOf(queue.a, queue.n);
        }
    }

    private static final class Memo {
        final Edges edges;
        final Map<Integer, int[]> rows = new HashMap<>();
        int retained;
        Memo(Edges edges) { this.edges = edges; }
        int[] get(int root) {
            int[] known = rows.get(root);
            if (known != null) return known;
            int[] values = edges.closure(root);
            if (rows.size() >= 65536 || retained + values.length > 2000000) {
                rows.clear();
                retained = 0;
            }
            if (values.length <= 2000000) {
                retained += values.length;
                rows.put(root, values);
            }
            return values;
        }
    }

    // Both stars on a closed sequence allow the identity witness for
    // every term in the active graph. Count each nonidentity middle once.
    private static long extraPairs(Edges left, Edges right) {
        var cache = new Memo(right);
        long total = 0;
        for (int i = 0; i < left.sources.n; i++) {
            int x = left.sources.a[i];
            for (int z : left.closure(x)) {
                if (x == z) continue;
                for (int y : cache.get(z)) {
                    if (x == y) {
                        total = addExact(total, 1);
                        break;
                    }
                }
            }
        }
        return total;
    }

    private static final class Fan {
        final Ints factors = new Ints(), roots = new Ints(), ends = new Ints();
        void admit(int m, Ints row) {
            if (m == 0 || row.n == 0) return;
            for (int i = 0; i < row.n; i++) roots.append(row.a[i]);
            factors.append(m);
            ends.append(roots.n);
        }

        // f(y) distinct choices for one private slot and f(y) for the
        // other. The visible direct type contributes a separate factor.
        long[] counts(Edges ancestor) {
            long direct = 0, total = 0;
            int start = 0;
            var cache = new Memo(ancestor);
            var histogram = new HashMap<Integer, Integer>();
            for (int i = 0; i < factors.n; i++) {
                int end = ends.a[i];
                long c = end - start;
                long weight = multiplyExact(c, factors.a[i]);
                direct = addExact(direct, multiplyExact(weight, c));
                long score = 0;
                if (c == 1) score = cache.get(roots.a[start]).length;
                else {
                    histogram.clear();
                    for (int j = start; j < end; j++) {
                        for (int y : cache.get(roots.a[j])) {
                            long count = histogram.merge(y, 1, Math::addExact);
                            score = addExact(score, 2 * count - 1);
                        }
                    }
                }
                total = addExact(total, multiplyExact(weight, score));
                start = end;
            }
            return new long[]{direct, total};
        }
    }

    private static long predicate(HDT hdt, Node p) {
        long id = hdt.getDictionary().stringToId(p.getURI(), PREDICATE);
        if (id <= 0) throw new IllegalArgumentException("missing predicate");
        return id;
    }

    private static void verify(HDT hdt, Shape shape) {
        var dict = hdt.getDictionary();
        long shared = dict.getNshared();
        long lp = predicate(hdt, shape.left), rp = predicate(hdt, shape.right);
        long extra = predicate(hdt, shape.extra), type = predicate(hdt, shape.type);
        long sup = predicate(hdt, shape.ancestor);
        var left = new Edges();
        var right = new Edges();
        var ancestor = new Edges();
        var fan = new Fan();
        int last = 0, m = 0;
        long triples = 0;
        var row = new Ints();
        var objects = new BitSet(toIntExact(dict.getNobjects() + 1));
        var it = hdt.getTriples().search(new TripleID(0, 0, 0));
        while (it.hasNext()) {
            var t = it.next();
            int x = toIntExact(t.getSubject()), y = toIntExact(t.getObject());
            long p = t.getPredicate();
            objects.set(y);
            triples++;
            if (triples == 1 || triples % 100_000_000 == 0) System.err.printf(Locale.ROOT,
                "SPO scan %d triples, %d admitted subjects, %d retained types, %d edges, %d MiB in use%n",
                triples, fan.factors.n, fan.roots.n, left.targets.n + right.targets.n + ancestor.targets.n,
                (Runtime.getRuntime().totalMemory() - Runtime.getRuntime().freeMemory()) >> 20);
            if (x != last) {
                if (x != last + 1) throw new IllegalStateException("SPO subject gap");
                fan.admit(m, row);
                last = x;
                row.n = 0;
                m = 0;
            }
            if (p == extra) m = addExact(m, 1);
            else if (p == type) row.append(y);
            // Only shared dictionary IDs can join across the two roles.
            // A final ancestor may be object-only, then its closure is identity.
            else if (x <= shared) {
                if (p == sup) ancestor.edge(x, y);
                else if (p == lp && y <= shared) left.edge(x, y);
                else if (p == rp && y <= shared) right.edge(x, y);
            }
        }
        fan.admit(m, row);
        if (last != dict.getNsubjects() || objects.get(0) || objects.cardinality() != dict.getNobjects()
                || objects.length() != dict.getNobjects() + 1 || triples != hdt.getTriples().getNumberOfElements())
            throw new IllegalStateException("active domain or graph size mismatch");
        long domain = last + dict.getNobjects() - shared;
        long nonidentity = extraPairs(left, right);
        long[] counts = fan.counts(ancestor);
        System.out.printf(Locale.ROOT,
                "{\"subjects\":%d,\"objects\":%d,\"shared\":%d,\"domain\":%d,\"nonidentity\":%d,"
                + "\"joint_subjects\":%d,\"direct_bound\":%d,\"fan_total\":%d}%n",
                last, dict.getNobjects(), shared, domain, nonidentity, fan.factors.n, counts[0], counts[1]);
    }

    public static void main(String[] args) throws Exception {
        var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        Shape shape = Shape.parse(input.readLine(), input.readLine());
        if (input.readLine() != null) throw new IllegalArgumentException("expected two queries");
        try (var base = HDTManager.mapHDT(Path.of(args[0]))) {
            if (base.getTriples().getNumberOfElements() != Long.parseLong(args[1])
                    || base.getDictionary().getNsubjects() != Long.parseLong(args[4]))
                throw new IllegalArgumentException("HDT count mismatch");
            if (args[2].equals("mapping")) {
                HdtIndex.load(base, Path.of(args[5]));
                HdtVariant.checkedView(base, args);
            } else if (args[2].equals("numeric")) {
                verify(base, shape);
            } else throw new IllegalArgumentException("unknown stage");
        }
    }
}
