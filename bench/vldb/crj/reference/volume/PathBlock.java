import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.apache.jena.graph.Node;
import org.apache.jena.query.QueryFactory;
import org.apache.jena.query.QueryParseException;
import org.apache.jena.query.Syntax;
import org.apache.jena.sparql.path.*;
import org.apache.jena.sparql.syntax.ElementGroup;
import org.apache.jena.sparql.syntax.ElementPathBlock;

/** Parse one original SELECT. Alternatives and hidden sequence variables preserve bags. */
final class PathBlock {
    static final class Invalid extends RuntimeException {
        Invalid(String code) { super(code); }
    }

    enum Operation { DIRECT, STAR, PLUS, MAYBE }

    record Term(String iri, int slot) {
        boolean constant() { return iri != null; }
    }

    // A null predicate denotes a predicate variable private to one triple.
    record Step(String predicate, boolean inverse) {
        Step turn() { return new Step(predicate, !inverse); }
    }

    // A paired body has exactly two links, with at most one starred position.
    enum Pair {
        NONE, EXACT, LEADING, TRAILING;

        Pair turn() {
            return switch (this) {
                case LEADING -> TRAILING;
                case TRAILING -> LEADING;
                default -> this;
            };
        }
    }

    record Route(Operation kind, List<Step> choices, Pair pair) {
        Route(Operation kind, List<Step> choices) {
            this(kind, choices, Pair.NONE);
        }

        Route {
            if (pair != Pair.NONE && (choices.size() != 2 || (kind != Operation.STAR && kind != Operation.PLUS)))
                throw new IllegalArgumentException("invalid paired path");
        }

        boolean direct() { return kind == Operation.DIRECT; }
        Route turn() {
            if (pair == Pair.NONE) return new Route(kind, choices.stream().map(Step::turn).toList());
            return new Route(kind, List.of(choices.get(1).turn(), choices.get(0).turn()), pair.turn());
        }
    }

    record Atom(Term start, Route route, Term end) {
        Atom turn() { return new Atom(end, route.turn(), start); }
    }

    private final Map<Node, Term> named = new HashMap<>();
    private int next;

    private Term fresh() { return new Term(null, next++); }

    private Term endpoint(Node node) {
        if (node.isVariable()) return named.computeIfAbsent(node, k -> fresh());
        if (node.isURI()) return new Term(node.getURI(), -1);
        throw new Invalid("constant");
    }

    private static Step step(P_Link link, boolean inverse) {
        if (!link.getNode().isURI()) throw new Invalid("predicate");
        return new Step(link.getNode().getURI(), inverse);
    }

    private static void choices(Path path, boolean reverse, List<Step> result) {
        if (path instanceof P_Inverse p) choices(p.getSubPath(), !reverse, result);
        else if (path instanceof P_Alt p) {
            choices(p.getLeft(), reverse, result);
            choices(p.getRight(), reverse, result);
        } else if (path instanceof P_Link p) result.add(step(p, reverse));
        else throw new Invalid("nested");
    }

    private record Side(Step link, boolean star) {}

    private static Side side(Path path, boolean inverse, boolean star) {
        if (path instanceof P_Inverse p) return side(p.getSubPath(), !inverse, star);
        if (!star && path instanceof P_ZeroOrMore1 p) return side(p.getSubPath(), inverse, true);
        if (path instanceof P_Link p) return new Side(step(p, inverse), star);
        throw new Invalid("nested");
    }

    private static Route repetition(Operation kind, Path body) {
        if (body instanceof P_Inverse inverse) return repetition(kind, inverse.getSubPath()).turn();
        if (body instanceof P_Seq sequence && kind != Operation.MAYBE) {
            Side left = side(sequence.getLeft(), false, false), right = side(sequence.getRight(), false, false);
            if (left.star() && right.star()) throw new Invalid("nested");
            Pair pair = left.star() ? Pair.LEADING : right.star() ? Pair.TRAILING : Pair.EXACT;
            return new Route(kind, List.of(left.link(), right.link()), pair);
        }
        var links = new ArrayList<Step>();
        choices(body, false, links);
        return new Route(kind, List.copyOf(links));
    }

