import java.math.BigInteger;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.StringJoiner;
import java.util.function.IntConsumer;
import org.apache.jena.graph.Triple;
import org.rdfhdt.hdt.dictionary.Dictionary;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.triples.TripleID;

import static java.lang.Math.incrementExact;
import static java.lang.Math.toIntExact;
import static java.math.BigInteger.ONE;
import static java.math.BigInteger.ZERO;
import static org.rdfhdt.hdt.enums.TripleComponentRole.*;

/** Independent numeric HDT scan. Object-only IDs can never reappear as subjects. */
final class BranchScan {
    private final HDT graph;
    private final Dictionary dict;
    private final int subjects, objects, shared;
    private final VolumeMeter meter;
    private final Map<String, Posting> columns = new LinkedHashMap<>();

    private static final int ROOTS = 1 << 21;
    private static final int CHILDREN = 1 << 21;

    BranchScan(HDT graph, VolumeMeter meter) {
        this.graph = graph;
        this.meter = meter;
        this.dict = graph.getDictionary();
        this.subjects = toIntExact(dict.getNsubjects());
        this.objects = toIntExact(dict.getNobjects());
        this.shared = toIntExact(dict.getNshared());
        if (shared < 0 || shared > Math.min(subjects, objects)) throw new IllegalStateException("bad dictionary");
    }

    private final class Posting {
        private final int predicate;
        private long requests, visits, total = -1;

        Posting(int predicate) {
            if (predicate == 0 || predicate > dict.getNpredicates())
                throw new IllegalStateException("bad predicate");
            this.predicate = predicate;
        }

        long scan(int s, int o, IntConsumer root, IntConsumer child) {
            requests = incrementExact(requests);
            if (predicate < 0 || o < 0) return 0;
            if (s < 0 || s > subjects || o > objects) throw new IllegalStateException("invalid prefix");
            meter.search();
            var it = graph.getTriples().search(new TripleID(s, predicate, o));
            long size = 0;
            while (it.hasNext()) {
                meter.visit();
                visits = incrementExact(visits);
                var t = it.next();
                int u = toIntExact(t.getSubject()), v = toIntExact(t.getObject());
                if (u < 1 || v < 1 || u > subjects || v > objects || t.getPredicate() != predicate
                        || (s > 0 && s != u) || (o > 0 && o != v)) throw new IllegalStateException("wrong edge");
                if (root != null) root.accept(u);
                if (child != null) child.accept(v);
                size = incrementExact(size);
            }
            return size;
        }

        long global() {
            if (total < 0) total = scan(0, 0, null, null);
            return total;
        }
    }

    private Posting bind(Triple atom) {
        return columns.computeIfAbsent(atom.getPredicate().getURI(),
                key -> new Posting(SubjectSweep.id(dict, atom.getPredicate(), PREDICATE)));
    }

    String work() {
        var text = new StringJoiner(",");
        for (var p : columns.values()) text.add(p.requests + ":" + p.visits);
        return text.length() == 0 ? "-" : text.toString();
    }

    private static final class Buffer {
        private int[] ids = new int[8];
        private int length;

        void add(int id, int cap, String reason) {
            if (length == cap) throw new VolumeMeter.Refused(reason);
            if (length == ids.length) ids = Arrays.copyOf(ids, Math.min(cap, 2 * length));
            ids[length++] = id;
        }
    }

    private static String numbers(BigInteger[] fields) {
        var text = new StringJoiner(",");
        for (var f : fields) text.add(f.toString());
        return text.toString();
    }

    String count(BranchShape shape) {
        int n = shape.paths().size();
        var primary = bind(shape.mandatory());
        int required = SubjectSweep.id(dict, shape.mandatory().getObject(), OBJECT);
        var extra = shape.leaves().stream().map(this::bind).toList();
        var first = shape.paths().stream().map(p -> bind(p.edge())).toList();
        var last = shape.paths().stream().map(p -> bind(p.continuation())).toList();
        var roots = new Buffer();
        primary.scan(0, required, id -> roots.add(id, ROOTS, "roots"), null);
        Arrays.sort(roots.ids, 0, roots.length);
        var children = new Buffer();
        var tails = new BigInteger[n];
        for (int i = 0; i < n; i++) tails[i] = BigInteger.valueOf(last.get(i).global());
        var projected = new BigInteger[1 << n];
        var coefficients = new BigInteger[1 << n];
        Arrays.fill(projected, ZERO);
        Arrays.fill(coefficients, ZERO);
        int index = 0;
        BigInteger result = ZERO;
        while (index < roots.length) {
            meter.check();
            int start = index, x = roots.ids[index++];
            while (index < roots.length && roots.ids[index] == x) index++;
            BigInteger weight = BigInteger.valueOf(index - start);
            for (var p : extra) {
                long k = p.scan(x, 0, null, null);
                weight = weight.multiply(BigInteger.valueOf(Math.max(1L, k)));
            }
            int mask = 0;
            BigInteger a = weight, b = weight, full = weight;
            for (int i = 0; i < n; i++) {
                children.length = 0;
                first.get(i).scan(x, 0, null, id -> children.add(id, CHILDREN, "children"));
                if (children.length == 0) {
                    full = full.multiply(tails[i].max(ONE));
                    continue;
                }
                mask |= 1 << i;
                BigInteger ways = ZERO;
                for (int j = 0; j < children.length; j++) {
                    if ((j & 4095) == 0) meter.check();
                    int y = children.ids[j];
                    long degree = y > shared ? 0 : last.get(i).scan(y, 0, null, null);
                    ways = ways.add(BigInteger.valueOf(Math.max(1L, degree)));
                }
                full = full.multiply(ways);
                a = a.multiply(BigInteger.valueOf(children.length));
                b = b.multiply(ways);
            }
            result = result.add(full);
            projected[mask] = projected[mask].add(a);
            coefficients[mask] = coefficients[mask].add(b);
        }
        meter.check();
        return result + " " + numbers(tails) + " " + numbers(projected) + " " + numbers(coefficients);
    }
}
