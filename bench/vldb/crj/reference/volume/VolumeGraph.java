import java.util.HashMap;
import java.util.Map;
import org.rdfhdt.hdt.dictionary.Dictionary;
import org.rdfhdt.hdt.enums.TripleComponentRole;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.triples.TripleID;

import static java.lang.Math.addExact;
import static java.lang.Math.toIntExact;
import static org.rdfhdt.hdt.enums.TripleComponentRole.*;

/** The only source of edges is the numeric mapped HDT. Keep absent explicit
 * terms distinct so that an anchored zero-length path can bind one. */
final class VolumeGraph {
    record Link(int predicate, boolean inverse) {}
    record Route(PathBlock.Operation kind, Link[] links, PathBlock.Pair pair) {
        boolean direct() { return kind == PathBlock.Operation.DIRECT; }
    }

    @FunctionalInterface
    interface Weight {
        long value(int source, int target);
    }

    private static final int ABSENT_LIMIT = 65536;
    private final HDT graph;
    private final Dictionary terms;
    private final int subjects, objects, shared, predicates, extent;
    private final Map<String, Integer> codes = new HashMap<>();
    private final Map<PathBlock.Route, Route> rules = new HashMap<>();
    private final VolumeMeter meter;
    private int absent;

    VolumeGraph(HDT graph, VolumeMeter meter) {
        this.graph = graph;
        this.meter = meter;
        terms = graph.getDictionary();
        subjects = toIntExact(terms.getNsubjects());
        objects = toIntExact(terms.getNobjects());
        shared = toIntExact(terms.getNshared());
        predicates = toIntExact(terms.getNpredicates());
        extent = addExact(subjects, objects);
        if (shared < 0 || shared > Math.min(subjects, objects))
            throw new IllegalStateException("invalid dictionary");
    }

    int limit() { return addExact(extent, ABSENT_LIMIT); }
    int activeCount() { return extent - shared; }
    boolean active(int node) {
        return node > 0 && (node <= subjects || node > subjects + shared && node <= extent);
    }

    private int id(String iri, TripleComponentRole role) {
        long value = terms.stringToId(iri, role);
        if (value <= 0) return -1;
        if (!iri.contentEquals(terms.idToString(value, role)))
            throw new IllegalStateException("dictionary round trip");
        return toIntExact(value);
    }

    int endpoint(String iri) {
        return codes.computeIfAbsent(iri, key -> {
            int s = id(key, SUBJECT), o = id(key, OBJECT);
            if (s > subjects || o > objects || (s > 0 && o > 0 && (s != o || s > shared))
                    || (s > 0 && s <= shared && o != s) || (o > 0 && o <= shared && s != o))
                throw new IllegalStateException("role disagreement");
            if (s > 0) return s;
            if (o > 0) return subjects + o;
            if (absent >= ABSENT_LIMIT) throw new VolumeMeter.Refused("terms");
            return ++absent + extent;
        });
    }

    Route route(PathBlock.Route pattern) {
        return rules.computeIfAbsent(pattern, p -> {
            Link[] links = p.choices().stream().map(step -> {
                int pred = step.predicate() == null ? 0 : id(step.predicate(), PREDICATE);
                if (pred > predicates) throw new IllegalStateException("unknown predicate ID");
                return new Link(pred, step.inverse());
            }).toArray(Link[]::new);
            return new Route(p.kind(), links, p.pair());
        });
    }

    /** Return the sum of one exact contribution per hit. A null weight is unit weight. */
    long scan(Link link, int from, int to, Weight weight) {
        int s = link.inverse() ? to : from;
        int o = link.inverse() ? from : to;
        int p = link.predicate();
        if (p < 0 || s > subjects || o > extent || (o > shared && o <= subjects + shared)) return 0;
        if (o > subjects) o -= subjects;
        meter.search();
        var it = graph.getTriples().search(new TripleID(s, p, o));
        long count = 0;
        while (it.hasNext()) {
            meter.visit();
            var t = it.next();
            int a = toIntExact(t.getSubject()), b = toIntExact(t.getObject());
            if (a < 1 || a > subjects || b < 1 || b > objects || t.getPredicate() < 1
                    || t.getPredicate() > predicates || (p != 0 && t.getPredicate() != p)
                    || (s != 0 && a != s) || (o != 0 && b != o))
                throw new IllegalStateException("HDT search mismatch");
            if (b > shared) b += subjects;
            if (weight == null) count++;
            else count = addExact(count, link.inverse() ? weight.value(b, a) : weight.value(a, b));
        }
        return count;
    }
}
