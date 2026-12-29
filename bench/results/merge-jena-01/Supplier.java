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
import org.apache.jena.graph.Triple;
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
import org.apache.jena.riot.system.ErrorHandlerFactory;
import org.apache.jena.riot.system.StreamRDFBase;

/** Independent answer producer. No query results or engine code are inputs. */
public final class Supplier {
    private static final String GRAPH =
        "9f39847f0d8dd263991e47b8147121fe54b6a67e2aad1cc6f7a925b59fd23ca9";
    private static final String BSBM =
        "http://www4.wiwiss.fu-berlin.de/bizer/bsbm/v01/vocabulary/";
    private static final List<String> KEYS = List.of(
        "http://www.w3.org/1999/02/22-rdf-syntax-ns#type",
        BSBM + "productFeature", BSBM + "producer", BSBM + "country");
    private static final List<String> NAMES =
        List.of("types4", "feature7", "types3", "feature3");
    private static final List<String> QUERIES = List.of(
        "f4a99566a71085d935a5592a1ac6068709c3630749aa53916b94d2c310390a8c",
        "257cf2b2821a288cf4058fbf1d5671bb35c4799d1a846769c9a4070ec39382a9",
        "885d6756310eb1ba005299096e898b9f8e98c92e20cd4cc761382141fe62381b",
        "445f41121ff60109e1b426c07db7d8a76b2b8fc1bddd83078467601aec499667");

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

    // Each predicate in the four pinned queries is a constant in KEYS. Retain
    // every subject and object for those predicates, including irrelevant IRIs.
    private static void project(Model model) throws Exception {
        var hash = MessageDigest.getInstance("SHA-256");
        var graph = model.getGraph();
        long[] count = new long[KEYS.size()+1];
        try (var stream = new DigestInputStream(new BufferedInputStream(System.in), hash)) {
            RDFParser.source(stream).lang(Lang.NTRIPLES).strict(true).checking(true)
                .errorHandler(ErrorHandlerFactory.errorHandlerStrict).parse(new StreamRDFBase() {
                    @Override public void triple(Triple t) {
                        int col = KEYS.indexOf(t.getPredicate().getURI());
                        count[col+1]++;
                        if (col >= 0) graph.add(t);
                    }
                });
        }
        String seen = HexFormat.of().formatHex(hash.digest());
        emit("projection", seen, Long.toString(model.size()), java.util.Arrays.toString(count));
        require(seen.equals(GRAPH), "different uncompressed N-Triples bytes");
        require(java.util.Arrays.equals(count, new long[]{96800000, 880080, 2596000, 880000, 121000}),
                "unexpected predicate census");
        require(model.size() == 4477080L, "unexpected graph size");
    }

    private static boolean answer(int index, Path input, Path output, Model model)
            throws Exception {
        String name = NAMES.get(index);
        byte[] text = Files.readAllBytes(input.resolve(name + ".rq"));
        require(digest(text).equals(QUERIES.get(index)), "unexpected query");
        Path result = output.resolve(name + ".srj");
        String status = "ok", failure = "-";
        try (OutputStream stream = Files.newOutputStream(result, StandardOpenOption.CREATE_NEW)) {
            var q = QueryFactory.create(new String(text, StandardCharsets.UTF_8),
                    Syntax.syntaxSPARQL_11);
            require(q.isSelectType() && !q.hasDatasetDescription()
                    && q.getResultVars().equals(List.of("country", "products", "makers")),
                    "unexpected shape");
            try (var exec = QueryExecution.model(model).query(q)
                    .timeout(180, TimeUnit.SECONDS).build()) {
                ResultSetFormatter.outputAsJSON(stream, exec.execSelect());
            }
        } catch (Exception | StackOverflowError e) {
            status = e instanceof QueryCancelledException ? "timeout" : "error";
            failure = e.getClass().getName();
            e.printStackTrace(System.err);
        }
        byte[] body = Files.readAllBytes(result);
        emit("query", name, digest(text), status, digest(body), Integer.toString(body.length), failure);
        return status.equals("ok");
    }

    public static void main(String[] args) throws Exception {
        require(args.length == 2, "supply query and new answer directories");
        ARQ.setStrictMode();
        int jdk = Runtime.version().feature();
        int cpus = Runtime.getRuntime().availableProcessors();
        emit("engine", Jena.VERSION, Integer.toString(jdk), Integer.toString(cpus),
             Boolean.toString(ARQ.isStrictMode()));
        require(Jena.VERSION.equals("5.4.0") && jdk == 21 && cpus == 1 && ARQ.isStrictMode(),
                "unexpected runtime");
        Path input = Path.of(args[0]), output = Files.createDirectory(Path.of(args[1]));
        var model = ModelFactory.createModelSameTerm();
        int failures = 0;
        try {
            project(model);
            for (int i = 0; i < NAMES.size(); i++) {
                if (!answer(i, input, output, model)) failures++;
            }
        } finally {
            model.close();
        }
        emit("end", Integer.toString(failures));
        if (failures != 0) System.exit(1);
    }
}
