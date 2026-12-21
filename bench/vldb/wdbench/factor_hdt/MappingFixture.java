import java.nio.file.Path;
import java.util.HashSet;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;
import static org.rdfhdt.hdt.enums.TripleComponentRole.OBJECT;

/** Resolve only the generated fixture's object IDs, independent of dictionary ordering. */
public final class MappingFixture {
    public static void main(String[] args) throws Exception {
        try (HDT raw = HDTManager.mapHDT(Path.of(args[0]))) {
            var dictionary = raw.getDictionary();
            if (raw.getTriples().getNumberOfElements() != 56 || dictionary.getNobjects() != 55
                    || dictionary.getNsubjects() != 2 || dictionary.getNshared() != 0) {
                throw new IllegalArgumentException("fixture cardinality");
            }
            var seen = new HashSet<Long>();
            for (int i = -1; i < 54; i++) {
                String text = i < 0 ? "\"original\"@fr" : "urn:old" + i;
                long id = dictionary.stringToId(text, OBJECT);
                if (id <= 0 || !seen.add(id) || !dictionary.idToString(id, OBJECT).toString().equals(text)) {
                    throw new IllegalStateException("fixture identity");
                }
                System.out.println(id);
            }
        }
    }
}
