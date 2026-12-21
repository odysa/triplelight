import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;

/** Original SELECT texts only. Count a complete bag, or emit an explicit nonanswer. */
public final class HdtVolume {
    private static final long SECOND = 1_000_000_000L;
    private static final int PRIMARY = 330, SECONDARY = 151;
    private static final Set<String> REVISIT = Set.of("timeout", "searches", "visits", "discoveries");

    private record Question(PathTree tree, String status) {
        static Question parse(String input) {
            try {
                return new Question(PathTree.parse(input), "ready");
            } catch (PathBlock.Invalid bad) {
                return new Question(null, bad.getMessage());
            }
        }

        String counts() {
            if (tree == null) return "0 0 0 0 0";
            int seeds = 0, mask = 0;
            for (var branch : tree.branches()) for (var seed : branch) {
                seeds++;
                mask |= 1 << seed.mode().ordinal();
            }
            return tree.branches().size() + " " + tree.legs() + " " + tree.closures() + " " + seeds + " " + mask;
        }
    }

    private final VolumeMeter meter = new VolumeMeter();
    private final VolumeCount counter;
    private final List<Question> jobs;
    private final long started;
    private int rows;

    private HdtVolume(HDT graph, List<Question> jobs, boolean cached) {
        this.jobs = jobs;
        var data = new VolumeGraph(graph, meter);
        this.counter = new VolumeCount(data, meter, cached);
        var terms = graph.getDictionary();
        System.out.println("H " + graph.getTriples().getNumberOfElements() + " " + terms.getNsubjects() + " "
                + terms.getNpredicates() + " " + terms.getNobjects() + " " + terms.getNshared());
        started = System.nanoTime();
    }

    private String attempt(int index, String phase, long budget, int deadline) {
        var task = jobs.get(index);
        long remaining = deadline * SECOND - (System.nanoTime() - started);
        meter.begin(Math.min(budget * SECOND, remaining));
        String number = "-";
        String status;
        if (remaining <= 0) status = "window";
        else if (task.tree == null) status = task.status;
        else {
            try {
                number = Long.toString(counter.evaluate(task.tree));
                status = "count";
            } catch (VolumeMeter.Refused e) {
                status = e.getMessage();
            } catch (ArithmeticException e) {
                status = "overflow";
            }
        }
        System.out.println("V " + rows++ + " " + phase + " " + index + " " + status + " " + number + " "
                           + meter.fields());
        System.out.flush();
        return status;
    }

    private void run(boolean benchmark) {
        if (benchmark) {
            if (jobs.size() != PRIMARY + SECONDARY) throw new IllegalArgumentException("unexpected roster length");
            List<Integer> pending = new ArrayList<>();
            for (int i = 0; i < PRIMARY; i++) {
                String status = attempt(i, "primary", 4, 1360);
                if (REVISIT.contains(status)) pending.add(i);
            }
            for (int i : pending) attempt(i, "repeat", 20, 1450);
            for (int i = PRIMARY; i < jobs.size(); i++) attempt(i, "secondary", 4, 1550);
        } else {
            for (int i = 0; i < jobs.size(); i++) attempt(i, "fixture", 4, 300);
        }
        System.out.println("E " + rows);
    }

    public static void main(String[] args) throws Exception {
        Locale.setDefault(Locale.ROOT);
        var reader = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        var tasks = new ArrayList<Question>();
        for (String line; (line = reader.readLine()) != null;) tasks.add(Question.parse(line));
        if (tasks.isEmpty()) throw new IllegalArgumentException("empty roster");
        if (args.length == 0) {
            for (int i = 0; i < tasks.size(); i++) {
                var task = tasks.get(i);
                System.out.println("S " + i + " " + task.status + " " + task.counts());
            }
            System.out.println("E " + tasks.size());
            return;
        }
        try (var base = HDTManager.mapHDT(Path.of(args[0]))) {
            if (base.getTriples().getNumberOfElements() != Long.parseLong(args[1]))
                throw new IllegalStateException("wrong graph size");
            if (args.length == 3 && (args[2].equals("fixture") || args[2].equals("uncached"))) {
                new HdtVolume(base, tasks, args[2].equals("fixture")).run(false);
            } else if (args[2].equals("mapped") && args[3].equals("-")
                       && base.getDictionary().getNsubjects() == Long.parseLong(args[4])) {
                HdtIndex.load(base, Path.of(args[5]));
                new HdtVolume(HdtVariant.checkedView(base, args), tasks, true).run(true);
            } else throw new IllegalArgumentException("unknown graph mode");
        }
    }
}
