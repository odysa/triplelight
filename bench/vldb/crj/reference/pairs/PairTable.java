import java.util.Arrays;

/** Exact paired-object frequency table. Only contention and capacity depend on the hash. */
final class PairTable {
    private static final int BITS = 57;
    private static final long MASK = (1L << BITS) - 1;
    private static final int MARKER = 127;
    private static final long MAX_PROBES = 1L << 31;

    private final long[] cells;
    private final int[] slots, high;
    private final int objects, subjects;
    private final int cellLimit, highLimit;
    private int distinct, promoted, longest;
    private long probes, accepted, incremental;
    private String refusal;

    PairTable(int subjects, int objects, int power) {
        if (power < 10 || power > 25 || subjects < 1 || objects < 1 || (long) objects * objects > MASK)
            throw new IllegalArgumentException("dictionary or table bound");
        this.subjects = subjects;
        this.objects = objects;
        cells = new long[1 << power];
        slots = new int[1 << (power - 7)];
        high = new int[slots.length];
        cellLimit = cells.length / 8 * 7;
        highLimit = slots.length / 8 * 7;
    }

    long payload() { return 8L * cells.length + 8L * slots.length; }

    void clear() {
        Arrays.fill(cells, 0);
        Arrays.fill(slots, 0);
        Arrays.fill(high, 0);
        distinct = promoted = longest = 0;
        probes = accepted = incremental = 0;
        refusal = null;
    }

    void refuse(String reason) { if (refusal == null) refusal = reason; }
    boolean live() { return refusal == null; }

    private static long mix(long x) {
        x = (x ^ (x >>> 30)) * 0xbf58476d1ce4e5b9L;
        x = (x ^ (x >>> 27)) * 0x94d049bb133111ebL;
        return x ^ (x >>> 31);
    }

    private boolean visit(int length) {
        longest = Math.max(longest, length);
        if (++probes > MAX_PROBES) refuse("probes");
        return live();
    }

    // Keys are stable because insertion never moves or deletes a primary slot.
    private int incrementHigh(int slot, boolean insert) {
        int key = slot + 1;
        int i = (int) mix(key) & (slots.length - 1);
        for (int length = 1; visit(length); length++, i = (i + 1) & (slots.length - 1)) {
            if (slots[i] == 0) {
                if (!insert) throw new IllegalStateException("lost promotion");
                if (promoted == highLimit) {
                    refuse("promotions");
                    break;
                }
                promoted++;
                slots[i] = key;
                high[i] = MARKER + 1;
                return MARKER;
            }
            if (slots[i] == key) {
                if (insert) throw new IllegalStateException("duplicate promotion");
                int old = high[i];
                high[i] = Math.incrementExact(old);
                return old;
            }
        }
        return 0;
    }

    /** Partition -1 selects all keys. Partitions 0 and 1 split on the mixed high bit. */
    void add(int x, int y, int partition) {
        if (!live()) return;
        if (x < 1 || y < 1 || x > objects || y > objects || partition < -1 || partition > 1)
            throw new IllegalArgumentException("invalid feature pair");
        long key = (long) (x - 1) * objects + y;
        long hash = mix(key);
        if (partition != -1 && partition != (hash >>> 63)) return;
        int i = (int) hash & (cells.length - 1);
        for (int length = 1; visit(length); length++, i = (i + 1) & (cells.length - 1)) {
            long entry = cells[i];
            if (entry == 0) {
                if (distinct == cellLimit) {
                    refuse("slots");
                    return;
                }
                distinct++;
                cells[i] = key;
                accepted++;
                incremental = Math.incrementExact(incremental);
                return;
            }
            if ((entry & MASK) != key) continue;
            int code = (int) (entry >>> BITS);
            int old = code + 1;
            if (old >= MARKER) old = incrementHigh(i, code < MARKER);
            if (!live()) return;
            if (old >= subjects) throw new IllegalStateException("too many members at a key");
            if (code < MARKER) cells[i] = key | ((long) old << BITS);
            incremental = Math.addExact(incremental, 2L * old + 1);
            accepted++;
            return;
        }
    }

    /** Independently sum direct cells and promoted counts, with an exact marker census. */
    Result finish() {
        if (!live()) return new Result(refusal, accepted, distinct, promoted, probes, longest, 0, 0, -1);
        int normal = 0, markers = 0, seen = 0, maximum = 0, singletons = 0;
        long factors = 0, squares = 0;
        for (long word : cells) {
            if (word == 0) continue;
            int code = (int) (word >>> BITS);
            if (code == MARKER) {
                markers++;
                continue;
            }
            normal++;
            if (code == 0) singletons++;
            int count = code + 1;
            maximum = Math.max(maximum, count);
            factors = Math.addExact(factors, count);
            squares = Math.addExact(squares, (long) count * count);
        }
        for (int i = 0; i < slots.length; i++) {
            if (slots[i] == 0) continue;
            int count = high[i];
            if (count <= MARKER || count > subjects || (cells[slots[i] - 1] >>> BITS) != MARKER)
                throw new IllegalStateException("invalid high count");
            seen++;
            maximum = Math.max(maximum, count);
            factors = Math.addExact(factors, count);
            squares = Math.addExact(squares, (long) count * count);
        }
        if (normal + markers != distinct || markers != promoted || seen != promoted
                || factors != accepted || squares != incremental)
            throw new IllegalStateException("inconsistent second moment");
        return new Result("count", accepted, distinct, promoted, probes, longest, maximum, singletons, squares);
    }

    record Result(String status, long accepted, int distinct, int promoted, long probes,
                  int longest, int maximum, int singletons, long rows) {
        void write(int partition) {
            System.out.printf("T %d %s %d %d %d %d %d %d %d %s%n", partition, status,
                    accepted, distinct, promoted, probes, longest, maximum, singletons, rows < 0 ? "-" : rows);
        }

        boolean retryable() {
            return status.equals("slots") || status.equals("promotions") || status.equals("probes");
        }
    }
}
