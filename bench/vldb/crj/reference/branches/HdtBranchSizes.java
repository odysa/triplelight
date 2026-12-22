import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;

/** Receive original queries one per line. Emit only integer diagnostics in request order. */
public final class HdtBranchSizes {
    private static final long SECOND = 1_000_000_000L;

    private static void scan(HDT graph, String variant) throws Exception {
        if (graph != null) {
            var d = graph.getDictionary();
            System.out.println("G " + variant + " " + graph.getTriples().getNumberOfElements()
                    + " " + d.getNsubjects() + " " + d.getNpredicates() + " " + d.getNobjects()
                    + " " + d.getNshared());
        }
        var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        int index = 0;
        long end = System.nanoTime() + 510L * SECOND;
        for (String text; (text = input.readLine()) != null;) {
            BranchShape plan = BranchShape.parse(text);
            if (graph == null) {
                System.out.println("S " + index++ + " " + plan.paths().size() + " " + plan.leaves().size());
                continue;
            }
            var meter = new VolumeMeter();
            var walker = new BranchScan(graph, meter);
            long available = end - System.nanoTime();
            String reply;
            if (available < SECOND) {
                reply = "window - - - -";
            } else {
                meter.begin(Math.min(available, (index < 6 ? 25L : 11L) * SECOND));
                try {
                    reply = "complete " + walker.count(plan);
                } catch (VolumeMeter.Refused stop) {
                    reply = stop.getMessage() + " - - - -";
                }
            }
            System.out.println("R " + index++ + " " + reply + " " + walker.work() + " " + meter.fields());
            System.out.flush();
        }
        if (index == 0) throw new IllegalArgumentException("empty panel");
        System.out.println("E " + index);
    }

    public static void main(String[] args) throws Exception {
        if (args.length == 0) {
            scan(null, "syntax");
            return;
        }
        try (var base = HDTManager.mapHDT(Path.of(args[0]))) {
            if (base.getTriples().getNumberOfElements() != Long.parseLong(args[1]))
                throw new IllegalArgumentException("triple count");
            if (args.length == 3 && args[2].equals("fixture")) {
                scan(base, "fixture");
            } else if (args[2].equals("mapped") && args[3].equals("-")
                    && base.getDictionary().getNsubjects() == Long.parseLong(args[4])) {
                HdtIndex.load(base, Path.of(args[5]));
                scan(HdtVariant.checkedView(base, args), "mapped-55");
            } else {
                throw new IllegalArgumentException("unknown source");
            }
        }
    }
}
