import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.concurrent.TimeUnit;
import org.apache.jena.query.QueryCancelledException;
import org.apache.jena.query.QueryExecution;
import org.apache.jena.query.QueryFactory;
import org.apache.jena.query.ResultSetFormatter;
import org.apache.jena.rdf.model.ModelFactory;

/** Independent ARQ check on the original Turtle. Frames contain complete SRJ or an error. */
public final class Sp2Reference {
    public static void main(String[] args) throws Exception {
        var model = ModelFactory.createDefaultModel();
        try (var input = Files.newInputStream(Path.of(args[0]))) {
            model.read(input, null, "TURTLE");
        }
        var requests = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        System.out.println("ready " + model.size());
        String text;
        while ((text = requests.readLine()) != null) {
            var output = new ByteArrayOutputStream();
            var status = "ok";
            long start = System.nanoTime();
            try {
                var parsed = QueryFactory.create(text);
                try (var execution = QueryExecution.model(model).query(parsed)
                        .timeout(Integer.parseInt(args[1]), TimeUnit.SECONDS).build()) {
                    if (parsed.isAskType()) {
                        ResultSetFormatter.outputAsJSON(output, execution.execAsk());
                    } else {
                        ResultSetFormatter.outputAsJSON(output, execution.execSelect());
                    }
                }
            } catch (QueryCancelledException e) {
                status = "timeout";
            } catch (RuntimeException e) {
                status = "error";
            }
            if (!status.equals("ok")) {
                output.reset();
            }
            long ns = System.nanoTime() - start;
            System.out.printf("%s %d 0 %d%n", status, ns, output.size());
            output.writeTo(System.out);
            System.out.flush();
        }
        model.close();
    }
}
