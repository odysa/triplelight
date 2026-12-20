import java.io.OutputStream;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import org.rdfhdt.hdt.dictionary.Dictionary;
import org.rdfhdt.hdt.dictionary.DictionarySectionPrivate;
import org.rdfhdt.hdt.dictionary.impl.FourSectionDictionary;
import org.rdfhdt.hdt.enums.TripleComponentRole;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.header.Header;
import org.rdfhdt.hdt.listener.ProgressListener;
import org.rdfhdt.hdt.options.HDTOptions;
import org.rdfhdt.hdt.triples.IteratorTripleString;
import org.rdfhdt.hdt.triples.TripleID;
import org.rdfhdt.hdt.triples.Triples;

import static org.rdfhdt.hdt.enums.TripleComponentRole.OBJECT;

/** A read-only view for HDTGraph. ARQ's optimized HDT joins use the dictionary
 * directly, bypassing Graph.find. Both paths must see the same object IDs. */
public final class HdtVariant extends FourSectionDictionary {
    private final Map<Long, String> values = new HashMap<>();
    private final Map<String, Long> ids = new HashMap<>();

    private HdtVariant(Dictionary source, String[] args) {
        super(HDTOptions.of(), (DictionarySectionPrivate) source.getSubjects(),
              (DictionarySectionPrivate) source.getPredicates(),
              (DictionarySectionPrivate) source.getObjects(),
              (DictionarySectionPrivate) source.getShared());
        long language = Long.parseLong(args[6]);
        String literal = original(language);
        if (!literal.startsWith("\"") || !literal.endsWith("\"@" + args[7])) {
            throw new IllegalArgumentException("unexpected language-tagged literal");
        }
        add(language, literal.substring(0, literal.length() - args[7].length()) + args[8]);
        for (int i = 10; i < args.length; i++) {
            long id = Long.parseLong(args[i]);
            String iri = original(id);
            if (iri.startsWith("\"") || iri.startsWith("_:")) {
                throw new IllegalArgumentException("expected an IRI");
            }
            add(id, args[9] + id);
        }
        if (values.size() != 55) throw new IllegalArgumentException("expected 55 mapped terms");
    }

    private String original(long id) {
        if (id <= getNshared() || id > getNobjects()) {
            throw new IllegalArgumentException("expected an object-only ID");
        }
        String term = super.idToString(id, OBJECT).toString();
        if (super.stringToId(term, OBJECT) != id) throw new IllegalArgumentException("ambiguous source ID");
        return term;
    }

    private void add(long id, String replacement) {
        for (var role : TripleComponentRole.values()) {
            if (super.stringToId(replacement, role) > 0) throw new IllegalArgumentException("alias collision");
        }
        if (values.put(id, replacement) != null || ids.put(replacement, id) != null) {
            throw new IllegalArgumentException("duplicate mapping");
        }
    }

    @Override public CharSequence idToString(long id, TripleComponentRole role) {
        String value = role == OBJECT ? values.get(id) : null;
        return value == null ? super.idToString(id, role) : value;
    }

    @Override public long stringToId(CharSequence value, TripleComponentRole role) {
        if (role != OBJECT || value == null) return super.stringToId(value, role);
        Long id = ids.get(value.toString());
        if (id != null) return id;
        long source = super.stringToId(value, role);
        return values.containsKey(source) ? -1 : source;
    }

    // Every affected object must have a reverse hit. Verify all 56 distinct
    // hits against the unmodified forward index before publishing readiness.
    private void verify(Triples triples) {
        var seen = new HashSet<TripleID>();
        for (long id : values.keySet()) {
            var reverse = triples.search(new TripleID(0, 0, id));
            if (!reverse.hasNext()) throw new IllegalStateException("unused mapped ID");
            while (reverse.hasNext()) {
                var hit = new TripleID(reverse.next());
                var forward = triples.search(hit);
                if (hit.getObject() != id || !seen.add(hit) || seen.size() > 56 ||
                        !forward.hasNext() || !forward.next().equals(hit) || forward.hasNext()) {
                    throw new IllegalStateException("inconsistent mapped triple");
                }
            }
        }
        if (seen.size() != 56) throw new IllegalStateException("wrong mapped triple count");
    }

    // HdtReference owns the underlying HDT. String searches and serialization
    // on the raw file would bypass the view, so expose only numeric triples.
    private record View(HDT base, Dictionary terms) implements HDT {
        @Override public Dictionary getDictionary() { return terms; }
        @Override public Triples getTriples() { return base.getTriples(); }
        @Override public Header getHeader() { return base.getHeader(); }
        @Override public String getBaseURI() { return base.getBaseURI(); }
        @Override public long size() { return base.size(); }
        @Override public void close() {}
        @Override public void saveToHDT(String name, ProgressListener l) { throw new UnsupportedOperationException(); }
        @Override public void saveToHDT(OutputStream out, ProgressListener l) { throw new UnsupportedOperationException(); }
        @Override public IteratorTripleString search(CharSequence s, CharSequence p, CharSequence o) {
            throw new UnsupportedOperationException();
        }
    }

    static HDT checkedView(HDT source, String[] args) {
        var terms = new HdtVariant(source.getDictionary(), args);
        terms.verify(source.getTriples());
        return new View(source, terms);
    }

    public static void main(String[] args) throws Exception {
        HdtReference.run(args, source -> checkedView(source, args));
    }
}
