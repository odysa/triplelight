/** One bounded pair of subject adjacency lists. No class-member pairs are emitted. */
final class SharedValues implements StrictSpo.Fold {
    private static final long WORK_LIMIT = 1L << 28;

    private final PairPlan.Shared pattern;
    private final PairTable table;
    private final int[] left, right;
    private int partition = -1, nl, nr;
    private boolean member;
    private int maximumLeft, maximumRight;
    private long classes, productive, factors, leftEdges, rightEdges;

    SharedValues(PairPlan.Shared pattern, PairTable table, int width) {
        this.pattern = pattern;
        this.table = table;
        left = new int[width];
        right = new int[width];
    }

    void reset(int part) {
        table.clear();
        partition = part;
        maximumLeft = maximumRight = 0;
        classes = productive = factors = leftEdges = rightEdges = 0;
    }

    long payload() { return table.payload() + 8L * left.length; }

    @Override public void hit(int s, int p, int o) {
        if (pattern.member().hit(p, o)) member = true;
        if (p == pattern.left()) {
            if (nl < left.length) left[nl] = o;
            nl++;
        }
        if (p == pattern.right()) {
            if (nr < right.length) right[nr] = o;
            nr++;
        }
    }

    @Override public void end(int s) {
        if (member) {
            classes++;
            leftEdges += nl;
            rightEdges += nr;
            maximumLeft = Math.max(maximumLeft, nl);
            maximumRight = Math.max(maximumRight, nr);
            if (nl > 0 && nr > 0) {
                productive++;
                factors = Math.addExact(factors, (long) nl * nr);
                if (nl > left.length || nr > right.length) table.refuse("width");
                if (factors > WORK_LIMIT) table.refuse("work");
                for (int i = 0; i < nl && table.live(); i++)
                    for (int j = 0; j < nr && table.live(); j++)
                        table.add(left[i], right[j], partition);
            }
        }
        member = false;
        nl = nr = 0;
    }

    PairTable.Result write() {
        var result = table.finish();
        if (result.rows() >= 0 && partition == -1 && result.accepted() != factors)
            throw new IllegalStateException("incomplete factor input");
        System.out.printf("S %d %d %d %d %d %d %d %d%n", partition, classes, productive, leftEdges,
                rightEdges, maximumLeft, maximumRight, factors);
        result.write(partition);
        return result;
    }
}
