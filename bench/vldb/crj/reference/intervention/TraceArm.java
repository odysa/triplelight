import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.Locale;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;

/** A fresh graph, query interpreter, and result cache for each arm. */
public final class TraceArm {
    private final VolumeMeter meter = new VolumeMeter();
    private final Snapshot snapshot;
    private final TraceInput input;
    private final Object counter;
    private long elapsed, verification;
    private int emitted;

    private TraceArm(HDT graph, TraceInput input, long parsed, long mapped) throws Exception {
        long started = System.nanoTime();
        snapshot = new Snapshot();
        this.input = input;
        var data = new VolumeGraph(graph, meter);
        counter = input.mode().candidate() ? new HydratedCount(data, meter, true)
                                           : new VolumeCount(data, meter, true);
        var terms = graph.getDictionary();
        var stats = graph.getTriples().getNumberOfElements() + " " + terms.getNsubjects() + " "
                  + terms.getNpredicates() + " " + terms.getNobjects() + " " + terms.getNshared();
        long mark = System.nanoTime();
        var image = snapshot.image(counter);
        verification = System.nanoTime() - mark;
        System.out.println("H " + stats + " " + input.mode() + " " + parsed + " " + mapped + " "
                + (mark - started) + " " + verification + " " + image);
        System.out.flush();
    }

    private long evaluate(PathTree query, long[] hints) {
        if (counter instanceof VolumeCount original) return original.evaluate(query);
        var candidate = (HydratedCount) counter;
        return hints == null ? candidate.ordinary(query) : candidate.evaluate(query, hints);
    }

    private void apply(TraceInput.Call call) throws Exception {
        var question = input.queries().get(call.index());
        var mode = input.mode();
        long start = System.nanoTime();
        long budget = call.allowance(mode, elapsed);
        meter.arm(budget, call.stop());
        String number = "-", status;
        if (budget < 0 || (budget == 0 && !call.phase().equals("abort"))) status = "window";
        else if (call.stop() < 0) status = "recorded_window";
        else if (question.tree() == null) status = question.status();
        else {
            try {
                number = Long.toString(evaluate(question.tree(), call.hints()));
                status = "count";
            } catch (VolumeMeter.Refused e) {
                status = e.getMessage();
            } catch (ArithmeticException e) {
                status = "overflow";
            }
        }
        long work = System.nanoTime() - start;
        elapsed += work;
        long mark = System.nanoTime();
        var image = snapshot.image(counter);
        long time = System.nanoTime() - mark;
        verification += time;
        System.out.println("V " + emitted++ + " " + call.phase() + " " + call.index() + " "
                + status + " " + number + " " + meter.fields() + " " + meter.checks()
                + " " + work + " " + time + " " + image);
        System.out.flush();
        if (mode == TraceInput.Mode.REPLAY && (!image.equals(call.expected())
                || status.equals("timeout") || status.equals("window")))
            throw new IllegalStateException("replay diverged or watchdog fired");
    }

    private void run() throws Exception {
        long start = System.nanoTime();
        for (var call : input.calls()) apply(call);
        System.out.println("E " + emitted + " " + elapsed + " " + verification
                         + " " + (System.nanoTime() - start));
    }

    public static void main(String[] args) throws Exception {
        long start = System.nanoTime();
        Locale.setDefault(Locale.ROOT);
        boolean fixture = args.length == 3 && args[2].equals("fixture");
        var stream = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        var commands = TraceInput.read(stream, fixture);
        long ready = System.nanoTime();
        try (var base = HDTManager.mapHDT(Path.of(args[0]))) {
            if (base.getTriples().getNumberOfElements() != Long.parseLong(args[1]))
                throw new IllegalStateException("wrong graph size");
            HDT graph;
            if (fixture) {
                graph = base;
            } else if (args[2].equals("mapped") && args[3].equals("-")
                    && base.getDictionary().getNsubjects() == Long.parseLong(args[4])) {
                HdtIndex.load(base, Path.of(args[5]));
                graph = HdtVariant.checkedView(base, args);
            } else throw new IllegalArgumentException("unknown subject graph");
            new TraceArm(graph, commands, ready - start, System.nanoTime() - ready).run();
        }
    }
}
