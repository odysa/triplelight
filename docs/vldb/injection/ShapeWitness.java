import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.HexFormat;
import org.apache.jena.graph.Node;
import org.apache.jena.query.QueryFactory;
import org.apache.jena.query.Syntax;
import org.apache.jena.sparql.path.*;
import org.apache.jena.sparql.syntax.*;

/** Independent ARQ syntax check. No query, term or answer is printed. */
public final class ShapeWitness {
    private static String term(Node node) {
        if (node.isURI()) return "<" + node.getURI() + ">";
        if (node.isVariable()) return "?" + node.getName();
        throw new IllegalArgumentException("unexpected endpoint");
    }

    private static String path(Path p) {
        if (p instanceof P_Link x) return term(x.getNode());
        if (p instanceof P_Seq x) return "/ " + path(x.getLeft()) + " " + path(x.getRight());
        if (p instanceof P_Alt x) return "| " + path(x.getLeft()) + " " + path(x.getRight());
        if (p instanceof P_Inverse x) return "^ " + path(x.getSubPath());
        if (p instanceof P_ZeroOrMore1 x) return "* " + path(x.getSubPath());
        if (p instanceof P_OneOrMore1 x) return "+ " + path(x.getSubPath());
        if (p instanceof P_ZeroOrOne x) return "? " + path(x.getSubPath());
        if (p instanceof P_NegPropSet) return "!";
        throw new IllegalArgumentException("unexpected path");
    }

    private static boolean content(ElementGroup group, StringBuilder stream) {
        boolean first = true, tail = false;
        for (var part : group.getElements()) {
            if (first && part instanceof ElementGroup wrapper) {
                tail = content(wrapper, stream);
            } else if (!tail && part instanceof ElementPathBlock atoms && !atoms.isEmpty()) {
                atoms.patternElts().forEachRemaining(t -> {
                    stream.append(term(t.getSubject())).append(" ");
                    stream.append(t.isTriple() ? term(t.getPredicate()) : path(t.getPath())).append(" ");
                    stream.append(term(t.getObject())).append("\n");
                });
            } else if (!first && part instanceof ElementOptional optional
                       && optional.getOptionalElement() instanceof ElementGroup child) {
                tail = true;
                stream.append("{\n");
                content(child, stream);
                stream.append("}\n");
            } else throw new IllegalArgumentException("unexpected clause");
            first = false;
        }
        if (first) throw new IllegalArgumentException("empty group");
        return tail;
    }

    private static String read(String text) {
        var q = QueryFactory.create(text, Syntax.syntaxSPARQL_11);
        if (!q.isSelectType() || !q.isQueryResultStar() || q.isDistinct() || q.isReduced()
                || q.hasGroupBy() || q.hasHaving() || q.hasOrderBy() || q.hasLimit() || q.hasOffset()
                || q.hasValues() || q.hasDatasetDescription() || q.hasAggregators()
                || !(q.getQueryPattern() instanceof ElementGroup root))
            throw new IllegalArgumentException("unexpected query modifiers");
        var stream = new StringBuilder();
        content(root, stream);
        return stream.toString();
    }

    public static void main(String[] args) throws Exception {
        var reader = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        var sha = MessageDigest.getInstance("SHA-256");
        for (String line; (line = reader.readLine()) != null;) {
            byte[] body = read(line).getBytes(StandardCharsets.UTF_8);
            System.out.println(HexFormat.of().formatHex(sha.digest(body)));
        }
    }
}
