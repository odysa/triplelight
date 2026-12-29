// Source-only reference for a future, local JDK 21 and Apache Jena ARQ 5.4.0 run.
// Read only the graph and registered page queries. Verify digests separately.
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

public final class PageReplay {
    private static final List<String> HEAD = List.of("action", "event", "x", "y");
    private static final String NT = "43d6bc928e136917a74c47ce17a670d1c0085786afa57a259a48562671f439d4";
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
        private String[] last;

        Rows() throws Exception {
            digest = MessageDigest.getInstance("SHA-256");
        }

        // All four columns are fixed-width ASCII IRIs in this fixture.
        private static int compare(String[] a, String[] b, boolean interleave) {
            if (interleave) {
                int order = a[0].compareTo(b[0]);
                if (order == 0) order = b[3].compareTo(a[3]);
                if (order == 0) order = a[2].compareTo(b[2]);
                if (order == 0) order = b[1].compareTo(a[1]);
                return order;
            }
            for (int i = 0; i < a.length; i++) {
                int order = a[i].compareTo(b[i]);
                if (order != 0) return order;
            }
            return 0;
        }

        void read(Model graph, String name, String query) {
            strict();
            boolean duplicate = name.endsWith("--duplicate");
            boolean interleave = name.endsWith("--interleave");
            var head = duplicate ? List.of("action", "event") : HEAD;
            var parsed = QueryFactory.create(query, Syntax.syntaxSPARQL_11);
            require(parsed.isSelectType() && !parsed.hasDatasetDescription(), "local SELECT required");
            try (var run = QueryExecution.model(graph).query(parsed)
                    .timeout(180, TimeUnit.SECONDS).build()) {
                var answers = run.execSelect();
                require(head.equals(answers.getResultVars()), "projection");
                while (answers.hasNext()) {
                    var solution = answers.nextSolution();
                    var row = new String[head.size()];
                    for (int i = 0; i < head.size(); ++i) {
                        var value = solution.get(head.get(i));
                        require(value != null && value.isURIResource(), "unbound or non-IRI term");
                        String uri = value.asResource().getURI();
                        require(uri.indexOf('\t') < 0 && uri.indexOf('\n') < 0 && uri.indexOf('\r') < 0,
                                "invalid lexical form");
                        row[i] = uri;
                    }
                    if (last != null) {
                        int order = compare(last, row, interleave);
                        require(order < 0 || (duplicate && order == 0), "page ordering or uniqueness");
                    }
                    digest.update((String.join("\t", row) + "\n").getBytes(StandardCharsets.UTF_8));
                    last = row;
                    count++;
                }
            }
        }
    }

    public static void main(String[] args) throws Exception {
        require(args.length == 3 && Runtime.version().feature() == 21,
                "use JDK 21 with arguments KIT WORK_NT FRESH_RESULT");
        Path arq = version(), kit = Path.of(args[0]), graph = Path.of(args[1]);
        Path requests = kit.resolve("requests.tsv");
        require(NT.equals(sha(graph)), "graph digest");
        String input = sha(requests);
        int count = switch (input) {
            case "d5f9e11a6b347a62fcc331565c0b2154b8af0adc7a1baebff9789d314cb2da2f" -> 320;
            case "ec689401fbae8c5bbe27a63a553310670c845794331b8e353d14f0c43753dc3d" -> 160;
            case "abac5c1e85a27eec3c53516c971c3fa52fc1b0842f21ecc0395c9e4c9f8f9313" -> 160;
            default -> throw new IllegalArgumentException("request digest");
        };
        var work = Files.readAllLines(requests);
        require(work.size() == count, "request count");
        for (var line : work) {
            var req = line.split("\t", -1);
            require(req.length == 2 && req[0].matches("[A-Za-z0-9_-]+"), "request layout");
            Path rq = kit.resolve("queries").resolve(req[0] + ".rq");
            require(!Files.isSymbolicLink(rq) && Files.readString(rq).equals(req[1] + "\n"),
                    "query bytes " + req[0]);
        }
        Path out = Files.createDirectory(Path.of(args[2]));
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
                    + "optimizer=false valueExtensions=false requests=%s graph=%s%n",
                    Runtime.version(), sha(arq), model.size(), input, NT);
            log.write("name\tstatus\trows\tsha256\n");
            for (var line : work) {
                var req = line.split("\t", -1);
                var rows = new Rows();
                String state = "ok";
                try {
                    rows.read(model, req[0], req[1]);
                } catch (RuntimeException ex) {
                    state = ex.getClass().getName();
                    System.err.println("page failed " + req[0]);
                    ex.printStackTrace(System.err);
                    errors++;
                }
                String hash = HexFormat.of().formatHex(rows.digest.digest());
                log.write(req[0] + "\t" + state + "\t" + rows.count + "\t" + hash + "\n");
                log.flush();
            }
            strict();
            require(errors == 0 && model.size() == TRIPLES, "page or graph failure");
        } finally {
            model.close();
        }
        // Execution marker only. Compare the ordered results separately with verify.py.
        Files.writeString(out.resolve("complete"), "ARQ 5.4.0\t" + count + "\t" + sha(out.resolve("status.tsv"))
                + "\n", StandardOpenOption.CREATE_NEW);
    }
}
