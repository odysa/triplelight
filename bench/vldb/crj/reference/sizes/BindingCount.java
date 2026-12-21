import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Set;
import org.apache.jena.graph.Node;
import org.apache.jena.graph.Triple;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.triples.TripleID;

import static java.lang.Math.addExact;
import static java.lang.Math.multiplyExact;
import static org.rdfhdt.hdt.enums.TripleComponentRole.*;

/** Exact count of a residual conjunction and its trailing flat OPTIONALs.
 * Cache only completed suffixes and compare all live binding keys on hits. */
final class BindingCount {
    private static final int SLOTS = 1 << 15;
    private static final long SEARCH_LIMIT = 20_000_000, VISIT_LIMIT = 150_000_000;
    private final HDT graph;
    private final long subjects, objects, shared, stop;
    private final LinkedHashMap<Node, Integer> names = new LinkedHashMap<>();
    private final List<Step> plan = new ArrayList<>();
    private long[] values;
    private long searches, visits, hits, folded, entries;

    static final class Limit extends RuntimeException {
        Limit(String reason) { super(reason); }
    }

    BindingCount(HDT graph, long stop) {
        this.graph = graph;
        this.stop = stop;
        subjects = graph.getDictionary().getNsubjects();
        objects = graph.getDictionary().getNobjects();
        shared = graph.getDictionary().getNshared();
        addExact(subjects, objects);
    }

    private void check() {
        if (System.nanoTime() - stop >= 0) throw new Limit("timeout");
        if (searches > SEARCH_LIMIT || visits > VISIT_LIMIT) throw new Limit("work");
    }

    private record Term(int index, int fixed) {
        boolean variable() { return index >= 0; }
        void include(Set<Integer> set) { if (variable()) set.add(index); }
        boolean bound(Set<Integer> set) { return !variable() || set.contains(index); }
        boolean used(Set<Integer> set) { return variable() && set.contains(index); }
    }

    private Term term(Node node, org.rdfhdt.hdt.enums.TripleComponentRole role) {
        if (node.isVariable()) return new Term(names.computeIfAbsent(node, k -> names.size()), 0);
        return new Term(-1, SubjectSweep.id(graph.getDictionary(), node, role));
    }

    private static final class Step {
        final Term s, o;
        final int p;
        final long estimate;
        int skip;
        boolean needS, needO;
        int[] live;
        Memo cache;

        Step(Term s, int p, Term o, long estimate) {
            this.s = s;
            this.p = p;
            this.o = o;
            this.estimate = estimate;
        }

        int priority(Set<Integer> known) {
            int joined = (s.used(known) || o.used(known)) ? 3 : 0;
            return joined + (s.bound(known) ? 1 : 0) + (o.bound(known) ? 1 : 0);
        }
    }

    private void planBlock(List<Triple> atoms, boolean optional, Set<Integer> known) {
        var remaining = new ArrayList<Step>();
        for (Triple t : atoms) {
            if (!t.getPredicate().isURI()) throw new SizeShape.Unsupported("predicate_join");
            Term s = term(t.getSubject(), SUBJECT), o = term(t.getObject(), OBJECT);
            int p = SubjectSweep.id(graph.getDictionary(), t.getPredicate(), PREDICATE);
            long estimate = 0;
            if (s.fixed >= 0 && o.fixed >= 0 && p > 0) {
                // Estimates only order atoms. Every counted row comes from iteration.
                searches++;
                estimate = graph.getTriples().search(new TripleID(s.fixed, p, o.fixed)).estimatedNumResults();
                if (estimate < 0) estimate = Long.MAX_VALUE;
            }
            remaining.add(new Step(s, p, o, estimate));
        }
        int start = plan.size();
        while (!remaining.isEmpty()) {
            Step best = remaining.get(0);
            for (Step candidate : remaining) {
                int a = candidate.priority(known), b = best.priority(known);
                if (a > b || (a == b && candidate.estimate < best.estimate)) best = candidate;
            }
            plan.add(best);
            best.s.include(known);
            best.o.include(known);
            remaining.remove(best);
        }
        if (optional) plan.get(start).skip = plan.size();
    }

