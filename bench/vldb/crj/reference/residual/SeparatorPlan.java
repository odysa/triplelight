import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.apache.jena.graph.Node;
import org.apache.jena.graph.Triple;
import org.apache.jena.sparql.core.Var;
import org.rdfhdt.hdt.enums.TripleComponentRole;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.triples.TripleID;

import static java.lang.Long.bitCount;
import static java.lang.Long.lowestOneBit;
import static java.lang.Long.numberOfTrailingZeros;
import static org.rdfhdt.hdt.enums.TripleComponentRole.*;

/** Compile compatible residuals from variable presence alone. No observed
 * answer, HDT estimate or hash is a proof of a nonempty or empty relation. */
final class SeparatorPlan {
    private static final int MAX_WIDTH = 62, MAX_NODES = 8192;
    private final boolean separate;
    private final HDT graph;
    private final List<Atom> atoms = new ArrayList<>();
    private final List<Long> arms = new ArrayList<>();
    private final Map<Node, Integer> slots = new HashMap<>();
    private final Map<State, Step> dag = new HashMap<>();
    private long estimates;
    private int steps, products;

    int size() { return steps; }
    int products() { return products; }
    int bindings() { return slots.size(); }
    long estimates() { return estimates; }

    SeparatorPlan(HDT graph, boolean separate) {
        this.graph = graph;
        this.separate = separate;
    }

    record Term(int index, int constant) {
        long variable() { return index < 0 ? 0 : 1L << index; }
        long resolve(long[] current) { return index < 0 ? constant : current[index]; }
    }

    record Atom(Term left, int predicate, Term right, long estimate) {
        long names() { return left.variable() | right.variable(); }
        int priority(long bound) {
            long fresh = names() & ~bound;
            int score = (names() & bound) != 0 ? 4 : 0;
            return score - bitCount(left.variable() & fresh) - bitCount(right.variable() & fresh);
        }
    }

    private Term term(Node node, TripleComponentRole role) {
        if (!node.isVariable()) return new Term(-1, SubjectSweep.id(graph.getDictionary(), node, role));
        return new Term(slots.computeIfAbsent(node, k -> slots.size()), 0);
    }

    static void validate(SizeShape shape) {
        var names = new java.util.HashSet<Node>();
        int width = 0;
        var blocks = new ArrayList<>(shape.arms());
        blocks.add(shape.required());
        for (var block : blocks) for (Triple t : block) {
            if (!t.getPredicate().isURI()) throw new SizeShape.Unsupported("predicate_join");
            for (Node node : List.of(t.getSubject(), t.getObject())) {
                if (!node.isVariable()) continue;
                if (Var.isBlankNodeVar(node)) throw new SizeShape.Unsupported("blank_pattern");
                names.add(node);
            }
            if (++width > MAX_WIDTH || names.size() > MAX_WIDTH) throw new SizeShape.Unsupported("width");
        }
    }

    private long block(List<Triple> patterns) {
        long mask = 0;
        for (Triple t : patterns) {
            Term x = term(t.getSubject(), SUBJECT), y = term(t.getObject(), OBJECT);
            int p = SubjectSweep.id(graph.getDictionary(), t.getPredicate(), PREDICATE);
            long estimate = 0;
            if (p > 0 && x.constant >= 0 && y.constant >= 0) {
                estimates++;
                var probe = new TripleID(x.constant, p, y.constant);
                estimate = graph.getTriples().search(probe).estimatedNumResults();
                if (estimate < 0) estimate = Long.MAX_VALUE;
            }
            mask |= 1L << atoms.size();
            atoms.add(new Atom(x, p, y, estimate));
        }
        if (mask == 0) throw new SizeShape.Unsupported("empty_arm");
        return mask;
    }

    // Each trailing arm is indivisible until its own left join is entered.
    private record Task(long required, long optional) {}
    private record State(Task task, long bound) {}

    private long names(Task part) {
        long all = part.required, result = 0;
        for (long a = part.optional; a != 0; a &= a - 1) all |= arms.get(numberOfTrailingZeros(a));
        for (long i = all; i != 0; i &= i - 1) result |= atoms.get(numberOfTrailingZeros(i)).names();
        return result;
    }

    private Task component(Task task, long bound) {
        long r = lowestOneBit(task.required), a = r == 0 ? lowestOneBit(task.optional) : 0;
        while (true) {
            Task result = new Task(r, a);
            long open = names(result) & ~bound;
            for (long i = task.required ^ r; i != 0; i &= i - 1)
                if ((atoms.get(numberOfTrailingZeros(i)).names() & open) != 0) r |= lowestOneBit(i);
            for (long i = task.optional ^ a; i != 0; i &= i - 1)
                if ((names(new Task(arms.get(numberOfTrailingZeros(i)), 0)) & open) != 0) a |= lowestOneBit(i);
            if (r == result.required && a == result.optional) return result;
        }
    }

    private int choose(long required, long bound) {
        int choice = numberOfTrailingZeros(required);
        Atom best = atoms.get(choice);
        for (long i = required; i != 0; i &= i - 1) {
            int index = numberOfTrailingZeros(i);
            Atom next = atoms.get(index);
            if (next.priority(bound) > best.priority(bound)
                    || (next.priority(bound) == best.priority(bound) && next.estimate < best.estimate)) {
                best = next;
                choice = index;
            }
        }
        return choice;
    }

    enum Op { END, PRODUCT, OPTIONAL, EXTEND }
    record Step(int id, long bound, Op op, Step first, Step second, Atom atom) {}

    private Step build(Task task, long previouslyBound) {
        long bound = previouslyBound & names(task);
        State key = new State(task, bound);
        Step known = dag.get(key);
        if (known != null) return known;
        if (steps == MAX_NODES) throw new SizeShape.Unsupported("plans");
        int id = ++steps;
        Task group = separate ? component(task, bound) : task;
        Step next;
        if (task.required == 0 && task.optional == 0) {
            next = new Step(id, 0, Op.END, null, null, null);
        } else if (!group.equals(task)) {
            products++;
            var rest = new Task(task.required ^ group.required, task.optional ^ group.optional);
            next = new Step(id, bound, Op.PRODUCT, build(group, bound), build(rest, bound), null);
        } else if (task.required == 0) {
            long arm = arms.get(numberOfTrailingZeros(task.optional)), suffix = task.optional & (task.optional - 1);
            Step present = build(new Task(arm, suffix), bound);
            Step absent = build(new Task(0, suffix), bound);
            next = new Step(id, bound, Op.OPTIONAL, present, absent, null);
        } else {
            int index = choose(task.required, bound);
            Atom atom = atoms.get(index);
            Task rest = new Task(task.required ^ (1L << index), task.optional);
            Step suffix = build(rest, bound | atom.names());
            next = new Step(id, bound, Op.EXTEND, suffix, null, atom);
        }
        dag.put(key, next);
        return next;
    }

    Step compile(SizeShape shape) {
        validate(shape);
        long required = block(shape.required());
        for (var arm : shape.arms()) arms.add(block(arm));
        return build(new Task(required, (1L << arms.size()) - 1), 0);
    }
}
