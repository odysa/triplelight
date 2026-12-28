// One local JVM with strict ARQ and explicit SPARQL 1.1 grammar, without SERVICE or external RDF resources.
import java.io.BufferedOutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.concurrent.TimeUnit;
import org.apache.jena.query.ARQ;
import org.apache.jena.query.QueryExecution;
import org.apache.jena.query.QueryFactory;
import org.apache.jena.query.ResultSetFormatter;
import org.apache.jena.rdf.model.ModelFactory;
import org.apache.jena.riot.Lang;
import org.apache.jena.riot.RDFDataMgr;
import org.apache.jena.sparql.SystemARQ;

public final class SpellingCheck {
    public static void main(String[] args) throws Exception {
        if (args.length != 2 || Runtime.version().feature() != 21) {
            throw new IllegalArgumentException("JDK 21, inputs and fresh result directory required");
        }
        var inputs = Path.of(args[0]);
        var output = Files.createDirectory(Path.of(args[1]));
        var model = ModelFactory.createModelSameTerm();
        int errors = 0;
        try (var log = Files.newBufferedWriter(output.resolve("status.tsv"), StandardOpenOption.CREATE_NEW)) {
            try (var graph = Files.newInputStream(inputs.resolve("graph.nt"))) {
                RDFDataMgr.read(model, graph, Lang.NTRIPLES);
            }
            if (model.size() != 10478) throw new IllegalArgumentException("unexpected triple count");
            ARQ.setStrictMode();
            var ctx = ARQ.getContext();
            String optimizer = ctx.isDefined(ARQ.optimization) ?
                Boolean.toString(ctx.isTrue(ARQ.optimization)) : "unset";
            System.out.printf("jdk=%s triples=%d strict=%s optimizer=%s valueExtensions=%s%n",
                    Runtime.version(), model.size(), ARQ.isStrictMode(), optimizer, SystemARQ.ValueExtensions);
            log.write("name\tstatus\n");
            var requests = Files.readAllLines(inputs.resolve("requests.tsv"));
            if (requests.size() != 474) throw new IllegalArgumentException("query count");
            var seen = new java.util.HashSet<String>();
            for (String request : requests) {
                var pair = request.split("\t", -1);
                if (pair.length != 2 || !pair[0].matches("[a-z][a-z0-9-]+") || !seen.add(pair[0]))
                    throw new IllegalArgumentException("bad request");
                String name = pair[0];
                String state = "ok";
                try {
                    var query = QueryFactory.create(pair[1], org.apache.jena.query.Syntax.syntaxSPARQL_11);
                    if (!query.isSelectType() || query.hasDatasetDescription())
                        throw new IllegalArgumentException("expected a local SELECT");
                    System.out.printf("name=%s syntax=%s%n", name, query.getSyntax());
                    try (var stream = new BufferedOutputStream(Files.newOutputStream(
                                output.resolve(name + ".json"), StandardOpenOption.CREATE_NEW));
                         var execution = QueryExecution.model(model).query(query)
                                .timeout(60, TimeUnit.SECONDS).build()) {
                         ResultSetFormatter.outputAsJSON(stream, execution.execSelect());
                    }
                } catch (RuntimeException e) {
                    state = e.getClass().getName();
                    errors++;
                    e.printStackTrace(System.err);
                }
                log.write(name + "\t" + state + "\n");
                log.flush();
            }
            if (model.size()!=10478 || errors!=0) throw new IllegalStateException("response failure");
        } finally {
            model.close();
        }
    }
}
