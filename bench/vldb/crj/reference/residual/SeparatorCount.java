import java.math.BigInteger;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.triples.TripleID;

import static java.lang.Long.bitCount;
import static java.lang.Long.numberOfTrailingZeros;
import static java.math.BigInteger.ONE;
import static java.math.BigInteger.ZERO;

/** Each completed cache entry certifies all live arguments for one compiled
 * residual. Partially explored states never return an answer. */
final class SeparatorCount {
    private static final long MAX_SEARCHES = 20_000_000, MAX_VISITS = 150_000_000, MAX_CALLS = 200_000_000;
    private static final int NORMAL_SLOTS = 1 << 16;
    private final HDT graph;
    private final long subjects, objects, shared, deadline;
    private final SeparatorPlan compiler;

    private long[] bindings;
    private BigInteger[] closed;
    private final int[] owner;
    private final long[] left, right;
    private final BigInteger[] cached;

    private long searches, visits, calls, hits, folded, fallbacks, products;

    private static final class Limited extends RuntimeException {
        Limited(String message) { super(message); }
    }

    SeparatorCount(HDT graph, long deadline, boolean split, boolean collide) {
        int slots = collide ? 1 : NORMAL_SLOTS;
        owner = new int[slots];
        left = new long[slots];
        right = new long[slots];
        cached = new BigInteger[slots];
        this.graph = graph;
        this.deadline = deadline;
        compiler = new SeparatorPlan(graph, split);
        subjects = graph.getDictionary().getNsubjects();
        objects = graph.getDictionary().getNobjects();
        shared = graph.getDictionary().getNshared();
        Math.addExact(subjects, objects);
    }

    private void check() {
        if (System.nanoTime() - deadline >= 0) throw new Limited("timeout");
        if (searches + compiler.estimates() > MAX_SEARCHES || visits > MAX_VISITS || calls > MAX_CALLS)
            throw new Limited("work");
    }

    private int slot(int id, long l, long r) {
        long hash = (l ^ Long.rotateLeft(r, 19) ^ Long.rotateLeft(id, 33)) * 0x9e3779b97f4a7c15L;
        return (int)(hash ^ (hash >>> 32)) & (owner.length - 1);
    }

    private BigInteger count(SeparatorPlan.Step step) {
        if (++calls > MAX_CALLS || (calls & 8191) == 0) check();
        if (step.op() == SeparatorPlan.Op.END) return ONE;
        long live = step.bound();
        int id = step.id();
        if (live == 0) {
            if (closed[id] == null) closed[id] = evaluate(step);
            else hits++;
            return closed[id];
        }
        if (bitCount(live) > 2) return evaluate(step);
        long a = bindings[numberOfTrailingZeros(live)];
        long b = bitCount(live) == 2 ? bindings[numberOfTrailingZeros(live & (live - 1))] : 0;
        int index = slot(id, a, b);
        if (owner[index] == id && left[index] == a && right[index] == b) {
            hits++;
            return cached[index];
        }
        BigInteger n = evaluate(step);
        owner[index] = id;
        left[index] = a;
        right[index] = b;
        cached[index] = n;
        return n;
    }

    private BigInteger evaluate(SeparatorPlan.Step step) {
        switch (step.op()) {
            case PRODUCT:
                products++;
                var a = count(step.first());
                return a.signum() == 0 ? ZERO : a.multiply(count(step.second()));
            case OPTIONAL:
                // A successful right BGP always contributes at least one
                // extension through all later positive OPTIONAL groups.
                var total = count(step.first());
                if (total.signum() != 0) return total;
                fallbacks++;
                return count(step.second());
            case EXTEND:
                return extend(step.atom(), step.first());
            default:
                throw new IllegalStateException("unknown operation");
        }
    }

    private BigInteger extend(SeparatorPlan.Atom atom, SeparatorPlan.Step suffix) {
        var x = atom.left();
        var y = atom.right();
        long s = x.resolve(bindings), o = y.resolve(bindings);
        if (atom.predicate() <= 0 || s < 0 || o < 0 || s > subjects) return ZERO;
        if (y.index() >= 0 && o > shared) {
            if (o <= subjects) return ZERO;
            o -= subjects;
        }
        if (++searches + compiler.estimates() > MAX_SEARCHES || (searches & 1023) == 0) check();
        var matches = graph.getTriples().search(new TripleID(s, atom.predicate(), o));
        boolean bindLeft = s == 0 && (x.variable() & suffix.bound()) != 0;
        boolean bindRight = o == 0 && (y.variable() & suffix.bound()) != 0;
        BigInteger result = ZERO;
        long multiplicity = 0;
        while (matches.hasNext()) {
            if (++visits > MAX_VISITS || (visits & 4095) == 0) check();
            var hit = matches.next();
            long a = hit.getSubject(), b = hit.getObject();
            if (hit.getPredicate() != atom.predicate() || a <= 0 || a > subjects || b <= 0 || b > objects
                    || (s != 0 && a != s) || (o != 0 && b != o))
                throw new IllegalStateException("wrong numeric search");
            long global = b <= shared ? b : subjects + b;
            if (x.index() >= 0 && x.index() == y.index() && a != global) continue;
            if (!bindLeft && !bindRight) {
                multiplicity++;
                continue;
            }
            if (bindLeft) bindings[x.index()] = a;
            if (bindRight) bindings[y.index()] = global;
            result = result.add(count(suffix));
            if (bindLeft) bindings[x.index()] = 0;
            if (bindRight) bindings[y.index()] = 0;
        }
        if (multiplicity == 0) return result;
        folded += multiplicity;
        return BigInteger.valueOf(multiplicity).multiply(count(suffix));
    }

    String run(String text) {
        String value;
        try {
            var root = compiler.compile(SizeShape.parse(text));
            bindings = new long[compiler.bindings()];
            closed = new BigInteger[compiler.size() + 1];
            BigInteger n = count(root);
            check();
            value = "count " + n;
        } catch (SizeShape.Unsupported | Limited ex) {
            value = ex.getMessage() + " -";
        }
        return value + " " + compiler.size() + " " + compiler.products() + " "
                + (searches + compiler.estimates()) + " " + visits + " " + calls + " "
                + hits + " " + folded + " " + fallbacks + " " + products;
    }
}
