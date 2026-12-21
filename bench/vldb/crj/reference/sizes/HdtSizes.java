import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;

/** Only a SELECT arrives on each input line. Do not send known result sizes to the scan. */
public final class HdtSizes {
    private static void joins(HDT graph) throws Exception {
        var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        int n = 0;
        for (String text; (text = input.readLine()) != null;) {
            String row;
            try {
                var interpreter = new BindingCount(graph, System.nanoTime() + 20_000_000_000L);
                row = interpreter.result(SizeShape.parse(text));
            } catch (SizeShape.Unsupported rejected) {
                row = rejected.getMessage() + " - 0 0 0 0 0";
            }
            System.out.println("J " + n++ + " " + row);
            System.out.flush();
        }
        if (n == 0) throw new IllegalArgumentException("empty join panel");
        System.out.println("E " + n);
    }

    private static void run(HDT graph) throws Exception {
        SubjectSweep sweep = graph == null ? null : new SubjectSweep(graph.getDictionary());
        List<List<SubjectSweep.Leg>> queries = new ArrayList<>();
        List<String> labels = new ArrayList<>();
        var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        for (String text; (text = input.readLine()) != null;) {
            try {
                var shape = SizeShape.parse(text);
                var stars = shape.stars();
                labels.add("stars " + stars.size() + " " + shape.arms().size());
                if (sweep != null) queries.add(sweep.register(stars));
            } catch (SizeShape.Unsupported rejected) {
                labels.add(rejected.getMessage() + " 0 0");
                if (sweep != null) queries.add(null);
            }
        }
        if (labels.isEmpty()) throw new IllegalArgumentException("empty query input");
        if (sweep != null) sweep.verify(graph);
        for (int i = 0; i < labels.size(); i++) {
            String answer = sweep != null && queries.get(i) != null
                    ? SubjectSweep.result(queries.get(i)).toString() : "-";
            System.out.println("R " + i + " " + labels.get(i) + " " + answer);
        }
        System.out.println("E " + labels.size());
    }

    public static void main(String[] args) throws Exception {
        Locale.setDefault(Locale.ROOT);
        if (args.length == 0) {
            run(null);
            return;
        }
        try (var base = HDTManager.mapHDT(Path.of(args[0]))) {
            if (base.getTriples().getNumberOfElements() != Long.parseLong(args[1]))
                throw new IllegalStateException("wrong graph size");
            boolean fallback = args[2].equals("joins");
            if (args.length == 3 && (args[2].equals("fixture") || fallback)) {
                if (fallback) joins(base);
                else run(base);
            } else if ((args[2].equals("mapped") || fallback) && args[3].equals("-")
                    && base.getDictionary().getNsubjects() == Long.parseLong(args[4])) {
                HdtIndex.load(base, Path.of(args[5]));
                HDT view = HdtVariant.checkedView(base, args);
                if (fallback) joins(view);
                else run(view);
            } else {
                throw new IllegalArgumentException("unknown source");
            }
        }
    }
}
