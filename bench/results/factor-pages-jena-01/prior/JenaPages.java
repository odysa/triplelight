import java.io.ByteArrayInputStream;
import java.nio.ByteBuffer;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.*;
import java.util.concurrent.TimeUnit;
import static java.nio.charset.StandardCharsets.UTF_8;
import org.apache.jena.Jena;
import org.apache.jena.graph.Node;
import org.apache.jena.query.*;
import org.apache.jena.rdf.model.*;
import org.apache.jena.riot.*;
import org.apache.jena.riot.resultset.ResultSetLang;
import org.apache.jena.riot.system.ErrorHandlerFactory;

/** Two complete reduced BGPs. No query text, endpoint or answer filter from a caller. */
public final class JenaPages {
    static final List<String> VARS = List.of("x1", "x2", "x3");

    static void require(boolean ok, String label) {
        if (!ok) throw new IllegalArgumentException(label);
    }

    static String sha(byte[] data) throws Exception {
        return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(data));
    }

    static boolean exact(Node a, Node b) {
        if (a == null || b == null || !a.equals(b)) return false;
        if (a.isURI()) return b.isURI() && a.getURI().equals(b.getURI());
        return a.isLiteral() && b.isLiteral()
            && a.getLiteralLexicalForm().equals(b.getLiteralLexicalForm())
            && a.getLiteralLanguage().equals(b.getLiteralLanguage())
            && Objects.equals(a.getLiteralDatatypeURI(), b.getLiteralDatatypeURI());
    }

    static ResultSet parse(byte[] data) {
        return ResultSetMgr.read(new ByteArrayInputStream(data), ResultSetLang.RS_JSON);
    }

    // Exact RDF identity, even for lexically different terms with equal numeric value.
    static Node control(String type, String value, String extra) {
        String body = "{\"head\":{\"vars\":[\"v\"]},\"results\":{\"bindings\":[{\"v\":{\"type\":\""
            + type + "\",\"value\":\"" + value + "\"" + extra + "}}]}}";
        return parse(body.getBytes(UTF_8)).nextBinding().get(org.apache.jena.sparql.core.Var.alloc("v"));
    }

    static void controls() {
        String iri = "https://example.org/x";
        String base = ",\"datatype\":\"http://www.w3.org/2001/XMLSchema#";
        Node resource = control("uri", iri, "");
        Node one = control("literal", "1", base+"integer\"");
        Node english = control("literal", "x", ",\"xml:lang\":\"en\"");
        require(exact(resource, control("uri",iri,"")) && exact(one, control("literal","1",base+"integer\"")), "positive");
        require(!exact(resource, control("literal",iri,"")), "literal as IRI");
        require(!exact(resource, control("uri",iri+"/","")), "different IRI");
        require(!exact(resource, control("bnode","x","")), "blank");
        require(!exact(resource, null), "unbound");
        require(!exact(one, control("literal","01",base+"integer\"")), "lexical form");
        require(!exact(one, control("literal","1",base+"int\"")), "integer datatype");
        require(!exact(one, control("literal","1","")), "missing datatype");
        require(!exact(english, control("literal","x",",\"xml:lang\":\"fr\"")), "language");
        System.out.println("controls\t8");
    }

    static List<Node> vocabulary(Model model) {
        var terms = new HashSet<Node>();
        model.listStatements().forEachRemaining(s -> {
            terms.add(s.getSubject().asNode());
            terms.add(s.getObject().asNode());
        });
        require(terms.size() == 1539 && terms.stream().allMatch(Node::isURI), "domain");
        var sorted = new ArrayList<>(terms);
        sorted.sort(Comparator.comparing(n -> n.getURI() + ">"));
        return sorted;
    }

    // Three fixed-width fields per tuple. Sorting non-negative longs implements
    // the declared physical order once domain terms are ranked by N-Triples text.
    static long[][] join(Model model, List<Node> terms, int id) throws Exception {
        String pred = "http://www.wikidata.org/prop/direct/P";
        String text = "SELECT ?x1 ?x2 ?x3 WHERE { ?x1 <"+pred+"106> ?x2 . ?x3 <"
                    +pred+(id == 155 ? 106 : 279)+"> ?x2 . }";
        Query query = QueryFactory.create(text, Syntax.syntaxSPARQL_11);
        Map<Node, Integer> ranks = new HashMap<>();
        for (int i=0; i<terms.size(); i++) ranks.put(terms.get(i), i);
        int n = id == 155 ? 269734 : 28481;
        long[][] answers = new long[2][n];
        int at = 0;
        try (QueryExecution execution = QueryExecution.model(model).query(query).timeout(90, TimeUnit.SECONDS).build()) {
            var rows = execution.execSelect();
            require(VARS.equals(rows.getResultVars()), "BGP columns");
            while (rows.hasNext()) {
                var row = rows.nextSolution();
                long x = ranks.get(row.get("x1").asNode());
                long y = ranks.get(row.get("x2").asNode());
                long z = ranks.get(row.get("x3").asNode());
                require(at < n, "too many joins");
                answers[0][at] = (x<<40) | (y<<20) | z;
                answers[1][at] = (z<<40) | (y<<20) | x;
                at++;
            }
        }
        require(at == n, "incomplete BGP");
        for (int side=0; side<2; side++) {
            Arrays.sort(answers[side]);
            var buf = ByteBuffer.allocate(8*n);
            for (long v : answers[side]) buf.putLong(v);
            System.out.println("join\t"+id+"\t"+side+"\t"+n+"\t"+sha(buf.array()));
        }
        return answers;
    }

    static void verify(Path root, List<Node> terms, int i, int side, long[] rows, int start) throws Exception {
        var bytes = Files.readAllBytes(root.resolve(i+"-"+side+".srj"));
        var result = parse(bytes);
        require(VARS.equals(result.getResultVars()), "response columns");
        int n = Math.min(127, rows.length-start);
        require(start >= 0 && n >= 0, "reduced offset");
        StringBuilder lex = new StringBuilder();
        for (int k=0; k<n; k++) {
            var row = result.nextSolution();
            long packed = rows[start+k];
            for (int j=0; j<3; j++) {
                int shift = 20*(side==0 ? 2-j : j);
                Node wanted = terms.get((int)((packed >>> shift)&0xfffff));
                var value = row.get(VARS.get(j));
                require(value != null && exact(wanted, value.asNode()), "RDF term mismatch");
                lex.append(wanted.getURI()).append(j==2 ? '\n' : '\t');
            }
        }
        require(!result.hasNext(), "extra answer");
        System.out.println("page\t"+i+"\t"+side+"\t"+n+"\t"+sha(bytes)+"\t"+sha(lex.toString().getBytes(UTF_8)));
    }

    public static void main(String[] args) throws Exception {
        ARQ.setStrictMode();
        require(ARQ.isStrictMode() && Jena.VERSION.equals("5.4.0"), "strict Jena 5.4.0 required");
        require(Runtime.version().feature()==21 && Runtime.getRuntime().availableProcessors()==1, "single CPU JDK 21");
        System.out.println("arq\t"+Jena.VERSION+"\tstrict");
        Path root = Path.of(args[0]);
        byte[] nt = Files.readAllBytes(root.resolve("witness.nt"));
        Model model = ModelFactory.createModelSameTerm();
        RDFParser.source(new ByteArrayInputStream(nt)).lang(Lang.NTRIPLES).strict(true)
            .checking(true).errorHandler(ErrorHandlerFactory.errorHandlerStrict).parse(model);
        var terms = vocabulary(model);
        require(model.size() == 1531, "graph size");
        System.out.println("witness\t"+model.size()+"\t"+terms.size()+"\t"+sha(nt));
        var a = join(model, terms, 155);
        var b = join(model, terms, 158);
        int i=0;
        for (String line : Files.readAllLines(root.resolve("schedule.tsv"))) {
            String[] f = line.split("\t");
            require(f.length==4 && (f[0].equals("155") || f[0].equals("158")), "case");
            long[][] outputs = f[0].equals("155") ? a : b;
            for (int side=0; side<2; side++)
                verify(root, terms, i, side, outputs[side], Integer.parseInt(f[2+side]));
            i++;
        }
        require(i == 13, "missing case");
        controls();
        model.close();
    }
}
