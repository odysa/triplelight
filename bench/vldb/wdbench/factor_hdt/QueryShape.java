import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.apache.jena.graph.Node;
import org.apache.jena.graph.Triple;
import org.apache.jena.query.QueryFactory;
import org.apache.jena.query.Syntax;
import org.apache.jena.sparql.core.Var;
import org.apache.jena.sparql.syntax.Element;
import org.apache.jena.sparql.syntax.ElementGroup;
import org.apache.jena.sparql.syntax.ElementOptional;
import org.apache.jena.sparql.syntax.ElementPathBlock;
import org.apache.jena.sparql.syntax.ElementTriplesBlock;

/** Independent ARQ syntax traversal. Never rewrite a path, a filter or a projection. */
record QueryShape(List<Var> columns, List<Component> components) {
    record Component(List<Triple> mandatory, List<List<Triple>> optional) {}

    private static void accept(boolean ok) {
        if (!ok) throw new UnsupportedOperationException("outside the certified fragment");
    }

    private static void triples(Element block, List<Triple> output) {
        if (block instanceof ElementPathBlock paths) {
            paths.patternElts().forEachRemaining(path -> {
                accept(path.isTriple());
                output.add(path.asTriple());
            });
        } else if (block instanceof ElementTriplesBlock plain) {
            plain.patternElts().forEachRemaining(output::add);
        } else {
            accept(false);
        }
    }

    private static Set<Node> variables(Triple atom) {
        var variables = new HashSet<Node>();
        accept(atom.getPredicate().isURI());
        for (var term : List.of(atom.getSubject(), atom.getObject())) {
            if (term.isVariable()) {
                accept(!Var.isBlankNodeVar(term));
                variables.add(term);
            } else {
                accept(term.isURI());
            }
        }
        accept(!variables.isEmpty());
        return variables;
    }

    private static Set<Node> names(List<Triple> atoms) {
        var result = new HashSet<Node>();
        for (var atom : atoms) result.addAll(variables(atom));
        return result;
    }

    static QueryShape parse(String text) {
        var query = QueryFactory.create(text, Syntax.syntaxSPARQL_11);
        accept(query.isSelectType() && query.isQueryResultStar() && !query.isDistinct() && !query.isReduced()
               && !query.hasLimit() && !query.hasOrderBy() && !query.hasOffset() && !query.hasValues()
               && !query.hasHaving() && !query.hasAggregators() && !query.hasGroupBy()
               && !query.hasDatasetDescription() && query.getQueryPattern() instanceof ElementGroup);
        var body = (ElementGroup) query.getQueryPattern();
        var mandatory = new ArrayList<Triple>();
        var optional = new ArrayList<List<Triple>>();
        for (var clause : body.getElements()) {
            if (clause instanceof ElementOptional right) {
                accept(right.getOptionalElement() instanceof ElementGroup);
                var atoms = new ArrayList<Triple>();
                for (var block : ((ElementGroup) right.getOptionalElement()).getElements()) triples(block, atoms);
                accept(!atoms.isEmpty());
                optional.add(atoms);
            } else {
                accept(optional.isEmpty());
                triples(clause, mandatory);
            }
        }
        int atoms = mandatory.size() + optional.stream().mapToInt(List::size).sum();
        accept(!mandatory.isEmpty() && !optional.isEmpty() && atoms <= 32);
        var columns = query.getResultVars().stream().map(Var::alloc).toList();
        var permanent = names(mandatory);
        var all = new HashSet<>(permanent);
        var factors = partition(mandatory);
        for (var group : optional) {
            var variables = names(group);
            var owners = factors.stream()
                .filter(part -> !Collections.disjoint(names(part.mandatory()), variables)).toList();
            accept(owners.size() == 1);
            for (var variable : variables) accept(permanent.contains(variable) || all.add(variable));
            owners.get(0).optional().add(group);
        }
        accept(all.equals(new HashSet<>(columns)));
        return new QueryShape(columns, factors);
    }

    // Only variable-disjoint mandatory components may multiply counts.
    // Each OPTIONAL shares variables with one such component and cannot
    // refer to a variable introduced by an earlier OPTIONAL.
    private static List<Component> partition(List<Triple> atoms) {
        var left = new ArrayList<>(atoms);
        var result = new ArrayList<Component>();
        while (!left.isEmpty()) {
            var found = new ArrayList<Triple>();
            found.add(left.remove(0));
            var seen = names(found);
            int before;
            do {
                before = left.size();
                var iterator = left.iterator();
                while (iterator.hasNext()) {
                    var next = iterator.next();
                    var connected = variables(next);
                    if (!Collections.disjoint(seen, connected)) {
                        iterator.remove();
                        found.add(next);
                        seen.addAll(connected);
                    }
                }
            } while (before != left.size());
            result.add(new Component(found, new ArrayList<>()));
        }
        return result;
    }
}
