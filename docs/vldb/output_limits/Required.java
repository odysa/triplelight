import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.util.Set;
import java.util.TreeSet;
import org.apache.jena.graph.Node;
import org.apache.jena.query.QueryFactory;
import org.apache.jena.query.Syntax;
import org.apache.jena.sparql.core.TriplePath;
import org.apache.jena.sparql.syntax.Element;
import org.apache.jena.sparql.syntax.ElementGroup;
import org.apache.jena.sparql.syntax.ElementOptional;
import org.apache.jena.sparql.syntax.ElementPathBlock;
import org.apache.jena.sparql.syntax.ElementTriplesBlock;

/** Mark projected variables supplied by a required triple or path in a SELECT * group. */
public final class Required {
    private final Set<String> variables = new TreeSet<>();
    private final Set<String> required = new TreeSet<>();

    private void term(Node term, boolean mandatory) {
        if (!term.isVariable()) return;
        String name = term.getName();
        if (!name.matches("x[0-9]+")) throw new IllegalArgumentException("unexpected column");
        variables.add(name);
        if (mandatory) required.add(name);
    }

    private void add(TriplePath path, boolean mandatory) {
        term(path.getSubject(), mandatory);
        if (path.isTriple()) term(path.getPredicate(), mandatory);
        term(path.getObject(), mandatory);
    }

    private void visit(Element node, boolean mandatory) {
        if (node instanceof ElementGroup group) {
            for (var element : group.getElements()) visit(element, mandatory);
        } else if (node instanceof ElementOptional opt) {
            visit(opt.getOptionalElement(), false);
        } else if (node instanceof ElementPathBlock paths) {
            paths.patternElts().forEachRemaining(t -> add(t, mandatory));
        } else if (node instanceof ElementTriplesBlock triples) {
            triples.patternElts().forEachRemaining(t -> add(new TriplePath(t), mandatory));
        } else {
            throw new IllegalArgumentException("unexpected element");
        }
    }

    private String inspect(String text) {
        var query = QueryFactory.create(text, Syntax.syntaxSPARQL_11);
        if (!query.isSelectType() || !query.isQueryResultStar() || query.isDistinct() || query.isReduced()
                || query.hasLimit() || query.hasOrderBy() || query.hasOffset() || query.hasValues()
                || query.hasHaving() || query.hasAggregators() || query.hasGroupBy() || query.hasDatasetDescription()) {
            throw new IllegalArgumentException("unexpected query form");
        }
        visit(query.getQueryPattern(), true);
        if (!variables.equals(new TreeSet<>(query.getResultVars()))) {
            throw new IllegalArgumentException("inconsistent output variables");
        }
        return String.join(",", variables) + "|" + String.join(",", required);
    }

    public static void main(String[] args) throws Exception {
        PrintStream answers = System.out;
        System.setOut(new PrintStream(OutputStream.nullOutputStream()));
        try (var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8))) {
            for (String text; (text = input.readLine()) != null;) {
                answers.println(new Required().inspect(text));
            }
        }
    }
}
