import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Base64;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import org.apache.jena.graph.NodeFactory;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;
import org.rdfhdt.hdtjena.NodeDictionary;

import static org.rdfhdt.hdt.enums.TripleComponentRole.*;

/** Ground every branch explicitly, retaining one projected occurrence per complete witness. */
public final class HdtBindings {
    private final VolumeMeter meter = new VolumeMeter();
    private final VolumeGraph graph;
    private final VolumeReach reach;
    private final NodeDictionary nodes;
    private final int subjects;
    private final HashMap<Integer, String> outside = new HashMap<>();

    private HdtBindings(HDT view) {
        graph = new VolumeGraph(view, meter);
        reach = new VolumeReach(graph, meter);
        var d = view.getDictionary();
        nodes = new NodeDictionary(d);
        subjects = Math.toIntExact(d.getNsubjects());
        System.out.println("H " + view.getTriples().getNumberOfElements() + " " + subjects + " "
                + d.getNpredicates() + " " + d.getNobjects() + " " + d.getNshared());
    }

    private int value(PathBlock.Term slot, int[] row) {
        if (!slot.constant()) return row[slot.slot()];
        int id = graph.endpoint(slot.iri());
        if (!graph.active(id)) outside.put(id, slot.iri());
        return id;
    }

    private static String code(String text) {
        return Base64.getEncoder().encodeToString(text.getBytes(StandardCharsets.UTF_8));
    }

    private String term(int id) {
        if (id <= 0) throw new IllegalStateException("missing projection");
        var node = !graph.active(id) ? NodeFactory.createURI(outside.get(id))
                : id <= subjects ? nodes.getNode(id, SUBJECT) : nodes.getNode(id - subjects, OBJECT);
        if (node.isURI()) return "U," + code(node.getURI());
        if (node.isBlank()) return "B," + code(node.getBlankNodeLabel());
        if (!node.isLiteral()) throw new IllegalStateException("unknown term");
        String datatype = node.getLiteralDatatypeURI();
        return "L," + code(node.getLiteralLexicalForm()) + "," + code(node.getLiteralLanguage()) + ","
                + code(datatype == null ? "" : datatype);
    }

    private final class Answer {
        final int[] columns;
        final int[] row;
        final StringBuilder wire = new StringBuilder();
        final HashMap<Integer, String> terms = new HashMap<>();
        int rows;

        Answer(AnchorPlan plan) {
            columns = plan.projection();
            row = new int[plan.width()];
        }

        void expand(List<PathBlock.Atom> plan, int index) {
            if (index == plan.size()) {
                if (++rows > 2048) throw new VolumeMeter.Refused("rows");
                meter.check();
                wire.append('R');
                for (int col : columns) {
                    wire.append(' ').append(terms.computeIfAbsent(row[col], HdtBindings.this::term));
                    if (wire.length() > 8_388_608) throw new VolumeMeter.Refused("bytes");
                }
                wire.append('\n');
                return;
            }
            var atom = plan.get(index);
            var route = graph.route(atom.route());
            int x = value(atom.start(), row), y = value(atom.end(), row);
            boolean anchored = atom.start().constant() || atom.end().constant();
            if (x <= 0) throw new IllegalStateException("unbound plan");
            if (y != 0) {
                long hits = reach.walk(route, x, y, anchored, null);
                if (hits > 1) throw new IllegalStateException("non-Boolean condition");
                if (hits == 1) expand(plan, index + 1);
                return;
            }
            int position = atom.end().slot();
            reach.walk(route, x, 0, anchored, (left, right) -> {
                if (left != x || right <= 0 || row[position] != 0)
                    throw new IllegalStateException("inconsistent binding");
                row[position] = right;
                expand(plan, index + 1);
                row[position] = 0;
                return 0;
            });
        }
    }

    private void run(List<AnchorPlan> tasks) {
        long end = System.nanoTime() + 300_000_000_000L;
        for (int i = 0; i < tasks.size(); i++) {
            var plan = tasks.get(i);
            var answer = new Answer(plan);
            long remaining = end - System.nanoTime();
            meter.begin(Math.min(remaining, 12_000_000_000L));
            try {
                if (remaining <= 0) throw new VolumeMeter.Refused("window");
                for (var order : plan.orders()) answer.expand(order, 0);
                meter.check();
                System.out.println("A " + i + " complete " + answer.rows + " " + meter.fields());
                System.out.print(answer.wire);
            } catch (VolumeMeter.Refused stop) {
                System.out.println("A " + i + " " + stop.getMessage() + " - " + meter.fields());
            }
            System.out.flush();
        }
        System.out.println("E " + tasks.size());
    }

    public static void main(String[] args) throws Exception {
        Locale.setDefault(Locale.ROOT);
        var reader = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        var tasks = new ArrayList<AnchorPlan>();
        for (String line; (line = reader.readLine()) != null;) tasks.add(AnchorPlan.parse(line));
        if (tasks.isEmpty()) throw new IllegalArgumentException("empty packet");
        if (args.length == 0) {
            for (var plan : tasks)
                System.out.println("S " + plan.orders().size() + " " + plan.projection().length + " " + plan.width());
            System.out.println("E " + tasks.size());
            return;
        }
        try (var raw = HDTManager.mapHDT(Path.of(args[0]))) {
            if (raw.getTriples().getNumberOfElements() != Long.parseLong(args[1]))
                throw new IllegalStateException("wrong graph size");
            if (args.length == 3 && args[2].equals("fixture")) {
                new HdtBindings(raw).run(tasks);
            } else if (args[2].equals("mapped") && args[3].equals("-")
                    && raw.getDictionary().getNsubjects() == Long.parseLong(args[4])) {
                HdtIndex.load(raw, Path.of(args[5]));
                new HdtBindings(HdtVariant.checkedView(raw, args)).run(tasks);
            } else throw new IllegalArgumentException("unknown source");
        }
    }
}
