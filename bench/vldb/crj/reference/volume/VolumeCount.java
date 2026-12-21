import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static java.lang.Math.addExact;
import static java.lang.Math.multiplyExact;

/** Exact forest evaluation. Every weight is for a complete child subtree
 * conditional on the one incoming value. Failure never becomes a zero. */
final class VolumeCount {
    private static final int CAPACITY = 1 << 21;
    private final VolumeGraph graph;
    private final VolumeReach reach;
    private final VolumeMeter meter;
    private final Map<Signature, Integer> names = new HashMap<>();
    private final long[] cells, answers;

    private record Signature(boolean anchored, PathTree.Edge edge) {}
    private record Term(VolumeGraph.Route path, int other) {}
    private record Part(int identity, boolean anchored, VolumeGraph.Route path, VolumeGraph.Weight contribution) {}

    VolumeCount(VolumeGraph graph, VolumeMeter meter, boolean cache) {
        this.graph = graph;
        this.meter = meter;
        this.reach = new VolumeReach(graph, meter);
        cells = new long[cache ? CAPACITY : 0];
        answers = new long[cells.length];
    }

    private long extend(Part part, int x) {
        if (cells.length == 0) return reach.walk(part.path, x, 0, part.anchored, part.contribution);
        meter.lookup();
        long key = ((long)part.identity << 32) | x;
        long hash = key * 0x9e3779b97f4a7c15L;
        int slot = (int)(hash ^ (hash >>> 32)) & (cells.length - 1);
        if (cells[slot] == key) {
            meter.hit();
            return answers[slot];
        }
        long answer = reach.walk(part.path, x, 0, part.anchored, part.contribution);
        cells[slot] = key;
        answers[slot] = answer;
        meter.write();
        return answer;
    }

    private VolumeGraph.Weight subtree(PathTree.Tree tree) {
        if (tree.leaf()) return null;
        Term[] tests = tree.tests().stream().map(t -> new Term(graph.route(t.route()),
                  t.target() == null ? 0 : graph.endpoint(t.target()))).toArray(Term[]::new);
        Part[] children = tree.edges().stream().map(e -> compile(e, false)).toArray(Part[]::new);
        return (parent, y) -> {
            long count = 1;
            for (var test : tests) {
                boolean fixed = test.other != 0;
                long n = reach.walk(test.path, y, fixed ? test.other : y, fixed, null);
                if (n == 0) return 0;
                count = multiplyExact(count, n);
            }
            for (var child : children) {
                long n = extend(child, y);
                if (n == 0) return 0;
                count = multiplyExact(count, n);
            }
            return count;
        };
    }

    /** Parallel conditions constrain the same two endpoints. Their hidden
     * witnesses and private predicate variables still contribute multiplicity. */
    private VolumeGraph.Weight combine(List<PathBlock.Route> rest, PathTree.Tree left, PathTree.Tree right) {
        var extra = rest.stream().map(graph::route).toArray(VolumeGraph.Route[]::new);
        VolumeGraph.Weight first = subtree(left), second = subtree(right);
        if (first == null && extra.length == 0) return second;
        return (x, y) -> {
            long count = 1;
            for (var path : extra) {
                long n = reach.walk(path, x, y, false, null);
                if (n == 0) return 0;
                count = multiplyExact(count, n);
            }
            if (first != null) count = multiplyExact(count, first.value(y, x));
            if (count == 0 || second == null) return count;
            return multiplyExact(count, second.value(x, y));
        };
    }

    private Part compile(PathTree.Edge edge, boolean anchored) {
        int id = names.computeIfAbsent(new Signature(anchored, edge), k -> addExact(names.size(), 1));
        var route = graph.route(edge.routes().get(0));
        var rest = edge.routes().subList(1, edge.routes().size());
        var weight = combine(rest, new PathTree.Tree(List.of(), List.of()), edge.child());
        return new Part(id, anchored, route, weight);
    }

    private long component(PathTree.Seed seed) {
        var head = seed.head();
        var path = graph.route(head.route());
        return switch (seed.mode()) {
            case CONSTANT -> reach.walk(path, graph.endpoint(head.start().iri()),
                                       graph.endpoint(head.end().iri()), true, null);
            case ANCHORED -> {
                var root = new PathTree.Edge(List.of(head.route()), seed.right());
                yield extend(compile(root, true), graph.endpoint(head.start().iri()));
            }
            case PAIR -> graph.scan(path.links()[0], 0, 0, combine(seed.parallel(), seed.left(), seed.right()));
            case DIAGONAL -> reach.open(path, true, subtree(seed.left()));
            case OPEN -> reach.open(path, false, null);
        };
    }

    long evaluate(PathTree query) {
        long answer = 0;
        for (var branch : query.branches()) {
            long weight = 1;
            for (var seed : branch) {
                weight = multiplyExact(weight, component(seed));
                if (weight == 0) break;
            }
            answer = addExact(answer, weight);
        }
        meter.check();
        return answer;
    }
}
