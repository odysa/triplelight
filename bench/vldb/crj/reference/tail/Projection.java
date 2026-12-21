import java.io.BufferedOutputStream;
import java.io.DataOutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.ArrayList;
import java.util.List;
import java.util.HashMap;
import org.rdfhdt.hdt.dictionary.Dictionary;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;
import org.rdfhdt.hdt.triples.TripleID;
import static org.rdfhdt.hdt.enums.TripleComponentRole.*;

/** Predicate-complete numeric projection of the pinned graph. No TripleLight code. */
public final class Projection {
    private static final String DIRECT = "http://www.wikidata.org/prop/direct/";
    private static final String ENTITY = "http://www.wikidata.org/entity/";
    private final int subjects, shared, objects, predicates;
    private final Dictionary dictionary;
    private final HashMap<String, Integer> absent = new HashMap<>();

    Projection(Dictionary d) {
        dictionary = d;
        subjects = Math.toIntExact(d.getNsubjects());
        shared = Math.toIntExact(d.getNshared());
        objects = Math.toIntExact(d.getNobjects());
        predicates = Math.toIntExact(d.getNpredicates());
        Math.toIntExact((long)subjects + objects + predicates);
    }

    // Shared IDs occur in both roles. All other object IDs are disjoint.
    int endpoint(int o) {
        return o <= shared ? o : subjects + o;
    }

    int iri(String word) {
        String text = ENTITY + word;
        long s = dictionary.stringToId(text, SUBJECT);
        long o = dictionary.stringToId(text, OBJECT);
        // Constants outside nodes(G) have no incidence, but an anchored
        // zero-length path can still produce the constant itself.
        if (s <= 0 && o <= 0) return absent.computeIfAbsent(word, ignored ->
            Math.addExact(subjects + objects + predicates, absent.size() + 1));
        int key = s > 0 ? Math.toIntExact(s) : endpoint(Math.toIntExact(o));
        if ((s > 0 && !dictionary.idToString(s, SUBJECT).toString().equals(text))
             || (o > 0 && !dictionary.idToString(o, OBJECT).toString().equals(text))
             || (s > 0 && o > 0 && (s != o || s > shared))
             || (s > 0 && o <= 0 && s <= shared) || (o > 0 && s <= 0 && o <= shared))
            throw new IllegalStateException("dictionary role disagreement");
        return key;
    }

    static final class Table implements AutoCloseable {
        private final DataOutputStream out;
        private long previous = 0;
        private long size = 0;
        Table(Path dest) throws Exception {
            out = new DataOutputStream(new BufferedOutputStream(
                Files.newOutputStream(dest, StandardOpenOption.CREATE_NEW), 1 << 18));
        }
        void pair(int s, int o) throws Exception {
            long lex = ((long)s << 32) | o;
            if (s <= 0 || o <= 0 || lex <= previous) throw new IllegalStateException("not strictly ordered");
            out.writeLong(Long.reverseBytes(lex));
            previous = lex;
            size++;
        }
        public void close() throws java.io.IOException { out.close(); }
    }

    void scan(HDT graph, Path root) throws Exception {
        List<String> catalog = new ArrayList<>();
        catalog.add("roles " + subjects + " " + shared + " " + objects + " " + predicates);
        var tables = new Table[predicates + 1];
        for (var word : Files.readAllLines(root.resolve("request.txt"))) {
            if (word.matches("Q[0-9]+")) {
                catalog.add(word + " " + iri(word));
                continue;
            }
            if (!word.matches("P[0-9]+")) throw new IllegalArgumentException("unexpected key");
            String text = DIRECT + word;
            int p = Math.toIntExact(dictionary.stringToId(text, PREDICATE));
            if (p <= 0 || tables[p] != null || !dictionary.idToString(p, PREDICATE).toString().equals(text))
                throw new IllegalArgumentException("unknown or ambiguous predicate " + word);
            tables[p] = new Table(root.resolve(word + ".pairs"));
            catalog.add(word + " " + p);
        }
        // Only one unbound predicate in the registered suite. Its object
        // is fixed and its predicate binding never occurs as an endpoint.
        int wildcard = iri("Q170539");
        var any = new Table(root.resolve("any.pairs"));
        long n = 0;
        var rows = graph.getTriples().search(new TripleID(0, 0, 0));
        try {
            while (rows.hasNext()) {
                var row = rows.next();
                int p = Math.toIntExact(row.getPredicate());
                int s = Math.toIntExact(row.getSubject());
                int oid = Math.toIntExact(row.getObject());
                if (p <= 0 || p > predicates || s <= 0 || s > subjects || oid <= 0 || oid > objects)
                    throw new IllegalStateException("out of range HDT ID");
                int o = endpoint(oid);
                if (tables[p] != null) tables[p].pair(s, o);
                if (o == wildcard) any.pair(s, subjects + objects + p);
                if (++n % 100_000_000 == 0) System.err.println("visited " + n);
            }
        } finally {
            any.close();
            for (Table t : tables) if (t != null) t.close();
        }
        if (n != graph.getTriples().getNumberOfElements()) throw new IllegalStateException("truncated HDT");
        catalog.add("any " + wildcard + " " + any.size);
        catalog.add("visited " + n);
        Files.write(root.resolve("catalog.txt"), catalog, StandardOpenOption.CREATE_NEW);
    }

    public static void main(String[] args) throws Exception {
        try (HDT source = HDTManager.mapHDT(Path.of(args[0]))) {
            if (source.getTriples().getNumberOfElements() != Long.parseLong(args[1])
                    || source.getDictionary().getNsubjects() != Long.parseLong(args[4]))
                throw new IllegalArgumentException("unexpected graph");
            if (args[2].equals("check")) {
                HdtIndex.load(source, Path.of(args[5]));
                HdtVariant.checkedView(source, args);
            } else if (args[2].equals("project")) {
                // The checked injective mapping changes only object-only
                // spellings. No P or Q in this input is among the replacements.
                new Projection(source.getDictionary()).scan(source, Path.of(args[3]));
            } else throw new IllegalArgumentException("unknown stage");
        }
    }
}
