// Source-only reference for a future, local JDK 21 and Apache Jena ARQ 5.4.0 run.
// One default graph and one strict query per primary spelling. No per-ticket RPCs.
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.security.DigestInputStream;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.List;
import java.util.Properties;
import java.util.concurrent.TimeUnit;
import java.util.jar.JarFile;
import org.apache.jena.query.ARQ;
import org.apache.jena.query.QueryExecution;
import org.apache.jena.query.QueryFactory;
import org.apache.jena.query.Syntax;
import org.apache.jena.rdf.model.Model;
import org.apache.jena.rdf.model.ModelFactory;
import org.apache.jena.riot.Lang;
import org.apache.jena.riot.RDFDataMgr;
import org.apache.jena.sparql.SystemARQ;

public final class ActionReplay {
    private static final List<String> HEAD = List.of("action", "event", "x", "y");
    private static final String NT = "43d6bc928e136917a74c47ce17a670d1c0085786afa57a259a48562671f439d4";
    private static final String REQUESTS = "f84633bb32a59461d749bca3b94025de07a606723efa872fecc998cc913ee0fa";
    private static final String CHECKS = "fd52ba5b6e0d6a04d7423c18ce90dcbc5245ea451e5fc479ce6092c98ba861d4";
    private static final long TRIPLES = 258028L;

    private static void require(boolean yes, String error) {
        if (!yes) throw new IllegalStateException(error);
    }

    private static String sha(Path path) throws Exception {
        var md = MessageDigest.getInstance("SHA-256");
        try (var stream = new DigestInputStream(Files.newInputStream(path), md)) {
            stream.transferTo(OutputStream.nullOutputStream());
        }
        return HexFormat.of().formatHex(md.digest());
    }

    private static Path version() throws Exception {
        var src = ARQ.class.getProtectionDomain().getCodeSource().getLocation().toURI();
        var path = Path.of(src);
        require(path.getFileName().toString().equals("jena-arq-5.4.0.jar"), "ARQ jar");
        String v = ARQ.class.getPackage().getImplementationVersion();
        if (v == null) {
            try (var jar = new JarFile(path.toFile())) {
                var metadata = jar.getJarEntry("META-INF/maven/org.apache.jena/jena-arq/pom.properties");
                require(metadata != null, "ARQ version not verifiable");
                var p = new Properties();
                try (var in = jar.getInputStream(metadata)) { p.load(in); }
                v = p.getProperty("version");
            }
        }
        require("5.4.0".equals(v), "ARQ 5.4.0 required");
        return path;
    }

    private static void strict() {
        var ctx = ARQ.getContext();
        require(ARQ.isStrictMode() && ctx.isDefined(ARQ.optimization)
                && !ctx.isTrue(ARQ.optimization)
                && "false".equals(String.valueOf(SystemARQ.ValueExtensions)), "strict ARQ");
    }

    private static final class Rows {
        private final MessageDigest digest;
        private int count;
        private String last;

        Rows() throws Exception {
            digest = MessageDigest.getInstance("SHA-256");
        }

        void read(Model graph, String query) {
            strict();
            var parsed = QueryFactory.create(query, Syntax.syntaxSPARQL_11);
            require(parsed.isSelectType() && !parsed.hasDatasetDescription(), "local SELECT required");
            try (var run = QueryExecution.model(graph).query(parsed)
                    .timeout(180, TimeUnit.SECONDS).build()) {
                var answers = run.execSelect();
                require(HEAD.equals(answers.getResultVars()), "projection");
                while (answers.hasNext()) {
                    var solution = answers.nextSolution();
                    var b = new StringBuilder(96);
                    for (String col : HEAD) {
                        var value = solution.get(col);
                        require(value != null && value.isURIResource(), "unbound or non-IRI term");
                        String uri = value.asResource().getURI();
                        require(uri.indexOf('\t') < 0 && uri.indexOf('\n') < 0 && uri.indexOf('\r') < 0,
                                "invalid lexical form");
                        if (b.length() > 0) b.append('\t');
                        b.append(uri);
                    }
                    String row = b.append('\n').toString();
                    require(last == null || row.compareTo(last) > 0, "order or duplicate slot");
                    digest.update(row.getBytes(StandardCharsets.UTF_8));
                    last = row;
                    count++;
                }
            }
        }
    }

    public static void main(String[] args) throws Exception {
        require(args.length == 2 && Runtime.version().feature() == 21,
                "JDK 21, inputs and a fresh results directory required");
        Path arq = version(), inputs = Path.of(args[0]);
        Path graph = inputs.resolve("work.nt"), requests = inputs.resolve("requests.tsv");
        Path checks = inputs.resolve("checks.tsv");
        require(NT.equals(sha(graph)) && REQUESTS.equals(sha(requests))
                && CHECKS.equals(sha(checks)), "input pins");
        var work = Files.readAllLines(requests);
        var refs = Files.readAllLines(checks);
        require(work.size() == 160 && refs.size() == 161
                && refs.getFirst().equals("name\trows\tsha256"), "request count");
        Path out = Files.createDirectory(Path.of(args[1]));
        int errors = 0;
        var model = ModelFactory.createModelSameTerm();
        try (var log = Files.newBufferedWriter(out.resolve("status.tsv"), StandardOpenOption.CREATE_NEW)) {
            try (var data = Files.newInputStream(graph)) {
                RDFDataMgr.read(model, data, Lang.NTRIPLES);
            }
            require(model.size() == TRIPLES, "default graph size");
            ARQ.setStrictMode();
            strict();
            System.out.printf("jdk=%s ARQ=5.4.0 arq_sha256=%s triples=%d strict=true "
                    + "optimizer=false valueExtensions=false%n", Runtime.version(), sha(arq), model.size());
            log.write("name\tstatus\trows\tsha256\n");
            for (int i = 0; i < work.size(); ++i) {
                var req = work.get(i).split("\t", -1);
                var expected = refs.get(i + 1).split("\t", -1);
                require(req.length == 2 && expected.length == 3 && req[0].equals(expected[0]),
                        "request/reference alignment");
                var rows = new Rows();
                String state = "ok";
                try {
                    rows.read(model, req[1]);
                } catch (RuntimeException ex) {
                    state = ex.getClass().getName();
                    ex.printStackTrace(System.err);
                }
                String hash = HexFormat.of().formatHex(rows.digest.digest());
                if (state.equals("ok") && (rows.count != Integer.parseInt(expected[1])
                        || !hash.equals(expected[2]))) state = "mismatch";
                if (!state.equals("ok")) errors++;
                log.write(req[0] + "\t" + state + "\t" + rows.count + "\t" + hash + "\n");
                log.flush();
            }
            strict();
            require(errors == 0 && model.size() == TRIPLES, "answer or graph failure");
        } finally {
            model.close();
        }
        Files.writeString(out.resolve("complete"), "ARQ 5.4.0\t160\t" + sha(out.resolve("status.tsv"))
                + "\n", StandardOpenOption.CREATE_NEW);
    }
}
