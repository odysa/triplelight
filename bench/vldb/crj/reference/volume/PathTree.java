import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** Each branch is a product of components whose variable graph must be a forest.
 * Group parallel conditions and keep constants local, so subtrees only depend
 * on the incoming value. No unnamed variable is projected out during planning. */
record PathTree(List<List<PathTree.Seed>> branches, int legs, int closures) {
    enum Mode { CONSTANT, ANCHORED, PAIR, DIAGONAL, OPEN }

    // A null target is a test on the incoming endpoint itself.
    record Test(PathBlock.Route route, String target) {}
    record Edge(List<PathBlock.Route> routes, Tree child) {}
    record Tree(List<Test> tests, List<Edge> edges) {
        boolean leaf() { return tests.isEmpty() && edges.isEmpty(); }
    }
    record Seed(Mode mode, PathBlock.Atom head, List<PathBlock.Route> parallel, Tree left, Tree right) {}

    private static final Tree LEAF = new Tree(List.of(), List.of());

    static PathTree parse(String text) {
        var branches = new ArrayList<List<Seed>>();
        int legs = 0, closures = 0;
        for (var atoms : PathBlock.parse(text)) {
            var builder = new Builder();
            for (var item : atoms) {
                builder.add(item);
                if (!item.route().direct()) closures++;
            }
            legs += atoms.size();
            branches.add(builder.plan());
        }
        return new PathTree(List.copyOf(branches), legs, closures);
    }

    private static final class Vertex {
        final List<PathBlock.Atom> tests = new ArrayList<>();
        final Map<Integer, List<PathBlock.Atom>> neighbors = new LinkedHashMap<>();

        void attach(PathBlock.Atom a) {
            if (a.end().constant() || a.end().equals(a.start())) tests.add(a);
            else neighbors.computeIfAbsent(a.end().slot(), k -> new ArrayList<>()).add(a);
        }
    }

    private static final class Builder {
        final Map<Integer, Vertex> graph = new LinkedHashMap<>();
        final List<Seed> seeds = new ArrayList<>();

        void add(PathBlock.Atom a) {
            if (a.start().constant() && a.end().constant()) {
                seeds.add(new Seed(Mode.CONSTANT, a, List.of(), LEAF, LEAF));
                return;
            }
            if (!a.start().constant()) vertex(a.start()).attach(a);
            if (!a.end().constant() && !a.start().equals(a.end())) vertex(a.end()).attach(a.turn());
        }

        private Vertex vertex(PathBlock.Term term) {
            return graph.computeIfAbsent(term.slot(), k -> new Vertex());
        }

        List<Seed> plan() {
            Set<Integer> seen = new HashSet<>();
            for (int root : graph.keySet()) {
                if (!seen.add(root)) continue;
                var pending = new ArrayDeque<Integer>();
                var vertices = new ArrayList<Vertex>();
                pending.add(root);
                int neighbors = 0;
                while (!pending.isEmpty()) {
                    var v = graph.get(pending.remove());
                    vertices.add(v);
                    neighbors += v.neighbors.size();
                    for (int other : v.neighbors.keySet()) if (seen.add(other)) pending.add(other);
                }
                if (neighbors != 2 * (vertices.size() - 1)) throw new PathBlock.Invalid("cycle");
                seeds.add(component(vertices));
            }
            return List.copyOf(seeds);
        }

        private Tree tree(int here, int parent, PathBlock.Atom omit) {
            var tests = new ArrayList<Test>();
            var edges = new ArrayList<Edge>();
            Vertex v = graph.get(here);
            for (var a : v.tests) if (a != omit) tests.add(new Test(a.route(), a.end().iri()));
            for (var entry : v.neighbors.entrySet()) {
                if (entry.getKey() == parent) continue;
                var routes = entry.getValue().stream().map(PathBlock.Atom::route).toList();
                edges.add(new Edge(routes, tree(entry.getKey(), here, null)));
            }
            return new Tree(List.copyOf(tests), List.copyOf(edges));
        }

        private Seed component(List<Vertex> nodes) {
            // A repeated fixed endpoint is a natural seed for one
            // reverse traversal shared by every matching first link.
            PathBlock.Atom anchor = null;
            for (var v : nodes) for (var t : v.tests) {
                if (t.end().constant() && (anchor == null || !t.route().direct() && anchor.route().direct()))
                    anchor = t;
            }
            if (anchor != null) {
                var tree = tree(anchor.start().slot(), -1, anchor);
                return new Seed(Mode.ANCHORED, anchor.turn(), List.of(), LEAF, tree);
            }
            if (nodes.size() == 1) {
                var conditions = nodes.get(0).tests;
                var diagonal = conditions.get(0);
                return new Seed(Mode.DIAGONAL, diagonal, List.of(),
                                tree(diagonal.start().slot(), -1, diagonal), LEAF);
            }
            for (var v : nodes) for (var bundle : v.neighbors.values()) {
                for (var a : bundle) {
                    if (!a.route().direct()) continue;
                    int x = a.start().slot(), y = a.end().slot();
                    var extra = bundle.stream().filter(t -> t != a).map(PathBlock.Atom::route).toList();
                    return new Seed(Mode.PAIR, a, extra, tree(x, y, null), tree(y, x, null));
                }
            }
            if (nodes.size() == 2 && nodes.stream().allMatch(v -> v.tests.isEmpty())) {
                var edges = nodes.get(0).neighbors.values().iterator().next();
                if (edges.size() == 1) return new Seed(Mode.OPEN, edges.get(0), List.of(), LEAF, LEAF);
            }
            throw new PathBlock.Invalid("no_seed");
        }
    }
}
