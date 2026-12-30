import java.io.BufferedOutputStream;
import java.io.DataOutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.List;

import org.rdfhdt.hdt.dictionary.Dictionary;
import org.rdfhdt.hdt.enums.TripleComponentOrder;
import org.rdfhdt.hdt.hdt.HDTManager;
import org.rdfhdt.hdt.options.HDTOptions;
import org.rdfhdt.hdt.triples.TripleString;
import static org.rdfhdt.hdt.enums.TripleComponentRole.PREDICATE;

/** Recreate two SO tables from the HDT numeric stream without a side index. */
public final class HdtTables {
    private static final String DIRECT = "http://www.wikidata.org/prop/direct/P";

    private static void require(boolean ok, String reason) {
        if (!ok) throw new IllegalArgumentException(reason);
    }

    private static long predicate(Dictionary dict, int prop) {
        String term = DIRECT + prop;
        long id = dict.stringToId(term, PREDICATE);
        require(id > 0 && dict.idToString(id, PREDICATE).toString().equals(term), "predicate lookup");
        return id;
    }

    private static DataOutputStream table(Path folder, int prop) throws Exception {
        return new DataOutputStream(new BufferedOutputStream(Files.newOutputStream(
                folder.resolve("P" + prop + ".so"), StandardOpenOption.CREATE_NEW), 1 << 20));
    }

    private static Path fixture(Path dir) throws Exception {
        Path result = dir.resolve("tiny.hdt");
        var rows = List.of(
                new TripleString("urn:b", DIRECT + 279, "urn:x"),
                new TripleString("urn:c", DIRECT + 106, "urn:x"),
                new TripleString("urn:a", DIRECT + 106, "urn:c"),
                new TripleString("urn:a", DIRECT + 279, "urn:c"),
                new TripleString("urn:a", DIRECT + 106, "urn:y"),
                new TripleString("urn:b", DIRECT + 31, "urn:y"));
        try (var graph = HDTManager.generateHDT(rows.iterator(), "https://example.org/",
                                               HDTOptions.of(), null)) {
            graph.saveToHDT(result.toString(), null);
        }
        return result;
    }

    public static void main(String[] args) throws Exception {
        Path dir = Path.of(args[0]);
        Path hdt = args[1].equals("--tiny") ? fixture(dir) : Path.of(args[1]);
        try (var graph = HDTManager.mapHDT(hdt);
             var left = table(dir, 106); var right = table(dir, 279)) {
            var dict = graph.getDictionary();
            long shared = dict.getNshared(), subjects = dict.getNsubjects(), objects = dict.getNobjects();
            require(shared == Long.parseLong(args[2]) && subjects == Long.parseLong(args[3])
                    && objects == Long.parseLong(args[4]) && dict.getNpredicates() == Long.parseLong(args[5]),
                    "HDT dictionary shape");
            long a = predicate(dict, 106), b = predicate(dict, 279);
            var rows = graph.getTriples().searchAll();
            require(rows.getOrder() == TripleComponentOrder.SPO, "SPO required");
            long count = 0;
            while (rows.hasNext()) {
                var t = rows.next();
                count++;
                long p = t.getPredicate();
                if (p != a && p != b) continue;
                long s = t.getSubject(), o = t.getObject();
                require(s > 0 && s <= subjects && o > 0 && o <= objects, "raw role range");
                long mapped = o <= shared ? o : subjects + o;
                (p == a ? left : right).writeLong(Long.reverseBytes((s << 32) | mapped));
            }
            require(count == graph.getTriples().getNumberOfElements()
                    && count == Long.parseLong(args[6]), "HDT stream length");
        }
    }
}
