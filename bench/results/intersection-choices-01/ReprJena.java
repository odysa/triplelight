// One default in-memory graph. Inputs are limited to fixed local star patterns or the ordered inventory.
import java.io.BufferedOutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.HashSet;
import java.util.concurrent.TimeUnit;
import org.apache.jena.query.ARQ;
import org.apache.jena.query.QueryExecution;
import org.apache.jena.query.QueryFactory;
import org.apache.jena.query.ResultSetFormatter;
import org.apache.jena.query.Syntax;
import org.apache.jena.rdf.model.ModelFactory;
import org.apache.jena.riot.Lang;
import org.apache.jena.riot.RDFDataMgr;
import org.apache.jena.sparql.SystemARQ;

public final class ReprJena {
    public static void main(String[] args) throws Exception {
        if (args.length != 2 || Runtime.version().feature()!=21) throw new IllegalArgumentException("JDK 21, input, output");
        var input = Path.of(args[0]);
        var output = Files.createDirectory(Path.of(args[1]));
        var model = ModelFactory.createModelSameTerm();
        int failures = 0;
        try (var status = Files.newBufferedWriter(output.resolve("status.tsv"), StandardOpenOption.CREATE_NEW)) {
            try (var graph = Files.newInputStream(input.resolve("graph.nt"))) {
                RDFDataMgr.read(model, graph, Lang.NTRIPLES);
            }
            ARQ.setStrictMode();
            boolean optimizerOff = ARQ.getContext().isDefined(ARQ.optimization) && !ARQ.getContext().isTrue(ARQ.optimization);
            System.out.printf("jdk=%s triples=%d strict=%s optimizerOff=%s valueExtensions=%s%n",
                    Runtime.version(),model.size(),ARQ.isStrictMode(),optimizerOff,SystemARQ.ValueExtensions);
            if (model.size()!=11748 || !ARQ.isStrictMode() || !optimizerOff || SystemARQ.ValueExtensions)
                throw new IllegalStateException("unexpected graph or ARQ settings");
            var jobs = Files.readAllLines(input.resolve("queries.tsv"));
            if (jobs.size()!=15 && jobs.size()!=35) throw new IllegalArgumentException("query census");
            var seen = new HashSet<String>();
            status.write("name\tstatus\n");
            for (String row : jobs) {
                var pair = row.split("\t",-1);
                if (pair.length!=2 || !pair[0].matches("[qx][0-9]{2}") || !seen.add(pair[0]))
                    throw new IllegalArgumentException("bad query label");
                var name = pair[0];
                var state = "ok";
                try {
                    var q = QueryFactory.create(pair[1], Syntax.syntaxSPARQL_11);
                    if (!q.isSelectType() || q.hasDatasetDescription()) throw new IllegalArgumentException("unexpected query");
                    System.out.printf("name=%s syntax=%s%n",name,q.getSyntax());
                    try (var stream = new BufferedOutputStream(Files.newOutputStream(
                                output.resolve(name+".json"),StandardOpenOption.CREATE_NEW));
                         var exec = QueryExecution.model(model).query(q).timeout(60,TimeUnit.SECONDS).build()) {
                        ResultSetFormatter.outputAsJSON(stream,exec.execSelect());
                    }
                } catch (RuntimeException failure) {
                    state = failure.getClass().getName();
                    failures++;
                    failure.printStackTrace(System.err);
                }
                status.write(name+"\t"+state+"\n");
                status.flush();
            }
            if (failures != 0 || model.size()!=11748) throw new IllegalStateException("inspect retained partial outputs");
        } finally {
            model.close();
        }
    }
}
