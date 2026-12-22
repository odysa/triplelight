import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import org.apache.jena.graph.Node;
import org.apache.jena.graph.Triple;
import org.rdfhdt.hdt.dictionary.Dictionary;

import static org.rdfhdt.hdt.enums.TripleComponentRole.OBJECT;
import static org.rdfhdt.hdt.enums.TripleComponentRole.PREDICATE;

/** Fixed shapes only. Lowercase labels are distinct variables, uppercase labels distinct IRIs. */
record PairPlan(Diagonal diagonal, Shared shared, Incoming single, Incoming compound) {
    record Flag(int predicate, int object) {
        boolean hit(int p, int o) { return p == predicate && o == object; }
    }

    record Diagonal(Flag first, Flag second, Flag third, int loop, int companion) {}
    record Shared(Flag member, int left, int right) {}
    record Incoming(Flag first, Flag second, Flag endpoint, int edge) {}

    private record Pattern(Dictionary dict, List<Triple> atoms) {
        static Pattern check(Dictionary dict, String query, String signature) {
            var shape = SizeShape.parse(query);
            var raw = signature.split(" ");
            if (!shape.arms().isEmpty() || shape.required().size() != raw.length)
                throw new IllegalArgumentException("wrong number of atoms or optional");
            var symbols = new HashMap<Character, Node>();
            var seen = new HashSet<Node>();
            for (int i = 0; i < raw.length; i++) {
                var atom = shape.required().get(i);
                var terms = List.of(atom.getSubject(), atom.getPredicate(), atom.getObject());
                for (int k = 0; k < 3; k++) {
                    char label = raw[i].charAt(k);
                    Node term = terms.get(k);
                    var old = symbols.putIfAbsent(label, term);
                    if ((Character.isUpperCase(label) ? !term.isURI() : !term.isVariable())
                            || (old == null ? !seen.add(term) : !old.equals(term)))
                        throw new IllegalArgumentException("changed identity pattern");
                }
            }
            return new Pattern(dict, shape.required());
        }

        int predicate(int i) {
            return dict == null ? 0 : SubjectSweep.id(dict, atoms.get(i).getPredicate(), PREDICATE);
        }

        Flag flag(int i) {
            var term = atoms.get(i).getObject();
            if (!term.isURI()) throw new IllegalArgumentException("unguarded object");
            return new Flag(predicate(i), dict == null ? 0 : SubjectSweep.id(dict, term, OBJECT));
        }
    }

    static PairPlan parse(Dictionary dict, List<String> questions) {
        if (questions.size() != 4) throw new IllegalArgumentException("expected four original questions");
        var d = Pattern.check(dict, questions.get(0), "sAB tDt tCu sEF sGH");
        var q = Pattern.check(dict, questions.get(1), "sAB tAB sPx tPx sQy tQy");
        var first = Pattern.check(dict, questions.get(2), "sAB tAB uCt");
        var both = Pattern.check(dict, questions.get(3), "sAB uCt sEF tGH");
        return new PairPlan(
                new Diagonal(d.flag(0), d.flag(3), d.flag(4), d.predicate(1), d.predicate(2)),
                new Shared(q.flag(0), q.predicate(2), q.predicate(4)),
                new Incoming(first.flag(0), first.flag(0), first.flag(1), first.predicate(2)),
                new Incoming(both.flag(0), both.flag(2), both.flag(3), both.predicate(1)));
    }
}
