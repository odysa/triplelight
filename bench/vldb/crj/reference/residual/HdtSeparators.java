import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.Locale;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;

/** One query per input line, no keys or expected answers passed to either arm. */
public final class HdtSeparators {
    private static void panel(HDT graph, boolean collide) throws Exception {
        var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        int i = 0;
        for (String text; (text = input.readLine()) != null; i++) {
            if (text.isBlank()) throw new IllegalArgumentException("empty case");
            for (int attempt = 0; attempt < 2; attempt++) {
                boolean separate = ((i + attempt) & 1) == 1;
                String mode = separate ? "split" : "single";
                String row;
                if (graph == null) {
                    try {
                        var shape = SizeShape.parse(text);
                        SeparatorPlan.validate(shape);
                        int right = shape.arms().stream().mapToInt(arm -> arm.size()).sum();
                        row = "parsed " + shape.required().size() + " " + shape.arms().size() + " " + right;
                    } catch (SizeShape.Unsupported e) {
                        row = e.getMessage() + " - - -";
                    }
                } else {
                    var worker = new SeparatorCount(graph, System.nanoTime() + 2_500_000_000L, separate, collide);
                    row = worker.run(text);
                }
                System.out.println("R " + i + " " + mode + " " + row);
                System.out.flush();
            }
        }
        if (i == 0) throw new IllegalArgumentException("empty panel");
        System.out.println("E " + i);
    }

    public static void main(String[] args) throws Exception {
        Locale.setDefault(Locale.ROOT);
        if (args.length == 0) {
            panel(null, false);
            return;
        }
        try (var base = HDTManager.mapHDT(Path.of(args[0]))) {
            if (base.getTriples().getNumberOfElements() != Long.parseLong(args[1]))
                throw new IllegalStateException("wrong graph size");
            if (args.length == 3 && (args[2].equals("fixture") || args[2].equals("collide"))) {
                panel(base, args[2].equals("collide"));
            } else if (args[2].equals("mapped") && args[3].equals("-")
                    && base.getDictionary().getNsubjects() == Long.parseLong(args[4])) {
                HdtIndex.load(base, Path.of(args[5]));
                panel(HdtVariant.checkedView(base, args), false);
            } else {
                throw new IllegalArgumentException("unknown source");
            }
        }
    }
}