    private void prepare(SizeShape query) {
        var known = new HashSet<Integer>();
        planBlock(query.required(), false, known);
        for (var arm : query.arms()) planBlock(arm, true, known);
        if (plan.size() > 32) throw new SizeShape.Unsupported("width");
        values = new long[names.size()];
        known.clear();
        for (int i = 0; i < plan.size(); i++) {
            Step current = plan.get(i);
            var future = new HashSet<Integer>();
            for (int j = i + 1; j < plan.size(); j++) {
                plan.get(j).s.include(future);
                plan.get(j).o.include(future);
            }
            current.needS = current.s.used(future);
            current.needO = current.o.used(future);
            current.s.include(future);
            current.o.include(future);
            future.retainAll(known);
            current.live = future.stream().mapToInt(Integer::intValue).sorted().toArray();
            if (i > 0 && current.live.length <= 2) current.cache = new Memo(current.live.length == 0 ? 1 : SLOTS);
            current.s.include(known);
            current.o.include(known);
        }
    }

    // The slot is only a hint. Occupied entries hold a nonnegative
    // count and both complete role-normalized IDs, including unbound 0.
    private static final class Memo {
        final long[] left, right, count;

        Memo(int size) {
            left = new long[size];
            right = new long[size];
            count = new long[size];
            Arrays.fill(count, -1);
        }

        int address(long a, long b) {
            long v = (a ^ Long.rotateLeft(b, 29)) * 0x9e3779b97f4a7c15L;
            return (int)(v ^ (v >>> 32)) & (count.length - 1);
        }
    }

    private long count(int at) {
        if (at == plan.size()) return 1;
        Step step = plan.get(at);
        Memo memo = step.cache;
        long a = 0, b = 0;
        int slot = 0;
        if (memo != null) {
            if (step.live.length >= 1) a = values[step.live[0]];
            if (step.live.length >= 2) b = values[step.live[1]];
            slot = memo.address(a, b);
            if (memo.left[slot] == a && memo.right[slot] == b && memo.count[slot] >= 0) {
                hits++;
                return memo.count[slot];
            }
        }
        long n = extend(at, step);
        // Every later group is optional and preserves at least one
        // mapping per success. Zero therefore means this arm failed.
        if (n == 0 && step.skip != 0) n = count(step.skip);
        if (memo != null) {
            memo.left[slot] = a;
            memo.right[slot] = b;
            memo.count[slot] = n;
            entries++;
        }
        return n;
    }

    private long extend(int at, Step step) {
        int x = step.s.index, y = step.o.index;
        long s = x < 0 ? step.s.fixed : values[x];
        long o = y < 0 ? step.o.fixed : values[y];
        if (step.p <= 0 || s < 0 || o < 0 || s > subjects) return 0;
        if (y >= 0 && o > shared) {
            if (o <= subjects) return 0;
            o -= subjects;
        }
        if (++searches > SEARCH_LIMIT || (searches & 1023) == 0) check();
        var it = graph.getTriples().search(new TripleID(s, step.p, o));
        boolean bindS = s == 0 && step.needS, bindO = o == 0 && step.needO;
        boolean fold = !bindS && !bindO;
        long n = 0;
        while (it.hasNext()) {
            if (++visits > VISIT_LIMIT || (visits & 4095) == 0) check();
            var hit = it.next();
            long a = hit.getSubject(), b = hit.getObject();
            if (hit.getPredicate() != step.p || a <= 0 || a > subjects || b <= 0 || b > objects
                    || (s != 0 && a != s) || (o != 0 && b != o))
                throw new IllegalStateException("HDT numeric search mismatch");
            long global = b <= shared ? b : subjects + b;
            if (x >= 0 && x == y && a != global) continue;
            if (fold) {
                n++;
                continue;
            }
            if (bindS) values[x] = a;
            if (bindO) values[y] = global;
            n = addExact(n, count(at + 1));
            if (bindS) values[x] = 0;
            if (bindO) values[y] = 0;
        }
        if (fold && n != 0) {
            folded += n;
            return multiplyExact(n, count(at + 1));
        }
        return n;
    }

    String result(SizeShape shape) {
        String outcome;
        try {
            prepare(shape);
            long answer = count(0);
            check();
            outcome = "count " + answer;
        } catch (Limit e) {
            outcome = e.getMessage() + " -";
        } catch (ArithmeticException e) {
            outcome = "overflow -";
        } catch (SizeShape.Unsupported e) {
            outcome = e.getMessage() + " -";
        }
        return outcome + " " + searches + " " + visits + " " + hits + " " + folded + " " + entries;
    }
}
