import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.List;
import org.apache.jena.query.ARQ;
import org.apache.jena.query.QueryExecution;
import org.apache.jena.query.ResultSetFormatter;
import org.apache.jena.riot.RDFDataMgr;

/** Optional local ARQ replay. Run only on the generated and verified query set. */
public final class ArqReplay {
    public static void main(String[] args) throws Exception {
        if (args.length != 2) throw new IllegalArgumentException("expected GENERATED NEW_RESULTS");
        if (!"5.4.0".equals(ARQ.VERSION)) throw new IllegalStateException("requires Jena ARQ 5.4.0");
        Path inputs = Path.of(args[0]).resolve("inputs");
        List<Path> jobs;
        try (var files = Files.list(inputs.resolve("q"))) {
            jobs = files.sorted().toList();
        }
        if (jobs.size() != 237) throw new IllegalArgumentException("incomplete job set");
        Path results = Files.createDirectory(Path.of(args[1]));
        var model = RDFDataMgr.loadModel(inputs.resolve("work.nt").toUri().toString());
        try {
            for (Path job : jobs) {
                String file = job.getFileName().toString();
                if (!file.matches("[vti]-(review|alternate|monitor)-[0-9]{2}-(drop|add|post)\\.rq")) {
                    throw new IllegalArgumentException("unexpected job");
                }
                Path out = results.resolve(file.substring(0, file.length() - 3) + ".json");
                String text = Files.readString(job, StandardCharsets.US_ASCII);
                try (var q = QueryExecution.create(text, model);
                     var stream = Files.newOutputStream(out, StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE)) {
                    ResultSetFormatter.outputAsJSON(stream, q.execSelect());
                }
            }
        } finally {
            model.close();
        }
        System.out.println("Wrote " + jobs.size() + " results with Jena ARQ " + ARQ.VERSION);
    }
}
