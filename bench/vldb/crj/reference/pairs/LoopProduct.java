import java.math.BigInteger;
import java.util.BitSet;

/** The independent unary component and the component requiring a real loop. */
final class LoopProduct implements StrictSpo.Fold {
    private final PairPlan.Diagonal pattern;
    private final int shared;
    private final BitSet objects;
    private int guard;
    private boolean any, loop;
    private int degree;
    private long first, second, third, left;
    private long links, origins, companionEdges, companions, common, aliases;
    private long loops, activeLoops, right;

    LoopProduct(PairPlan.Diagonal pattern, StrictSpo.Domain d) {
        this.pattern = pattern;
        shared = d.shared();
        objects = new BitSet(d.objects() + 1);
    }

    long payload() { return objects.size() / 8L; }

    @Override public void hit(int s, int p, int o) {
        if (pattern.first().hit(p, o)) guard |= 1;
        if (pattern.second().hit(p, o)) guard |= 2;
        if (pattern.third().hit(p, o)) guard |= 4;
        if (p == pattern.loop()) {
            links++;
            any = true;
            objects.set(o);
            if (o == s) {
                if (s <= shared) loop = true;
                else aliases++;
            }
        }
        if (p == pattern.companion()) degree++;
    }

    @Override public void end(int s) {
        if ((guard & 1) != 0) first++;
        if ((guard & 2) != 0) second++;
        if ((guard & 4) != 0) third++;
        if (guard == 7) left++;
        if (any) origins++;
        if (degree > 0) {
            companions++;
            companionEdges += degree;
            if (any) common++;
        }
        if (loop) {
            loops++;
            if (degree > 0) activeLoops++;
            right += degree;
        }
        guard = degree = 0;
        any = loop = false;
    }

    void write() {
        var rows = BigInteger.valueOf(left).multiply(BigInteger.valueOf(right));
        System.out.printf("D %d %d %d %d %d %d %d %d %d %d %d %d %d %d %s%n",
                first, second, third, left, links, origins, objects.cardinality(),
                companionEdges, companions, common, aliases, loops, activeLoops, right, rows);
    }
}
