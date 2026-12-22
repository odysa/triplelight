import java.math.BigInteger;
import java.util.BitSet;

/** Hold out the incoming-edge count until a fresh pass with complete guard support. */
final class SupportedEdges implements StrictSpo.Fold {
    private final PairPlan.Incoming pattern;
    private final int shared;
    private final BitSet support, matched;
    private int guard;
    private long first, second, left, endpoints;
    private boolean held, accepted;
    private long roots, edges, right;

    SupportedEdges(PairPlan.Incoming pattern, int shared) {
        this.pattern = pattern;
        this.shared = shared;
        support = new BitSet(shared + 1);
        matched = new BitSet(shared + 1);
    }

    long payload() { return (support.size() + (long) matched.size()) / 8; }

    void seal() {
        if (held) throw new IllegalStateException("duplicate support pass");
        held = true;
    }

    @Override public void hit(int s, int p, int o) {
        if (!held) {
            if (pattern.first().hit(p, o)) guard |= 1;
            if (pattern.second().hit(p, o)) guard |= 2;
        } else if (p == pattern.edge()) {
            edges++;
            if (o <= shared && support.get(o)) {
                accepted = true;
                right++;
                matched.set(o);
            }
        }
        if (pattern.endpoint().hit(p, o)) guard |= 4;
    }

    @Override public void end(int s) {
        boolean target = (guard & 4) != 0;
        if (!held) {
            if ((guard & 1) != 0) first++;
            if ((guard & 2) != 0) second++;
            if ((guard & 3) == 3) left++;
            if (target) {
                endpoints++;
                if (s <= shared) support.set(s);
            }
        } else {
            if (s <= shared && target != support.get(s))
                throw new IllegalStateException("endpoint guard changed between passes");
            if (accepted) roots++;
        }
        guard = 0;
        accepted = false;
    }

    void write(int index) {
        var rows = BigInteger.valueOf(left).multiply(BigInteger.valueOf(right));
        System.out.printf("A %d %d %d %d %d %d %d %d %d %d %s%n", index, first, second, left, endpoints,
                support.cardinality(), roots, edges, matched.cardinality(), right, rows);
    }
}
