import java.nio.file.Path;
import org.rdfhdt.hdt.enums.TripleComponentRole;
import org.rdfhdt.hdt.hdt.HDTManager;

/** Read only public generated fixture terms. */
public final class SlotCheck {
    public static void main(String[] args) throws Exception {
        try (var graph = HDTManager.mapHDT(Path.of(args[0]))) {
            var codes = graph.getDictionary();
            for (int i = 1; i < args.length; i++) {
                long x = codes.stringToId(args[i], TripleComponentRole.SUBJECT);
                if (x <= 0 || !args[i].contentEquals(codes.idToString(x, TripleComponentRole.SUBJECT)))
                    throw new IllegalStateException("subject lookup");
                long hash = ((1L << 32) | x) * 0x9e3779b97f4a7c15L;
                long slot = (hash ^ (hash >>> 32)) & ((1 << 21) - 1);
                System.out.println(x + " " + slot);
            }
        }
    }
}
