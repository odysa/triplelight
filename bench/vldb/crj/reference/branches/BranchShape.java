import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.apache.jena.graph.Node;
import org.apache.jena.graph.Triple;

/** Match a single mandatory edge and singleton directional OPTIONALs in source order. */
record BranchShape(Triple mandatory, List<Triple> leaves, List<Path> paths) {
    record Path(Triple edge, Triple continuation) {}

    private static void require(boolean valid) {
        if (!valid) throw new SizeShape.Unsupported("branch");
    }

    static BranchShape parse(String text) {
        var parsed = SizeShape.parse(text);
        require(parsed.required().size() == 1);
        Triple first = parsed.required().get(0);
        Node root = first.getSubject();
        Node object = first.getObject();
        require(root.isVariable() && first.getPredicate().isURI() && !object.equals(root));
        require(object.isVariable() || object.isURI());
        var seen = new HashSet<Node>();
        seen.add(root);
        if (object.isVariable()) seen.add(object);
        Map<Node, Triple> links = new LinkedHashMap<>();
        Map<Node, Triple> tails = new LinkedHashMap<>();
        for (var arm : parsed.arms()) {
            require(arm.size() == 1);
            Triple atom = arm.get(0);
            Node s = atom.getSubject(), o = atom.getObject();
            require(s.isVariable() && o.isVariable() && atom.getPredicate().isURI());
            require(!s.equals(o) && seen.contains(s) && seen.add(o));
            if (s.equals(root)) links.put(o, atom);
            else require(links.containsKey(s) && tails.putIfAbsent(s, atom) == null);
        }
        require(!tails.isEmpty() && tails.size() <= 3);
        var paths = new ArrayList<Path>();
        var leaves = new ArrayList<Triple>();
        links.forEach((key, edge) -> {
            Triple continuation = tails.get(key);
            if (continuation == null) leaves.add(edge);
            else paths.add(new Path(edge, continuation));
        });
        return new BranchShape(first, List.copyOf(leaves), List.copyOf(paths));
    }
}
