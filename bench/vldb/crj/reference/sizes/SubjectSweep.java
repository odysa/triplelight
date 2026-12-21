import java.math.BigInteger;
import java.util.ArrayList;
import java.util.BitSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.apache.jena.graph.Node;
import org.apache.jena.graph.Triple;
import org.rdfhdt.hdt.dictionary.Dictionary;
import org.rdfhdt.hdt.enums.TripleComponentRole;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.triples.TripleID;

import static java.lang.Math.toIntExact;
import static org.rdfhdt.hdt.enums.TripleComponentRole.*;

/** Verify subject-local products by one ordered scan of all numeric HDT triples.
 * Counts are per RDF solution, including every mapping of independent leaves. */
final class SubjectSweep {
    private static final int MISSING = -1, SELF = -2;
    private final Dictionary dict;
    private final Map<Filter, Integer> slots = new LinkedHashMap<>();
    private final List<Leg> legs = new ArrayList<>();

    SubjectSweep(Dictionary dict) { this.dict = dict; }

    static int id(Dictionary d, Node term, TripleComponentRole role) {
        if (term.isVariable()) return 0;
        String key = term.getURI();
        long value = d.stringToId(key, role);
        if (value <= 0) return MISSING;
        if (!key.contentEquals(d.idToString(value, role)))
            throw new IllegalArgumentException("dictionary round trip");
        return toIntExact(value);
    }

    private record Filter(int predicate, int object) {}

    private int slot(Triple t) {
        int p = id(dict, t.getPredicate(), PREDICATE);
        int o = t.getObject().isVariable() && t.getSubject().equals(t.getObject())
                ? SELF : id(dict, t.getObject(), OBJECT);
        if (p == MISSING || o == MISSING) return 0;
        return slots.computeIfAbsent(new Filter(p, o), k -> slots.size() + 1);
    }

    // Put one selective requirement first. When its counter remains
    // zero we can skip evaluation of the entire product for this row.
    private int[] terms(List<Triple> atoms) {
        int[] ids = new int[atoms.size()];
        for (int i = 0; i < ids.length; i++) {
            Triple t = atoms.get(i);
            ids[i] = slot(t);
            if (t.getObject().isURI() || t.getObject().equals(t.getSubject())) {
                int tmp = ids[0];
                ids[0] = ids[i];
                ids[i] = tmp;
            }
        }
        return ids;
    }

    static final class Leg {
        final int subject;
        final int[] required;
        final int[][] optional;
        private long sum;
        private BigInteger extra = BigInteger.ZERO;

        Leg(int subject, int[] required, int[][] optional) {
            this.subject = subject;
            this.required = required;
            this.optional = optional;
        }

        private static long product(int[] ids, long[] counts) {
            long n = 1;
            for (int id : ids) n = Math.multiplyExact(n, counts[id]);
            return n;
        }

        private static BigInteger exact(int[] ids, long[] counts) {
            BigInteger n = BigInteger.ONE;
            for (int id : ids) n = n.multiply(BigInteger.valueOf(counts[id]));
            return n;
        }

        void add(int s, long[] counts) {
            if (subject != 0 && subject != s) return;
            try {
                long weight = product(required, counts);
                if (weight == 0) return;
                for (int[] arm : optional)
                    weight = Math.multiplyExact(weight, Math.max(1, product(arm, counts)));
                sum = Math.addExact(sum, weight);
            } catch (ArithmeticException overflow) {
                BigInteger weight = exact(required, counts);
                for (int[] arm : optional)
                    weight = weight.multiply(exact(arm, counts).max(BigInteger.ONE));
                extra = extra.add(weight);
            }
        }

        BigInteger total() { return BigInteger.valueOf(sum).add(extra); }
    }

    List<Leg> register(List<SizeShape.Star> stars) {
        var query = new ArrayList<Leg>();
        for (var star : stars) {
            int subject = id(dict, star.center(), SUBJECT);
            int[][] arms = star.arms().stream().map(this::terms).toArray(int[][]::new);
            var leg = new Leg(subject, terms(star.required()), arms);
            query.add(leg);
            legs.add(leg);
        }
        return List.copyOf(query);
    }

    static BigInteger result(List<Leg> query) {
        BigInteger answer = BigInteger.ONE;
        for (Leg leg : query) answer = answer.multiply(leg.total());
        return answer;
    }

