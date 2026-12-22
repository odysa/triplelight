import java.util.HashMap;
import java.util.Map;

/** No graph. Compare exact frequencies at every update, including signed packed cells. */
final class PairTableCheck {
    private record Key(int x, int y) {}

    private static void require(boolean test) {
        if (!test) throw new IllegalStateException("table check failed");
    }

    private static long verify(PairTable table, Map<Key, Integer> counts) {
        long n = 0, f = 0;
        int heavy = 0, single = 0, maximum = 0;
        for (int d : counts.values()) {
            n += (long) d * d;
            f += d;
            if (d >= 128) heavy++;
            if (d == 1) single++;
            maximum = Math.max(maximum, d);
        }
        var result = table.finish();
        require(result.rows() == n && result.accepted() == f && result.distinct() == counts.size()
                && result.promoted() == heavy && result.maximum() == maximum && result.singletons() == single);
        return n;
    }

    private static void fill(PairTable table, int keys, int copies, String expected) {
        table.clear();
        for (int d = 0; d < copies; d++)
            for (int k = 1; k <= keys; k++) table.add(1, k, -1);
        var result = table.finish();
        require(result.status().equals(expected));
        if (expected.equals("count")) {
            require(result.rows() == (long) keys * copies * copies);
        } else {
            require(result.rows() == -1 && result.retryable());
        }
        System.out.printf("C %d %d %s %d %d %d %d%n", keys, copies, result.status(),
                result.accepted(), result.distinct(), result.promoted(), result.longest());
    }

    public static void main(String[] args) {
        int objects = 379_625_062;
        var table = new PairTable(10_000, objects, 10);
        var counts = new HashMap<Key, Integer>();
        Key[] keys = {new Key(1, 1), new Key(objects, objects), new Key(1, objects), new Key(objects, 1),
                new Key(2, 1), new Key(objects, objects - 1), new Key(2, 2)};
        int inspected = 0;
        verify(table, counts);
        for (int d = 1; d <= 2_048; d++) {
            for (var key : keys) {
                table.add(key.x, key.y, -1);
                counts.merge(key, 1, Integer::sum);
                verify(table, counts);
                inspected++;
            }
        }
        System.out.printf("V %d %d%n", inspected, verify(table, counts));
        fill(table, 896, 1, "count");
        fill(table, 897, 1, "slots");
        fill(table, 7, 128, "count");
        fill(table, 8, 128, "promotions");
        table.clear();
        long sum = 0;
        for (int part = 0; part < 2; part++) {
            table.clear();
            for (int i = 1; i <= 1_024; i++)
                for (int d = 0; d < 3; d++) table.add(i, 1, part);
            var result = table.finish();
            require(result.status().equals("count"));
            sum += result.rows();
        }
        require(sum == 9L * 1_024);
        try {
            new PairTable(10_000, objects + 1, 10);
            throw new IllegalStateException("oversized dictionary admitted");
        } catch (IllegalArgumentException expected) {
            // One object beyond the 57-bit pair domain.
        }
        System.out.printf("E %d%n", sum);
    }
}
