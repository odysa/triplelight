import static java.lang.Math.addExact;

/** Compute one endpoint set at a time. A stack of completed queues permits
 * nested subtrees, but only the current expansion needs the visited bitmap. */
final class VolumeReach {
    private static final int SHIFT = 16, PAGE = 1 << SHIFT, MAX_LIVE = 1 << 26;
    private final VolumeGraph graph;
    private final VolumeMeter meter;
    private final long[] seen;
    private long[] interior;
    private final int[][] pages = new int[MAX_LIVE / PAGE][];
    private int size;
    private int root;
    private boolean loop;

    VolumeReach(VolumeGraph graph, VolumeMeter meter) {
        this.graph = graph;
        this.meter = meter;
        seen = new long[(graph.limit() >>> 6) + 1];
    }

    private int at(int i) { return pages[i >> SHIFT][i & (PAGE - 1)]; }

    private boolean marked(int code) { return (seen[code >>> 6] & (1L << (code & 63))) != 0; }

    // A positive entry is a path endpoint. A negative entry is the same
    // physical term in the interior of a two-link regular expression.
    private void enqueue(int code) {
        if (code < 0 && interior == null) interior = new long[seen.length];
        long[] marks = code < 0 ? interior : seen;
        int id = Math.abs(code);
        if ((marks[id >>> 6] & (1L << (id & 63))) != 0) return;
        if (size == MAX_LIVE) throw new VolumeMeter.Refused("frontier");
        meter.discover(size + 1);
        if (pages[size >> SHIFT] == null) pages[size >> SHIFT] = new int[PAGE];
        pages[size >> SHIFT][size & (PAGE - 1)] = code;
        size++;
        marks[id >>> 6] |= 1L << (id & 63);
    }

    private long append(int a, int b) {
        if (b == root) loop = true;
        enqueue(b);
        return 0;
    }

    private long enter(int a, int b) {
        enqueue(-b);
        return 0;
    }

    private void advance(VolumeGraph.Route route, int state) {
        var links = route.links();
        if (route.pair() == PathBlock.Pair.NONE) {
            for (var link : links) graph.scan(link, state, 0, this::append);
        } else if (state > 0) {
            // E -> I via the first link (or epsilon for p*/q).
            if (route.pair() == PathBlock.Pair.LEADING) enqueue(-state);
            else graph.scan(links[0], state, 0, this::enter);
        } else if (route.pair() == PathBlock.Pair.TRAILING) {
            // p/q* allows an exit without a q. Entering I already used p.
            append(-state, -state);
            graph.scan(links[1], -state, 0, this::enter);
        } else {
            if (route.pair() == PathBlock.Pair.LEADING) graph.scan(links[0], -state, 0, this::enter);
            graph.scan(links[1], -state, 0, this::append);
        }
    }

    private void unmark(int first) {
        for (int i = first; i < size; i++) {
            int code = at(i), id = Math.abs(code);
            long[] marks = code < 0 ? interior : seen;
            marks[id >>> 6] &= ~(1L << (id & 63));
        }
    }

    /** The active-domain guard matters if a variable was bound to an absent
     * constant by an earlier anchored star. It remains syntactically a variable. */
    long walk(VolumeGraph.Route route, int x, int y, boolean anchored, VolumeGraph.Weight weight) {
        if (y != 0 && weight != null) throw new IllegalArgumentException("unexpected pair weight");
        if (route.direct()) return graph.scan(route.links()[0], x, y, weight);
        if (x <= 0) throw new IllegalArgumentException("unbound traversal");
        int first = size;
        try {
            root = x;
            loop = route.kind() != PathBlock.Operation.PLUS && (anchored || graph.active(x));
            meter.traverse();
            int start;
            try {
                enqueue(x);
                for (int i = first; i < size; i++) {
                    advance(route, at(i));
                    if (route.kind() == PathBlock.Operation.MAYBE) break;
                }
                if (y != 0) return (x == y ? loop : marked(y)) ? 1 : 0;
                start = loop ? first : first + 1;
            } finally {
                unmark(first);
            }
            if (weight == null && route.pair() == PathBlock.Pair.NONE) return size - start;
            long total = 0;
            int stop = size;
            for (int i = start; i < stop; i++) {
                int yCode = at(i);
                if (yCode > 0) total = addExact(total, weight == null ? 1 : weight.value(x, yCode));
            }
            return total;
        } finally {
            size = first;
        }
    }

    /** All free endpoints. Pay the whole active diagonal once for * and ?.
     * For +, even a diagonal pair requires a positive walk. */
    long open(VolumeGraph.Route route, boolean diagonal, VolumeGraph.Weight weight) {
        if (!diagonal && weight != null) throw new IllegalArgumentException("unexpected weighted pair");
        if (route.direct()) {
            if (!diagonal) return graph.scan(route.links()[0], 0, 0, null);
            return graph.scan(route.links()[0], 0, 0, (x, y) ->
                    x != y ? 0 : weight == null ? 1 : weight.value(x, y));
        }
        boolean identities = route.kind() != PathBlock.Operation.PLUS;
        if (identities && diagonal) {
            if (weight == null) return graph.activeCount();
            long total = 0;
            for (int x = 1; x < graph.limit(); x++) {
                if ((x & 4095) == 0) meter.check();
                if (graph.active(x)) total = addExact(total, weight.value(x, x));
            }
            return total;
        }
        int first = size;
        try {
            try {
                for (var link : route.links()) graph.scan(link, 0, 0, (x, y) -> {
                    enqueue(x);
                    return 0;
                });
            } finally {
                unmark(first);
            }
            int stop = size;
            long total = identities ? graph.activeCount() : 0;
            for (int i = first; i < stop; i++) {
                int x = at(i);
                long count = walk(route, x, diagonal ? x : 0, false, null);
                if (identities) count--;
                if (diagonal && count > 0 && weight != null) count = weight.value(x, x);
                total = addExact(total, count);
            }
            return total;
        } finally {
            size = first;
        }
    }
}
