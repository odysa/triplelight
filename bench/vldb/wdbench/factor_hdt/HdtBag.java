import java.math.BigInteger;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import org.apache.jena.graph.Node;
import org.apache.jena.graph.Triple;
import org.apache.jena.sparql.core.Var;
import org.apache.jena.sparql.engine.binding.Binding;
import org.apache.jena.sparql.engine.binding.BindingBuilder;
import org.rdfhdt.hdt.dictionary.Dictionary;
import org.rdfhdt.hdt.enums.TripleComponentRole;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.triples.TripleID;
import org.rdfhdt.hdt.triples.Triples;
import org.rdfhdt.hdtjena.NodeDictionary;

import static org.rdfhdt.hdt.enums.TripleComponentRole.*;

/** A seek-based nested loop over numeric HDT triples. The binding
 * array has a single ID domain with zero reserved for unbound. */
final class HdtBag {
    private final Dictionary source, terms;
    private final NodeDictionary decoder;
    private final Triples triples;
    private final long shared, subjects, objects;
    private final long[] mapped;
    private final long stop;
    private final List<Var> columns;
    private final long[] row;
    private final int limit;
    private long searches, visits, changed, rawConstants, aliasConstants, leaves;

    HdtBag(HDT original, HDT view, long[] mapped, List<Var> columns, int limit, long stop) {
        source = original.getDictionary();
        terms = view.getDictionary();
        decoder = new NodeDictionary(terms);
        triples = view.getTriples();
        this.columns = columns;
        shared = terms.getNshared();
        subjects = terms.getNsubjects();
        objects = terms.getNobjects();
        this.mapped = mapped;
        this.limit = limit;
        this.stop = stop;
        row = new long[columns.size()];
        Math.addExact(subjects, objects);
    }

    private long constant(Node iri, TripleComponentRole role) {
        if (!iri.isURI()) throw new IllegalArgumentException();
        String value = iri.getURI();
        long id = terms.stringToId(value, role);
        if (id > 0 && !terms.idToString(id, role).toString().equals(value)) {
            throw new IllegalStateException("dictionary round trip");
        }
        if (role == OBJECT) {
            long raw = source.stringToId(value, role);
            if (Arrays.binarySearch(mapped, raw) >= 0) rawConstants++;
            if (Arrays.binarySearch(mapped, id) >= 0) aliasConstants++;
        }
        return id > 0 ? id : -1;
    }

    private record Term(int index, long fixed) {}
    private record Atom(Term subject, long predicate, Term object) {}

    private Term resolve(Node node, TripleComponentRole role) {
        if (!node.isVariable()) return new Term(-1, constant(node, role));
        int index = columns.indexOf(Var.alloc(node));
        if (index < 0) throw new IllegalArgumentException();
        return new Term(index, 0);
    }

    private Atom compile(Triple triple) {
        return new Atom(resolve(triple.getSubject(), SUBJECT), constant(triple.getPredicate(), PREDICATE),
                        resolve(triple.getObject(), OBJECT));
    }

    private long subject(Term term) {
        if (term.index < 0) return term.fixed;
        long key = row[term.index];
        return key <= subjects ? key : -1;
    }

    private long object(Term term) {
        if (term.index < 0) return term.fixed;
        long key = row[term.index];
        return key <= shared ? key : key > subjects ? key - subjects : -1;
    }

    // Choose a first iterator without treating any estimate as an
    // answer. The remaining patterns still seek under the live binding.
    private List<Atom> order(List<Triple> block) {
        var required = new ArrayList<>(block.stream().map(this::compile).toList());
        if (required.size() == 1) return required;
        int first = 0;
        long cost = Long.MAX_VALUE;
        for (int i = 0; i < required.size(); i++) {
            var atom = required.get(i);
            long s = atom.subject.fixed, o = atom.object.fixed, p = atom.predicate;
            if (s < 0 || p < 0 || o < 0) {
                first = i;
                break;
            }
            searches++;
            long estimate = triples.search(new TripleID(s, p, o)).estimatedNumResults();
            if (estimate >= 0 && estimate < cost) {
                first = i;
                cost = estimate;
            }
        }
        if (first != 0) required.add(0, required.remove(first));
        return required;
    }

