import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;

/** Structural comparison only. Term names go to a private stream, never the receipt. */
final class SeedOutline {
    static boolean flat(PathTree.Seed seed) {
        return seed.left().edges().isEmpty() && seed.right().edges().isEmpty();
    }

    private static String term(PathBlock.Term value) {
        return value.constant() ? "<" + value.iri() + ">" : "?" + value.slot();
    }

    private static String arc(PathBlock.Atom atom) {
        var route = atom.route();
        var out = new StringBuilder();
        out.append(term(atom.start())).append(' ').append(term(atom.end()))
           .append(' ').append(route.kind()).append(' ').append(route.pair());
        for (var step : route.choices()) {
            out.append(' ').append(step.inverse() ? '-' : '+');
            if (step.predicate() == null) out.append('?');
            else out.append('<').append(step.predicate()).append('>');
        }
        return out.toString();
    }

    public static void main(String[] args) throws Exception {
        var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        int n = 0;
        for (String line; (line = input.readLine()) != null; n++) {
            try {
                var tree = PathTree.parse(line);
                if (tree.branches().size() != 1) {
                    System.out.println("D " + n + " branches");
                    continue;
                }
                var out = new StringBuilder();
                for (var seed : tree.branches().get(0)) {
                    out.append(' ').append(seed.mode()).append(flat(seed) ? '+' : '-');
                }
                System.out.println("S " + n + out);
                for (var atom : PathBlock.parse(line).get(0)) System.out.println("A " + arc(atom));
            } catch (PathBlock.Invalid failure) {
                System.out.println("D " + n + " " + failure.getMessage());
            }
        }
        System.out.println("E " + n);
    }
}
