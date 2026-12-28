import java.io.BufferedOutputStream;
import java.nio.file.*;
import java.util.concurrent.TimeUnit;
import org.apache.jena.query.*;
import org.apache.jena.rdf.model.ModelFactory;
import org.apache.jena.tdb2.TDB2Factory;

public final class ArqAnswers {
    public static void main(String[] args) throws Exception {
        var input = Path.of(args[0]);
        var destination = Files.createDirectory(Path.of(args[1]));
        var tdb = Files.isDirectory(input) ? TDB2Factory.connectDataset(input.toString()) : null;
        if (tdb != null) tdb.begin(ReadWrite.READ);
        var model = (tdb == null) ? ModelFactory.createDefaultModel() : tdb.getDefaultModel();
        try {
            if (tdb == null) {
                try (var stream = Files.newInputStream(input)) {
                    model.read(stream, null, "N-TRIPLES");
                }
            }
            System.out.println("ready " + model.size());
            for (int i = 2; i < args.length; i++) {
                Path query = Path.of(args[i]);
                String key = query.getFileName().toString().replaceFirst("[.]rq$", "");
                var output = destination.resolve(key + ".json");
                long start = System.nanoTime();
                String status = "ok";
                try (var stream = new BufferedOutputStream(Files.newOutputStream(output, StandardOpenOption.CREATE_NEW));
                     var execution = QueryExecution.model(model).query(QueryFactory.create(Files.readString(query)))
                        .timeout(180, TimeUnit.SECONDS).build()) {
                    ResultSetFormatter.outputAsJSON(stream, execution.execSelect());
                } catch (QueryCancelledException e) {
                    status = "timeout";
                } catch (RuntimeException e) {
                    e.printStackTrace();
                    status = "error";
                }
                long ns = System.nanoTime() - start;
                System.out.printf("%s %s %d %d%n",key,status,ns,Files.size(output));
                System.out.flush();
            }
        } finally {
            if (tdb == null) model.close();
            else { tdb.end(); tdb.close(); }
        }
    }
}