    private void check() {
        if (System.nanoTime() - stop >= 0) throw new Deadline();
    }

    static final class Deadline extends RuntimeException {}

    private boolean join(List<Atom> atoms, int at, Runnable emit) {
        if (at == atoms.size()) {
            emit.run();
            return true;
        }
        Atom next = atoms.get(at);
        long s = subject(next.subject), o = object(next.object), p = next.predicate;
        if (s < 0 || p < 0 || o < 0) return false;
        if ((++searches & 1023) == 0) check();
        var cursor = triples.search(new TripleID(s, p, o));
        int a = next.subject.index, b = next.object.index;
        boolean found = false;
        while (cursor.hasNext()) {
            if ((++visits & 4095) == 0) check();
            var hit = cursor.next();
            long x = hit.getSubject(), y = hit.getObject();
            if (hit.getPredicate() != p || x <= 0 || x > subjects || y <= 0 || y > objects
                    || (s != 0 && x != s) || (o != 0 && y != o)) {
                throw new IllegalStateException("inconsistent HDT search");
            }
            if (y > shared && Arrays.binarySearch(mapped, y) >= 0) changed++;
            long key = y <= shared ? y : subjects + y;
            if (a >= 0 && a == b && x != key) continue;
            if (s == 0) row[a] = x;
            if (o == 0) row[b] = key;
            if (join(atoms, at + 1, emit)) found = true;
            if (s == 0) row[a] = 0;
            if (o == 0) row[b] = 0;
        }
        return found;
    }

    private final class Witnesses {
        final List<List<Atom>> groups;
        final List<long[]> rows = new ArrayList<>();
        long count;

        Witnesses(QueryShape.Component component) {
            groups = component.optional().stream().map(g -> g.stream().map(HdtBag.this::compile).toList()).toList();
            var required = order(component.mandatory());
            join(required, 0, () -> leftJoin(0));
            check();
        }

        // An empty group result preserves this input once. A successful
        // group recurses once per complete matching extension.
        void leftJoin(int group) {
            if (group == groups.size()) {
                count = Math.incrementExact(count);
                leaves = Math.incrementExact(leaves);
                if (count <= limit) rows.add(row.clone());
                else if (!rows.isEmpty()) rows.clear();
                return;
            }
            if (!join(groups.get(group), 0, () -> leftJoin(group + 1))) leftJoin(group + 1);
        }
    }

    record Answer(BigInteger count, List<Binding> rows, long searches, long visits, long leaves,
                  long mappedHits, long rawConstants, long aliasConstants) {}

    Answer evaluate(List<QueryShape.Component> parts) {
        var groups = parts.stream().map(Witnesses::new).toList();
        BigInteger count = BigInteger.ONE;
        for (var group : groups) count = count.multiply(BigInteger.valueOf(group.count));
        List<Binding> output = null;
        if (count.compareTo(BigInteger.valueOf(limit)) <= 0) {
            output = new ArrayList<>(count.intValueExact());
            if (count.signum() > 0) emit(groups, 0, output);
            if (output.size() != count.intValueExact()) throw new IllegalStateException("incomplete bag");
        }
        check();
        return new Answer(count, output, searches, visits, leaves, changed, rawConstants, aliasConstants);
    }

    private void emit(List<Witnesses> groups, int at, List<Binding> output) {
        if (at == groups.size()) {
            var binding = BindingBuilder.create();
            for (int i = 0; i < row.length; i++) {
                long id = row[i];
                if (id != 0) {
                    var term = id <= subjects ? decoder.getNode(id, SUBJECT) : decoder.getNode(id - subjects, OBJECT);
                    if (term == null) throw new IllegalStateException("missing RDF term");
                    binding.add(columns.get(i), term);
                }
            }
            output.add(binding.build());
            return;
        }
        for (var child : groups.get(at).rows) {
            for (int i = 0; i < row.length; i++) {
                if (child[i] != 0) {
                    if (row[i] != 0) throw new IllegalStateException("shared component column");
                    row[i] = child[i];
                }
            }
            emit(groups, at + 1, output);
            for (int i = 0; i < row.length; i++) if (child[i] != 0) row[i] = 0;
        }
    }
}
