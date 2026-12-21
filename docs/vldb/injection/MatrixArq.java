import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import org.apache.jena.query.ARQ;
import org.apache.jena.query.QueryFactory;
import org.apache.jena.query.ResultSetFactory;
import org.apache.jena.query.ResultSetFormatter;
import org.apache.jena.rdf.model.ModelFactory;
import org.apache.jena.sparql.algebra.Algebra;

/** Additional switches for the six-triple diagnostic only. Each setting runs in its own JVM. */
public final class MatrixArq {
    public static void main(String[] args) throws Exception {
        if (args.length != 2) throw new IllegalArgumentException("setting and graph required");
        ARQ.init();
        switch (args[0]) {
            case "default" -> {}
            case "disabled" -> ARQ.enableOptimizer(false);
            case "index-off" -> ARQ.getContext().setFalse(ARQ.optIndexJoinStrategy);
            case "reference" -> {
                reference(Path.of(args[1]));
                return;
            }
            default -> throw new IllegalArgumentException("unexpected setting");
        }
        Sp2Reference.main(new String[] {args[1], "5"});
    }

    private static void reference(Path graph) throws Exception {
        var model = ModelFactory.createDefaultModel();
        try (var input = Files.newInputStream(graph)) {
            model.read(input, null, "TURTLE");
        }
        try (var reader = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8))) {
            System.out.println("ready " + model.size());
            for (String line; (line = reader.readLine()) != null;) {
                var bytes = new ByteArrayOutputStream();
                String status = "ok";
                long start = System.nanoTime();
                try {
                    var q = QueryFactory.create(line);
                    var rows = Algebra.execRef(Algebra.compile(q), model);
                    try {
                        ResultSetFormatter.outputAsJSON(bytes, ResultSetFactory.create(rows, q.getResultVars()));
                    } finally {
                        rows.close();
                    }
                } catch (RuntimeException e) {
                    status = "error";
                    bytes.reset();
                    System.err.println(e.getClass().getName());
                }
                System.out.printf("%s %d 0 %d%n", status, System.nanoTime() - start, bytes.size());
                bytes.writeTo(System.out);
                System.out.flush();
            }
        }
    }
}
