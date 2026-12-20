import java.nio.file.Path;
import java.util.BitSet;
import org.rdfhdt.hdt.hdt.HDTManager;
import org.rdfhdt.hdt.triples.TripleID;
import static org.rdfhdt.hdt.enums.TripleComponentRole.PREDICATE;

/** Independent projection sizes from one numeric SPO traversal of the source HDT. */
public final class HdtProjection {
    private final BitSet targets;
    private final int[] subjects;
    private int size;

    private HdtProjection(int edges, int shared) {
        targets = new BitSet(shared + 1);
        subjects = new int[edges];
    }

    private void observe(int source, int target, int shared) {
        subjects[size++] = source;
        // Subject-only and object-only IDs can collide outside this interval.
        if (target <= shared) targets.set(target);
    }

    private void write() {
        if (size != subjects.length) throw new IllegalStateException("incomplete relation");
        int previous = 0, keys = 0, edges = 0;
        for (int x : subjects) {
            if (x < previous) throw new IllegalStateException("unordered SPO");
            if (targets.get(x)) {
                if (x != previous) keys++;
                edges++;
            }
            previous = x;
        }
        System.out.println(targets.cardinality() + " " + keys + " " + edges);
    }

    public static void main(String[] args) throws Exception {
        try (var hdt = HDTManager.mapHDT(Path.of(args[0]))) {
            var dictionary = hdt.getDictionary();
            int shared = Math.toIntExact(dictionary.getNshared());
            var relations = new HdtProjection[Math.toIntExact(dictionary.getNpredicates()) + 1];
            var ordered = new HdtProjection[(args.length - 2) / 2];
            for (int i = 0; i < ordered.length; i++) {
                int p = Math.toIntExact(dictionary.stringToId(args[2*i+2], PREDICATE));
                if (p <= 0 || relations[p] != null) throw new IllegalArgumentException("invalid step");
                ordered[i] = relations[p] = new HdtProjection(Integer.parseInt(args[2*i+3]), shared);
            }
            var triples = hdt.getTriples().search(new TripleID(0, 0, 0));
            long n = 0;
            while (triples.hasNext()) {
                var triple = triples.next();
                var relation = relations[Math.toIntExact(triple.getPredicate())];
                if (relation != null) {
                    relation.observe(Math.toIntExact(triple.getSubject()),
                                     Math.toIntExact(triple.getObject()), shared);
                }
                n++;
            }
            if (n != Long.parseLong(args[1])) throw new IllegalStateException("incomplete graph");
            for (var relation : ordered) relation.write();
        }
    }
}
