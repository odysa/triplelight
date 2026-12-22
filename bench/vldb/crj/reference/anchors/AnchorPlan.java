import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/** A complete order for an explicit nested-loop evaluator over anchored branches. */
record AnchorPlan(List<List<PathBlock.Atom>> orders, int[] projection, int width) {
    private static final String TAG = "urn:triplelight:project-slot";

    // PathBlock hides the map of visible variables. Parse an additional
    // syntactic copy with one marker per variable, after every real atom.
    // The branch prefix, including all hidden slots, must be unchanged.
    // Markers never enter an execution schedule or the storage layer.
    static AnchorPlan parse(String line) {
        int tab = line.indexOf('\t');
        if (tab <= 0) throw new IllegalArgumentException("missing projection");
        String[] names = line.substring(0, tab).split(",", -1);
        String query = line.substring(tab + 1).strip();
        if (!query.endsWith("}") || names.length > 16)
            throw new IllegalArgumentException("unsupported projection");
        String body = query.substring(0, query.length() - 1).stripTrailing();
        var tagged = new StringBuilder(body);
        if (!body.endsWith(".")) tagged.append(" .");
        for (String name : names) {
            if (!name.matches("x[0-9]+")) throw new IllegalArgumentException("unexpected variable");
            tagged.append(" ?").append(name).append(" <").append(TAG).append("> <").append(TAG).append("> .");
        }
        var real = PathBlock.parse(query);
        var extended = PathBlock.parse(tagged.append(" }").toString());
        if (real.size() != extended.size()) throw new IllegalStateException("branch discrepancy");
        int[] columns = null;
        int width = 0;
        var plans = new ArrayList<List<PathBlock.Atom>>();
        for (int i = 0; i < real.size(); i++) {
            var branch = real.get(i);
            var copy = extended.get(i);
            if (copy.size() != branch.size() + names.length || !branch.equals(copy.subList(0, branch.size())))
                throw new IllegalStateException("branch prefix changed");
            var slots = new HashSet<Integer>();
            for (var a : branch) {
                if (a.route().choices().stream().anyMatch(t -> t.predicate() == null))
                    throw new IllegalArgumentException("predicate column");
                if (!a.start().constant()) slots.add(a.start().slot());
                if (!a.end().constant()) slots.add(a.end().slot());
            }
            for (int slot : slots) width = Math.max(width, slot + 1);
            int[] here = new int[names.length];
            for (int j = 0; j < names.length; j++) {
                var marker = copy.get(branch.size() + j);
                if (!TAG.equals(marker.end().iri()) || !marker.route().direct()
                        || !TAG.equals(marker.route().choices().get(0).predicate())
                        || !slots.remove(marker.start().slot()))
                    throw new IllegalStateException("invalid projection marker");
                here[j] = marker.start().slot();
            }
            if (columns != null && !Arrays.equals(columns, here))
                throw new IllegalStateException("projection disagreement");
            columns = here;
            plans.add(order(branch));
        }
        if (width == 0) throw new IllegalArgumentException("empty branch");
        return new AnchorPlan(List.copyOf(plans), columns, width);
    }

    private static boolean ready(PathBlock.Term term, Set<Integer> bound) {
        return term.constant() || bound.contains(term.slot());
    }

    private static List<PathBlock.Atom> order(List<PathBlock.Atom> atoms) {
        var pending = new ArrayList<>(atoms);
        var result = new ArrayList<PathBlock.Atom>();
        var bound = new HashSet<Integer>();
        while (!pending.isEmpty()) {
            int position = -1, rank = 5;
            PathBlock.Atom next = null;
            for (int i = 0; i < pending.size(); i++) {
                var a = pending.get(i);
                if (!ready(a.start(), bound)) a = a.turn();
                if (!ready(a.start(), bound)) continue;
                // Test already-bound pairs first, then finish the current
                // component before starting another independent root.
                int score = ready(a.end(), bound) ? 0 : !a.start().constant() ? 1 : a.route().direct() ? 3 : 2;
                if (score < rank) {
                    position = i;
                    rank = score;
                    next = a;
                }
            }
            if (position < 0) throw new IllegalArgumentException("missing anchor");
            pending.remove(position);
            result.add(next);
            if (!next.end().constant()) bound.add(next.end().slot());
        }
        return List.copyOf(result);
    }
}
