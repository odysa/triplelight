import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HashSet;
import java.util.HexFormat;
import java.util.TreeSet;
import java.util.regex.Pattern;
import org.apache.jena.graph.Node;
import org.apache.jena.query.QueryFactory;
import org.apache.jena.query.QueryParseException;
import org.apache.jena.query.Syntax;
import org.apache.jena.sparql.core.TriplePath;
import org.apache.jena.sparql.path.P_Alt;
import org.apache.jena.sparql.path.P_Inverse;
import org.apache.jena.sparql.path.P_Link;
import org.apache.jena.sparql.path.P_OneOrMore1;
import org.apache.jena.sparql.path.P_Seq;
import org.apache.jena.sparql.path.P_ZeroOrMore1;
import org.apache.jena.sparql.path.P_ZeroOrOne;
import org.apache.jena.sparql.syntax.Element;
import org.apache.jena.sparql.syntax.ElementGroup;
import org.apache.jena.sparql.syntax.ElementOptional;
import org.apache.jena.sparql.syntax.ElementPathBlock;
import org.apache.jena.sparql.syntax.ElementTriplesBlock;
import org.rdfhdt.hdt.hdt.HDTManager;
import org.rdfhdt.hdt.triples.TripleID;

import static org.rdfhdt.hdt.enums.TripleComponentRole.OBJECT;
import static org.rdfhdt.hdt.enums.TripleComponentRole.PREDICATE;

