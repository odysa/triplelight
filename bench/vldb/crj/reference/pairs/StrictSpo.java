import java.util.BitSet;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.triples.TripleID;

import static java.lang.Math.toIntExact;

/** Every pass must observe the entire dictionary domain in strict numeric SPO order. */
final class StrictSpo {
    interface Fold {
        void hit(int s, int p, int o);
        void end(int s);
    }

    record Domain(long triples, int subjects, int predicates, int objects, int shared) {
        static Domain of(HDT graph) {
            var d = graph.getDictionary();
            var domain = new Domain(graph.getTriples().getNumberOfElements(), toIntExact(d.getNsubjects()),
                    toIntExact(d.getNpredicates()), toIntExact(d.getNobjects()), toIntExact(d.getNshared()));
            if (domain.triples < 1 || domain.triples > 2_000_000_000L || domain.predicates < 1
                    || domain.subjects < 1 || domain.objects < 1 || domain.shared < 0
                    || domain.shared > Math.min(domain.subjects, domain.objects))
                throw new IllegalStateException("unsupported graph domain");
            return domain;
        }
    }

    private final HDT graph;
    private final Domain domain;
    private final BitSet predicates, objects;
    private int passes;

    StrictSpo(HDT graph, Domain domain) {
        this.graph = graph;
        this.domain = domain;
        predicates = new BitSet(domain.predicates + 1);
        objects = new BitSet(domain.objects + 1);
    }

    long payload() { return (predicates.size() + (long) objects.size()) / 8; }

    void read(Fold fold) {
        predicates.clear();
        objects.clear();
        int last = 0, priorP = 0, priorO = 0;
        long n = 0;
        var cursor = graph.getTriples().search(new TripleID(0, 0, 0));
        while (cursor.hasNext()) {
            var t = cursor.next();
            int s = toIntExact(t.getSubject()), p = toIntExact(t.getPredicate()), o = toIntExact(t.getObject());
            if (s != last) {
                if (s != last + 1) throw new IllegalStateException("nonconsecutive subjects");
                if (last != 0) fold.end(last);
                last = s;
                priorP = 0;
            }
            if (s < 1 || s > domain.subjects || p < 1 || p > domain.predicates || o < 1 || o > domain.objects
                    || p < priorP || (p == priorP && o <= priorO))
                throw new IllegalStateException("invalid SPO order or term ID");
            priorP = p;
            priorO = o;
            predicates.set(p);
            objects.set(o);
            fold.hit(s, p, o);
            if (++n % 100_000_000 == 0) System.err.printf("pass %d verified %d triples%n", passes, n);
        }
        if (last != 0) fold.end(last);
        if (n != domain.triples || last != domain.subjects || predicates.cardinality() != domain.predicates
                || objects.cardinality() != domain.objects)
            throw new IllegalStateException("incomplete active domain");
        System.out.printf("R %d %d%n", passes++, n);
    }
}
