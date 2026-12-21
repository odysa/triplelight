import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import org.apache.jena.graph.Node;
import org.apache.jena.graph.Triple;
import org.apache.jena.query.QueryFactory;
import org.apache.jena.query.QueryParseException;
import org.apache.jena.query.Syntax;
import org.apache.jena.sparql.syntax.Element;
import org.apache.jena.sparql.syntax.ElementGroup;
import org.apache.jena.sparql.syntax.ElementOptional;
import org.apache.jena.sparql.syntax.ElementPathBlock;

/** Recognize the original SELECT without evaluating it in ARQ. */
record SizeShape(List<Triple> required, List<List<Triple>> arms) {
    static final class Unsupported extends RuntimeException {
        Unsupported(String code) { super(code); }
    }

    static SizeShape parse(String text) {
        try {
            var q = QueryFactory.create(text, Syntax.syntaxSPARQL_11);
            if (!q.isSelectType() || !q.isQueryResultStar() || q.isDistinct() || q.isReduced()
                    || q.hasLimit() || q.hasOffset() || q.hasOrderBy() || q.hasDatasetDescription()
                    || q.hasGroupBy() || q.hasHaving() || q.hasAggregators() || q.hasValues())
                throw new Unsupported("projection");
            var required = new ArrayList<Triple>();
            var arms = new ArrayList<List<Triple>>();
            if (!(q.getQueryPattern() instanceof ElementGroup group))
                throw new Unsupported("pattern");
            flatten(group, required, arms);
            if (required.isEmpty()) throw new Unsupported("unanchored");
            return new SizeShape(List.copyOf(new LinkedHashSet<>(required)), List.copyOf(arms));
        } catch (QueryParseException e) {
            throw new Unsupported("parse");
        }
    }

    // Accept only a BGP followed by flat OPTIONALs. A leading group may
    // bracket the entire BGP or left operand, never a trailing mixed join.
    private static void flatten(ElementGroup group, List<Triple> atoms, List<List<Triple>> arms) {
        for (Element elem : group.getElements()) {
            if (elem instanceof ElementGroup nested && atoms.isEmpty()) {
                flatten(nested, atoms, arms);
            } else if (elem instanceof ElementPathBlock block && (arms == null || arms.isEmpty())) {
                var it = block.patternElts();
                while (it.hasNext()) {
                    var path = it.next();
                    if (!path.isTriple()) throw new Unsupported("path");
                    var t = path.asTriple();
                    for (Node term : List.of(t.getSubject(), t.getPredicate(), t.getObject())) {
                        if (!term.isVariable() && !term.isURI()) throw new Unsupported("constant");
                    }
                    atoms.add(t);
                }
            } else if (arms != null && !atoms.isEmpty() && elem instanceof ElementOptional opt
                    && opt.getOptionalElement() instanceof ElementGroup child) {
                var right = new ArrayList<Triple>();
                flatten(child, right, null);
                if (right.isEmpty()) throw new Unsupported("empty_arm");
                arms.add(List.copyOf(new LinkedHashSet<>(right)));
            } else {
                throw new Unsupported("algebra");
            }
        }
    }

    record Star(Node center, List<Triple> required, List<List<Triple>> arms) {
        Star(Node center) { this(center, new ArrayList<>(), new ArrayList<>()); }
    }

    List<Star> stars() {
        Map<Node, Star> bySubject = new LinkedHashMap<>();
        for (Triple t : required) {
            bySubject.computeIfAbsent(t.getSubject(), Star::new).required().add(t);
        }
        for (var arm : arms) {
            var star = bySubject.get(arm.get(0).getSubject());
            if (star == null || arm.stream().anyMatch(t -> !t.getSubject().equals(star.center())))
                throw new Unsupported("arm_join");
            star.arms().add(arm);
        }
        // A leaf variable is local to exactly one triple. Its count can
        // multiply independently. An explicit self-loop is a filter.
        var names = new HashSet<>(bySubject.keySet());
        for (Star star : bySubject.values()) {
            var atoms = new ArrayList<>(star.required());
            star.arms().forEach(atoms::addAll);
            for (Triple t : atoms) {
                if (t.getPredicate().isVariable() && !names.add(t.getPredicate()))
                    throw new Unsupported("predicate_join");
                if (t.getObject().isVariable() && !t.getObject().equals(star.center())
                        && !names.add(t.getObject()))
                    throw new Unsupported("leaf_join");
            }
        }
        return List.copyOf(bySubject.values());
    }
}
