import java.io.BufferedInputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.security.DigestInputStream;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.List;
import java.util.concurrent.TimeUnit;
import org.apache.jena.Jena;
import org.apache.jena.query.ARQ;
import org.apache.jena.query.QueryCancelledException;
import org.apache.jena.query.QueryExecution;
import org.apache.jena.query.QueryFactory;
import org.apache.jena.query.ResultSetFormatter;
import org.apache.jena.query.Syntax;
import org.apache.jena.rdf.model.Model;
import org.apache.jena.rdf.model.ModelFactory;
import org.apache.jena.riot.Lang;
import org.apache.jena.riot.RDFParser;
import org.apache.jena.riot.system.ErrorHandler;
import org.apache.jena.riot.system.ErrorHandlerFactory;

/** Pinned local SELECTs only. The JVM never receives any answer key. */
public final class UnionJena {
    private static void require(boolean ok, String why) {
        if (!ok) throw new IllegalArgumentException(why);
    }

    private static String digest(byte[] bytes) throws Exception {
        return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
    }

    private static void emit(String... fields) {
        System.out.println(String.join("\t", fields));
        if (System.out.checkError()) throw new IllegalStateException("ledger write error");
    }

    private static final class Warnings implements ErrorHandler {
        private static final java.util.regex.Pattern KNOWN = java.util.regex.Pattern.compile(
                "Bad IRI: <urn:u:[A-Za-z0-9_-]+> Code: 61/SCHEME_PATTERN_MATCH_FAILED in PATH: "
                + "The scheme specific syntax rules are violated\\.");
        private final boolean allow;
        private int count;

        Warnings(boolean allow) { this.allow = allow; }

        public void warning(String message, long line, long column) {
            if (!allow || !KNOWN.matcher(message).matches()) {
                ErrorHandlerFactory.errorHandlerStrict.warning(message, line, column);
            }
            count++;
        }

        public void error(String message, long line, long column) {
            ErrorHandlerFactory.errorHandlerStrict.error(message, line, column);
        }

        public void fatal(String message, long line, long column) {
            ErrorHandlerFactory.errorHandlerStrict.fatal(message, line, column);
        }
    }

    private static void load(Path graph, Model model, Warnings handler) throws Exception {
        var hash = MessageDigest.getInstance("SHA-256");
        try (var stream = new DigestInputStream(new BufferedInputStream(Files.newInputStream(graph)), hash)) {
            RDFParser.source(stream).lang(Lang.NTRIPLES).strict(true).checking(true)
                    .errorHandler(handler).parse(model);
        }
        emit("graph", HexFormat.of().formatHex(hash.digest()), Long.toString(model.size()),
                Integer.toString(handler.count));
    }

    private static boolean select(Path queryFile, Model model, Path output) throws Exception {
        String file = queryFile.getFileName().toString();
        require(file.matches("[a-z0-9_]+[.]rq"), "bad input filename");
        String name = file.substring(0, file.length() - 3);
        byte[] queryBytes = Files.readAllBytes(queryFile);
        var answer = output.resolve(name + ".json");
        String status = "ok", failure = "-";
        try (OutputStream stream = Files.newOutputStream(answer, StandardOpenOption.CREATE_NEW)) {
            var query = QueryFactory.create(new String(queryBytes, StandardCharsets.UTF_8),
                    Syntax.syntaxSPARQL_11);
            require(query.isSelectType() && !query.hasDatasetDescription()
                    && !query.getResultVars().isEmpty(), "unexpected query shape");
            try (var execution = QueryExecution.model(model).query(query)
                    .timeout(60, TimeUnit.SECONDS).build()) {
                ResultSetFormatter.outputAsJSON(stream, execution.execSelect());
            }
        } catch (Exception | StackOverflowError error) {
            status = error instanceof QueryCancelledException ? "timeout" : "error";
            failure = error.getClass().getName();
            error.printStackTrace(System.err);
        }
        byte[] body = Files.readAllBytes(answer);
        emit("query", name, digest(queryBytes), status, digest(body), Integer.toString(body.length), failure);
        return status.equals("ok");
    }

    public static void main(String[] args) throws Exception {
        require(args.length == 3 && List.of("strict", "legacy").contains(args[2]),
                "expected input directory, output directory and IRI policy");
        ARQ.setStrictMode();
        String treatment = System.getProperty("treatment");
        switch (treatment) {
            case "strict": break;
            case "none": ARQ.enableOptimizer(false); break;
            case "noexpand": ARQ.setFalse(ARQ.optFilterExpandOneOf); break;
            case "noplace": ARQ.setFalse(ARQ.optFilterPlacement); break;
            case "both": ARQ.setFalse(ARQ.optFilterExpandOneOf); ARQ.setFalse(ARQ.optFilterPlacement); break;
            default: throw new IllegalArgumentException(treatment);
        }
        emit("treatment", treatment);
        var engine = Jena.VERSION;
        var jdk = Runtime.version().feature();
        var cpus = Runtime.getRuntime().availableProcessors();
        emit("engine", engine, Integer.toString(jdk), Integer.toString(cpus),
                Boolean.toString(ARQ.isStrictMode()));
        require(engine.equals("5.4.0") && jdk == 21 && cpus == 1 && ARQ.isStrictMode(), "unexpected runtime");
        var input = Path.of(args[0]);
        var output = Files.createDirectory(Path.of(args[1]));
        var model = ModelFactory.createModelSameTerm();
        int failures = 0;
        try {
            try {
                load(input.resolve("graph.nt"), model, new Warnings(args[2].equals("legacy")));
            } catch (org.apache.jena.riot.RiotException error) {
                emit("abort", error.getClass().getName());
                throw error;
            }
            try (var paths = Files.list(input.resolve("queries"))) {
                for (Path query : paths.sorted().toList()) {
                    if (!select(query, model, output)) failures++;
                }
            }
        } finally {
            model.close();
        }
        emit("end", Integer.toString(failures));
        if (failures != 0) System.exit(1);
    }
}
