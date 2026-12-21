import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.PrintStream;
import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import org.apache.jena.query.QueryFactory;
import org.apache.jena.query.Syntax;
import org.apache.jena.sparql.core.TriplePath;
import org.apache.jena.sparql.path.P_Alt;
import org.apache.jena.sparql.path.P_Inverse;
import org.apache.jena.sparql.path.P_OneOrMore1;
import org.apache.jena.sparql.path.P_Seq;
import org.apache.jena.sparql.path.P_ZeroOrMore1;
import org.apache.jena.sparql.path.P_ZeroOrOne;
import org.apache.jena.sparql.path.Path;
import org.apache.jena.sparql.syntax.Element;
import org.apache.jena.sparql.syntax.ElementGroup;
import org.apache.jena.sparql.syntax.ElementOptional;
import org.apache.jena.sparql.syntax.ElementPathBlock;

/** Evaluate the identity contribution of each mandatory path in a pinned positive group. */
public final class Identity {
    private final List<String> edges = new ArrayList<>();
    private boolean admitted = true;

    private static BigInteger weight(Path path) {
        if (path instanceof P_ZeroOrMore1 || path instanceof P_ZeroOrOne) return BigInteger.ONE;
        if (path instanceof P_OneOrMore1 plus) return weight(plus.getSubPath()).min(BigInteger.ONE);
        if (path instanceof P_Inverse inverse) return weight(inverse.getSubPath());
        if (path instanceof P_Seq seq) return weight(seq.getLeft()).multiply(weight(seq.getRight()));
        if (path instanceof P_Alt alt) return weight(alt.getLeft()).add(weight(alt.getRight()));
        return BigInteger.ZERO;
    }

    private void add(TriplePath t) {
        var left = t.getSubject();
        var right = t.getObject();
        var value = t.isTriple() ? BigInteger.ZERO : weight(t.getPath());
        if (value.signum() == 0 || !left.isVariable() || !right.isVariable()) {
            admitted = false;
            return;
        }
        edges.add(left.getName() + "," + right.getName() + "," + value);
    }

    private void group(Element element, boolean mandatory) {
        if (!(element instanceof ElementGroup group)) throw new IllegalArgumentException("unexpected group");
        boolean optional = false;
        for (var n : group.getElements()) {
            if (n instanceof ElementOptional extension) {
                optional = true;
                group(extension.getOptionalElement(), false);
            } else if (n instanceof ElementPathBlock block && !optional) {
                if (mandatory) block.patternElts().forEachRemaining(this::add);
            } else {
                throw new IllegalArgumentException("unexpected element");
            }
        }
    }

    private String inspect(String text) {
        var q = QueryFactory.create(text, Syntax.syntaxSPARQL_11);
        if (!q.isSelectType() || !q.isQueryResultStar() || q.isDistinct() || q.isReduced()
                || q.hasLimit() || q.hasOffset() || q.hasOrderBy() || q.hasDatasetDescription()
                || q.hasGroupBy() || q.hasHaving() || q.hasAggregators() || q.hasValues()) {
            throw new IllegalArgumentException("unexpected query form");
        }
        group(q.getQueryPattern(), true);
        return admitted && !edges.isEmpty() ? String.join(" ", edges) : "-";
    }

    public static void main(String[] args) throws Exception {
        PrintStream out = System.out;
        System.setOut(new PrintStream(OutputStream.nullOutputStream()));
        try (var reader = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8))) {
            for (String line; (line = reader.readLine()) != null;) {
                out.println(new Identity().inspect(line));
            }
        }
    }
}
