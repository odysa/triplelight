// Source-file launcher for an isolated, local JDK 21 and Apache Jena 5.4.0.
import java.io.OutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.security.DigestInputStream;
import java.security.MessageDigest;
import java.util.HashSet;
import java.util.HexFormat;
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

public final class CountReplay {
    private static final String ARQ_SHA = "216c4e5ce62690cd826465a7edd141b23b149afebada5418b99b8eecb14b2215";
    private static final String WORK = "87b6fdf27b9853f3b82189ab5c6969081f95655a5a3db2c4d3401a274f02813e";
    private static final int CASES = 27;

    private static long cardinality(String digest) {
        return switch (digest) {
            case "530351a9f4560994cd2c23939b583360fc998672cda4e1bf956b77ee79ae1d06" -> 1112L;
            case "dcb562f090bd1724ab718a750d1e0589ce0e99359ad8ab7b1a968bbdd35bd3eb" -> 14184L;
            default -> throw new IllegalStateException("unregistered graph");
        };
    }

    private static void require(boolean valid, String message) {
        if (!valid) throw new IllegalStateException(message);
    }

    private static String sha(Path path) throws Exception {
        var hash = MessageDigest.getInstance("SHA-256");
        try (var stream = new DigestInputStream(Files.newInputStream(path), hash)) {
            stream.transferTo(OutputStream.nullOutputStream());
        }
        return HexFormat.of().formatHex(hash.digest());
    }

    private static void strict() {
        var context = ARQ.getContext();
        require(ARQ.isStrictMode() && context.isDefined(ARQ.optimization)
                && !context.isTrue(ARQ.optimization)
                && "false".equals(String.valueOf(SystemARQ.ValueExtensions)), "strict mode");
    }

    public static void main(String[] args) throws Exception {
        require(args.length == 2, "usage: CountReplay DATA NEW_RESULT");
        var jar = Path.of(ARQ.class.getProtectionDomain().getCodeSource().getLocation().toURI());
        require(sha(jar).equals(ARQ_SHA), "Apache Jena ARQ 5.4.0 jar digest");
        var root = Path.of(args[0]);
        var graph = root.resolve("graph.nt");
        var requests = root.resolve("requests.tsv");
        var graphSHA = sha(graph);
        var triples = cardinality(graphSHA);
        require(sha(requests).equals(WORK), "unregistered requests");
        var jobs = Files.readAllLines(requests);
        var names = new HashSet<String>();
        require(jobs.size() == CASES, "case count");
        for (String line : jobs) {
            var pair = line.split("\t", -1);
            require(pair.length == 2 && pair[0].matches("[a-z0-9]+") && names.add(pair[0]), "case identity");
            var file = root.resolve("queries").resolve(pair[0] + ".rq");
            require(Files.readString(file).equals(pair[1] + "\n"), "case contents");
        }
        var out = Files.createDirectory(Path.of(args[1]));
        var answers = Files.createDirectory(out.resolve("answers"));
        var status = out.resolve("status.tsv");
        var model = ModelFactory.createModelSameTerm();
        int errors = 0;
        try (var log = Files.newBufferedWriter(status, StandardOpenOption.CREATE_NEW)) {
            log.write("name\tstatus\tbytes\tsha256\n");
            log.flush();
            try (var stream = Files.newInputStream(graph)) {
                RDFDataMgr.read(model, stream, Lang.NTRIPLES);
            }
            require(model.size() == triples, "default graph cardinality");
            ARQ.setStrictMode();
            strict();
            System.out.printf("JDK=%s ARQ=%s graph=%s requests=%s triples=%d%n",
                Runtime.version(), ARQ_SHA, graphSHA, WORK, model.size());
            for (String line : jobs) {
                var job = line.split("\t", -1);
                var path = answers.resolve(job[0] + ".json");
                String state = "ok";
                try (var stream = Files.newOutputStream(path, StandardOpenOption.CREATE_NEW)) {
                    strict();
                    var parsed = QueryFactory.create(job[1], Syntax.syntaxSPARQL_11);
                    require(parsed.isSelectType() && parsed.hasOrderBy() && !parsed.hasDatasetDescription(),
                            "local ordered SELECT only");
                    try (var run = QueryExecution.model(model).query(parsed).timeout(180, TimeUnit.SECONDS).build()) {
                        ResultSetFormatter.outputAsJSON(stream, run.execSelect());
                    }
                } catch (RuntimeException ex) {
                    state = ex.getClass().getName();
                    System.err.println("failed " + job[0] + " " + state);
                    ex.printStackTrace(System.err);
                    errors++;
                }
                log.write(job[0] + "\t" + state + "\t" + Files.size(path) + "\t" + sha(path) + "\n");
                log.flush();
            }
            strict();
            require(errors == 0 && model.size() == triples, "query or cardinality failure");
        } finally {
            model.close();
        }
        require(sha(graph).equals(graphSHA) && sha(requests).equals(WORK), "inputs changed");
        for (String line : jobs) {
            var job = line.split("\t", -1);
            var file = root.resolve("queries").resolve(job[0] + ".rq");
            require(Files.readString(file).equals(job[1] + "\n"), "case changed");
        }
        Files.writeString(out.resolve("complete"),
            "ARQ 5.4.0\t" + graphSHA + "\t" + WORK + "\t" + CASES + "\t" + sha(status) + "\n",
            StandardOpenOption.CREATE_NEW);
    }
}