/** Inspect numeric incidences and syntax only. No SPARQL evaluation or term output. */
public final class HdtSensitivity {
    private static String hash(String text) {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256").digest(text.getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(digest);
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    private String affected(String[] args) throws Exception {
        var objects = new HashSet<Long>();
        var seen = new HashSet<TripleID>();
        var predicates = new HashSet<Long>();
        var hashes = new TreeSet<String>();
        var old = new TreeSet<String>();
        try (var hdt = HDTManager.mapHDT(Path.of(args[0]))) {
            HdtIndex.load(hdt, Path.of(args[1]));
            var terms = hdt.getDictionary();
            var triples = hdt.getTriples();
            long subjects = Long.parseLong(args[3]);
            if (triples.getNumberOfElements() != Long.parseLong(args[2])
                    || (subjects > 0 && subjects != terms.getNsubjects())) {
                throw new IllegalArgumentException("unexpected HDT dimensions");
            }
            for (int i = anchored ? 5 : 4; i < args.length; i++) {
                long id = Long.parseLong(args[i]);
                if (id <= terms.getNshared() || id > terms.getNobjects() || !objects.add(id)) {
                    throw new IllegalArgumentException("expected distinct object-only IDs");
                }
                if (anchored) {
                    String term = terms.idToString(id, OBJECT).toString();
                    if (terms.stringToId(term, OBJECT) != id || !old.add(hash(term))) {
                        throw new IllegalStateException("ambiguous object");
                    }
                }
                var reverse = triples.search(new TripleID(0, 0, id));
                long remaining = reverse.estimatedNumResults();
                if (!reverse.hasNext()) throw new IllegalStateException("unused object");
                while (reverse.hasNext()) {
                    var hit = new TripleID(reverse.next());
                    var forward = triples.search(hit);
                    if (hit.getObject() != id || !seen.add(hit) || seen.size() > 56
                            || !forward.hasNext() || !forward.next().equals(hit) || forward.hasNext()) {
                        throw new IllegalStateException("inconsistent forward and reverse hit");
                    }
                    remaining--;
                    long p = hit.getPredicate();
                    if (predicates.add(p)) {
                        String term = terms.idToString(p, PREDICATE).toString();
                        if (terms.stringToId(term, PREDICATE) != p || !hashes.add(hash(term))) {
                            throw new IllegalStateException("ambiguous predicate");
                        }
                    }
                }
                if (remaining != 0) throw new IllegalStateException("inconsistent reverse count");
            }
        }
        if (objects.size() != 55 || seen.size() != 56) throw new IllegalStateException("wrong incidence counts");
        return objects.size() + " " + seen.size() + " " + String.join(" ", hashes)
            + (anchored ? " | " + String.join(" ", old) : "");
    }

    // Canonical, unambiguous tree representation shared only by specification
    // with the separate recursive-descent parser in sensitivity.py.
    private static final Pattern IRI = Pattern.compile("https?://[A-Za-z0-9./#:_-]+");
    private static final Pattern VAR = Pattern.compile("x[0-9]+");
    private static final class Excluded extends RuntimeException {}
    private final StringBuilder tree = new StringBuilder();
    private final boolean anchored;

    private HdtSensitivity(boolean anchored) {
        this.anchored = anchored;
    }

    private static String term(Node node, boolean predicate) {
        if (node.isURI() && IRI.matcher(node.getURI()).matches()) return "<" + node.getURI() + ">";
        if (!predicate && node.isVariable() && VAR.matcher(node.getName()).matches()) return "?" + node.getName();
        throw new Excluded();
    }

    private String path(org.apache.jena.sparql.path.Path p) {
        if (p instanceof P_Link link) return term(link.getNode(), true);
        if (p instanceof P_Seq seq) return "S(" + path(seq.getLeft()) + "," + path(seq.getRight()) + ")";
        if (p instanceof P_Alt alt) return "A(" + path(alt.getLeft()) + "," + path(alt.getRight()) + ")";
        if (p instanceof P_OneOrMore1 plus) return "P(" + path(plus.getSubPath()) + ")";
        if (anchored && p instanceof P_ZeroOrMore1 star) return "Z(" + path(star.getSubPath()) + ")";
        if (anchored && p instanceof P_ZeroOrOne single) return "Q(" + path(single.getSubPath()) + ")";
        if (p instanceof P_Inverse inv) return "I(" + path(inv.getSubPath()) + ")";
        throw new Excluded();
    }

    private void triple(TriplePath t) {
        String pred = t.isTriple() ? term(t.getPredicate(), true) : path(t.getPath());
        tree.append("T(").append(term(t.getSubject(), false)).append(",").append(pred)
            .append(",").append(term(t.getObject(), false)).append(")");
    }

    private void visit(Element element) {
        if (element instanceof ElementGroup group && !group.isEmpty()) {
            tree.append("{");
            for (var item : group.getElements()) visit(item);
            tree.append("}");
        } else if (element instanceof ElementOptional optional) {
            tree.append("O");
            visit(optional.getOptionalElement());
        } else if (element instanceof ElementPathBlock paths && !paths.isEmpty()) {
            paths.patternElts().forEachRemaining(this::triple);
        } else if (element instanceof ElementTriplesBlock triples && !triples.isEmpty()) {
            triples.patternElts().forEachRemaining(t -> triple(new TriplePath(t)));
        } else {
            throw new Excluded();
        }
    }

    private String inspect(String line) {
        var q = QueryFactory.create(line, Syntax.syntaxSPARQL_11);
        if (!q.isSelectType() || !q.isQueryResultStar() || q.isDistinct() || q.isReduced()
                || q.hasLimit() || q.hasOffset() || q.hasOrderBy() || q.hasDatasetDescription()
                || q.hasGroupBy() || q.hasHaving() || q.hasAggregators() || q.hasValues()) throw new Excluded();
        visit(q.getQueryPattern());
        return hash(tree.toString());
    }

    public static void main(String[] args) throws Exception {
        PrintStream out = System.out;
        System.setOut(new PrintStream(OutputStream.nullOutputStream()));
        boolean anchored = args[4].equals("--anchored");
        out.println(new HdtSensitivity(anchored).affected(args));
        var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        for (String line; (line = input.readLine()) != null;) {
            try {
                out.println(new HdtSensitivity(anchored).inspect(line));
            } catch (Excluded | QueryParseException e) {
                out.println("excluded");
            }
        }
    }
}
