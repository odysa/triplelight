import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import java.io.BufferedInputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.security.DigestInputStream;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.apache.jena.Jena;
import org.apache.jena.graph.Node;
import org.apache.jena.query.QueryExecution;
import org.apache.jena.query.QueryFactory;
import org.apache.jena.query.Syntax;
import org.apache.jena.rdf.model.Model;
import org.apache.jena.rdf.model.ModelFactory;
import org.apache.jena.riot.Lang;
import org.apache.jena.riot.RDFParser;
import org.apache.jena.riot.system.ErrorHandlerFactory;
import org.apache.jena.sparql.core.Var;

/** One offline JVM, one fresh in-memory default model per scale, no reference answers. */
public final class SlimJena {
    private static final Gson JSON = new GsonBuilder().disableHtmlEscaping().create();
    private static final HexFormat HEX = HexFormat.of();

    private record Engine(String kind, String jena, int jdk, int processors) {}
    private record Graph(String kind, String scale, String sha256, long triples) {}
    private record Head(List<String> vars) {}
    private record Term(String type, String value, String datatype) {}
    private record Results(List<Map<String, Term>> bindings) {}
    private record Body(Head head, Results results) {}
    private record Answer(String kind, String scale, String id, String query_sha256,
                          int rows, Body body) {}
    private record Failure(String kind, String scale, String id, String reason) {}

    private static void emit(Object record) {
        System.out.println(JSON.toJson(record));
        if (System.out.checkError()) {
            throw new IllegalStateException("output error");
        }
    }

    private static void require(boolean condition, String message) {
        if (!condition) throw new IllegalArgumentException(message);
    }

    private static Term term(Node node) {
        require(node != null, "unbound variable");
        if (node.isURI()) return new Term("uri", node.getURI(), null);
        require(node.isLiteral(), "unexpected term kind");
        require(node.getLiteralLanguage().isEmpty() && node.getLiteralBaseDirection() == null,
                "unexpected language or direction");
        String datatype = node.getLiteralDatatypeURI();
        require(datatype != null && !datatype.isEmpty(), "missing datatype");
        return new Term("literal", node.getLiteralLexicalForm(), datatype);
    }

    private static Body evaluate(Model model, String source) {
        var query = QueryFactory.create(source, Syntax.syntaxSPARQL_11);
        require(query.isSelectType() && !query.hasDatasetDescription(), "need local SELECT");
        try (var execution = QueryExecution.create(query, model)) {
            var result = execution.execSelect();
            var names = List.copyOf(result.getResultVars());
            require(names.equals(query.getResultVars()) && !names.isEmpty()
                    && new HashSet<>(names).size() == names.size(), "projection mismatch");
            var rows = new ArrayList<Map<String, Term>>();
            while (result.hasNext()) {
                var binding = result.nextBinding();
                require(binding.size() == names.size(), "binding width");
                var row = new LinkedHashMap<String, Term>();
                for (String name : names) {
                    row.put(name, term(binding.get(Var.alloc(name))));
                }
                rows.add(row);
            }
            return new Body(new Head(names), new Results(rows));
        }
    }

    private static void graph(Model model, Path path, String scale) throws Exception {
        MessageDigest sha = MessageDigest.getInstance("SHA-256");
        try (var stream = new DigestInputStream(
                new BufferedInputStream(Files.newInputStream(path)), sha)) {
            RDFParser.source(stream).lang(Lang.NTRIPLES).strict(true).checking(true)
                    .errorHandler(ErrorHandlerFactory.errorHandlerStrict).parse(model);
        }
        emit(new Graph("graph", scale, HEX.formatHex(sha.digest()), model.size()));
    }

    private static int check(Path directory, String scale) throws Exception {
        List<Path> queries;
        try (var stream = Files.list(directory.resolve("queries"))) {
            queries = stream.sorted().toList();
        }
        require(queries.size() == 16, "wrong query count");
        Model model = ModelFactory.createDefaultModel();
        int errors = 0;
        try {
            graph(model, directory.resolve("graph.nt"), scale);
            for (Path query : queries) {
                String file = query.getFileName().toString();
                require(file.matches("q[0-9]{2}_[a-z0-9_]+[.]rq")
                        && Files.isRegularFile(query, LinkOption.NOFOLLOW_LINKS), "bad query file");
                String id = file.substring(0, file.length() - 3);
                try {
                    byte[] raw = Files.readAllBytes(query);
                    String sha = HEX.formatHex(MessageDigest.getInstance("SHA-256").digest(raw));
                    var body = evaluate(model, new String(raw, StandardCharsets.UTF_8));
                    emit(new Answer("answer", scale, id, sha, body.results().bindings().size(), body));
                } catch (Exception ex) {
                    emit(new Failure("error", scale, id, ex.getClass().getName()));
                    ex.printStackTrace(System.err);
                    errors++;
                }
            }
        } finally {
            model.close();
        }
        return errors;
    }

    public static void main(String[] args) {
        require(args.length == 1, "expected fixture root");
        var engine = new Engine("engine", Jena.VERSION, Runtime.version().feature(),
                                Runtime.getRuntime().availableProcessors());
        emit(engine);
        require("5.4.0".equals(engine.jena()) && engine.jdk() == 21 && engine.processors() == 1,
                "unexpected runtime");
        int errors = 0;
        for (String scale : List.of("small", "full")) {
            try {
                errors += check(Path.of(args[0], scale), scale);
            } catch (Exception ex) {
                emit(new Failure("error", scale, "load", ex.getClass().getName()));
                ex.printStackTrace(System.err);
                errors++;
            }
        }
        if (errors != 0) System.exit(1);
    }
}