    // Only selected objects enter these tiny per-predicate tables.
    // Empty keys are safe because all real dictionary IDs are positive.
    private static final class Bucket {
        int any, diagonal, fixed;
        int[] keys, values;

        void prepare() {
            if (fixed == 0) return;
            int length = Integer.highestOneBit(Math.multiplyExact(fixed, 2) - 1) << 1;
            keys = new int[length];
            values = new int[length];
        }

        private int find(int object) {
            int hash = object * 0x9e3779b9;
            int i = (hash ^ (hash >>> 16)) & (keys.length - 1);
            while (keys[i] != 0 && keys[i] != object) i = (i + 1) & (keys.length - 1);
            return i;
        }

        void put(int object, int slot) {
            if (object == 0) any = slot;
            else if (object == SELF) diagonal = slot;
            else {
                int i = find(object);
                keys[i] = object;
                values[i] = slot;
            }
        }

        void count(Row row, int o, boolean self) {
            if (any > 0) row.bump(any);
            if (diagonal > 0 && self) row.bump(diagonal);
            if (fixed > 0) {
                int id = values[find(o)];
                if (id > 0) row.bump(id);
            }
        }
    }

    private static final class Row {
        final long[] counts;
        final int[] active;
        final Leg[][] tasks;
        int used;

        Row(int capacity, List<Leg> legs) {
            counts = new long[capacity];
            active = new int[capacity];
            tasks = new Leg[capacity][];
            int[] sizes = new int[capacity];
            for (Leg leg : legs) sizes[leg.required[0]]++;
            for (int i = 0; i < sizes.length; i++) tasks[i] = new Leg[sizes[i]];
            for (Leg leg : legs) {
                int key = leg.required[0];
                tasks[key][--sizes[key]] = leg;
            }
        }

        void bump(int slot) {
            if (counts[slot]++ == 0) active[used++] = slot;
        }

        void finish(int subject) {
            for (int i = 0; i < used; i++)
                for (Leg task : tasks[active[i]]) task.add(subject, counts);
            while (used > 0) counts[active[--used]] = 0;
        }
    }

    private Bucket[] prepare(int predicates) {
        Bucket[] buckets = new Bucket[predicates + 1];
        for (var key : slots.keySet()) {
            int p = key.predicate;
            if (buckets[p] == null) buckets[p] = new Bucket();
            if (key.object > 0) buckets[p].fixed++;
        }
        for (var bucket : buckets) if (bucket != null) bucket.prepare();
        slots.forEach((k, i) -> buckets[k.predicate].put(k.object, i));
        return buckets;
    }

    void verify(HDT graph) {
        int subjects = toIntExact(dict.getNsubjects());
        int objects = toIntExact(dict.getNobjects());
        int predicates = toIntExact(dict.getNpredicates());
        int shared = toIntExact(dict.getNshared());
        var buckets = prepare(predicates);
        var row = new Row(slots.size() + 1, legs);
        var activeObjects = new BitSet(objects + 1);
        var activePredicates = new BitSet(predicates + 1);
        long triples = 0;
        int last = 0, priorP = 0, priorO = 0;
        var it = graph.getTriples().search(new TripleID(0, 0, 0));
        while (it.hasNext()) {
            var triple = it.next();
            int s = toIntExact(triple.getSubject()), p = toIntExact(triple.getPredicate());
            int o = toIntExact(triple.getObject());
            if (s != last) {
                if (s != last + 1) throw new IllegalStateException("SPO subject gap");
                row.finish(last);
                last = s;
                priorP = 0;
            }
            if (s < 1 || p < 1 || p > predicates || o < 1 || o > objects
                    || p < priorP || (p == priorP && o <= priorO))
                throw new IllegalStateException("non-strict numeric SPO order");
            priorP = p;
            priorO = o;
            activeObjects.set(o);
            activePredicates.set(p);
            boolean self = s <= shared && s == o;
            if (buckets[0] != null) buckets[0].count(row, o, self);
            if (buckets[p] != null) buckets[p].count(row, o, self);
            if (++triples % 100_000_000 == 0) System.err.println("verified SPO rows " + triples);
        }
        row.finish(last);
        if (last != subjects || activeObjects.cardinality() != objects
                || activePredicates.cardinality() != predicates || triples != graph.getTriples().getNumberOfElements())
            throw new IllegalStateException("incomplete active graph");
        System.out.printf("H %d %d %d %d %d %d %d%n", triples, subjects, predicates, objects, shared,
                          slots.size(), legs.size());
    }
}
