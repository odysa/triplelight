import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.Map;

/** Match actual seed slots to source atoms. Include all possible anchored writes on every branch. */
final class AnchorIndex {
    private record Root(PathTree.Edge edge, String endpoint) {}
    private final Map<Root,Integer> keys = new HashMap<>();

    private int key(PathTree.Seed seed) {
        if (seed.mode() != PathTree.Mode.ANCHORED) return 0;
        var head = seed.head();
        var edge = new PathTree.Edge(java.util.List.of(head.route()), seed.right());
        return keys.computeIfAbsent(new Root(edge, head.start().iri()), ignored -> keys.size() + 1);
    }

    private static int source(PathBlock.Atom atom, java.util.List<PathBlock.Atom> choices, boolean[] used) {
        for (int i = 0; i < choices.size(); i++) {
            var candidate = choices.get(i);
            if (!used[i] && (atom.equals(candidate) || atom.equals(candidate.turn()))) {
                used[i] = true;
                return i;
            }
        }
        throw new IllegalStateException("unmatched seed");
    }

    private void emit(int n, String text) {
        try {
            var tree = PathTree.parse(text);
            var branches = PathBlock.parse(text);
            var out = new StringBuilder("S ").append(n);
            int i = 0;
            for (var branch : tree.branches()) {
                var atoms = branches.get(i++);
                var used = new boolean[atoms.size()];
                out.append(" /");
                for (var seed : branch) {
                    int position = source(seed.head(), atoms, used);
                    out.append(" ").append(position).append(",").append(key(seed))
                       .append(",").append(seed.head().route().kind());
                }
            }
            System.out.println(out);
        } catch (PathBlock.Invalid invalid) {
            System.out.println("D " + n + " " + invalid.getMessage());
        }
    }

    public static void main(String[] args) throws Exception {
        var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        var index = new AnchorIndex();
        int n = 0;
        for (String line; (line = input.readLine()) != null; n++) index.emit(n, line);
        System.out.println("E " + n + " " + index.keys.size());
    }
}