    private static List<List<Atom>> join(List<List<Atom>> a, List<List<Atom>> b) {
        if ((long)a.size() * b.size() > 64) throw new Invalid("width");
        var all = new ArrayList<List<Atom>>();
        for (var x : a) for (var y : b) {
            if (x.size() + y.size() > 32) throw new Invalid("width");
            var both = new ArrayList<>(x);
            both.addAll(y);
            all.add(List.copyOf(both));
        }
        return all;
    }

    private List<List<Atom>> lower(Term left, Path path, Term right) {
        if (path instanceof P_Inverse p) return lower(right, p.getSubPath(), left);
        if (path instanceof P_Seq p) {
            Term middle = fresh();
            return join(lower(left, p.getLeft(), middle), lower(middle, p.getRight(), right));
        }
        if (path instanceof P_Alt p) {
            var either = new ArrayList<>(lower(left, p.getLeft(), right));
            either.addAll(lower(left, p.getRight(), right));
            if (either.size() > 64) throw new Invalid("width");
            return either;
        }
        Route route;
        if (path instanceof P_Link p) {
            route = new Route(Operation.DIRECT, List.of(step(p, false)));
        } else {
            Operation kind;
            if (path instanceof P_ZeroOrMore1) kind = Operation.STAR;
            else if (path instanceof P_OneOrMore1) kind = Operation.PLUS;
            else if (path instanceof P_ZeroOrOne) kind = Operation.MAYBE;
            else throw new Invalid("operator");
            route = repetition(kind, ((P_Path1)path).getSubPath());
        }
        return List.of(List.of(new Atom(left, route, right)));
    }

    private static void variable(Map<Node, Integer> uses, Node node) {
        if (node != null && node.isVariable()) uses.merge(node, 1, Integer::sum);
    }

    static List<List<Atom>> parse(String text) {
        try {
            var q = QueryFactory.create(text, Syntax.syntaxSPARQL_11);
            if (!q.isSelectType() || !q.isQueryResultStar() || q.isDistinct() || q.isReduced()
                    || q.hasLimit() || q.hasOffset() || q.hasOrderBy() || q.hasDatasetDescription()
                    || q.hasGroupBy() || q.hasHaving() || q.hasAggregators() || q.hasValues())
                throw new Invalid("projection");
            if (!(q.getQueryPattern() instanceof ElementGroup g) || g.getElements().size() != 1
                    || !(g.getElements().get(0) instanceof ElementPathBlock block))
                throw new Invalid("algebra");
            var uses = new HashMap<Node, Integer>();
            block.patternElts().forEachRemaining(t -> {
                variable(uses, t.getSubject());
                variable(uses, t.getObject());
                variable(uses, t.getPredicate());
            });
            var parser = new PathBlock();
            List<List<Atom>> branches = List.of(List.of());
            var iterator = block.patternElts();
            while (iterator.hasNext()) {
                var t = iterator.next();
                Term start = parser.endpoint(t.getSubject()), end = parser.endpoint(t.getObject());
                if (t.isTriple() && t.getPredicate().isVariable()) {
                    if (uses.get(t.getPredicate()) != 1) throw new Invalid("predicate_join");
                    var any = new Route(Operation.DIRECT, List.of(new Step(null, false)));
                    branches = join(branches, List.of(List.of(new Atom(start, any, end))));
                } else {
                    Path p = t.isTriple() ? new P_Link(t.getPredicate()) : t.getPath();
                    branches = join(branches, parser.lower(start, p, end));
                }
            }
            if (branches.get(0).isEmpty()) throw new Invalid("empty");
            return branches;
        } catch (QueryParseException e) {
            throw new Invalid("parse");
        }
    }
}
