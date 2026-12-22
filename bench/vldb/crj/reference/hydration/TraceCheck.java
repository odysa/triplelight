import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.Map;
import java.util.TreeMap;
import org.rdfhdt.hdt.hdt.HDTManager;

/** Only small generated graphs. Compare logical state after every request. */
final class TraceCheck {
    private static void verify(boolean ok, String detail) {
        if (!ok) throw new AssertionError(detail);
    }

    private static Object field(Object target, String name) throws ReflectiveOperationException {
        var f = target.getClass().getDeclaredField(name);
        f.setAccessible(true);
        return f.get(target);
    }

    private static Map<Integer,String> names(Object source) throws ReflectiveOperationException {
        var result = new TreeMap<Integer,String>();
        var entries = (Map<?,?>)field(source, "names");
        entries.forEach((k,v) -> result.put((Integer)v, k.toString()));
        verify(result.size() == entries.size(), "duplicate ID");
        return result;
    }

    private static void state(VolumeCount left, HydratedCount right) throws ReflectiveOperationException {
        for (var name : new String[]{"cells", "answers"})
            verify(Arrays.equals((long[])field(left, name), (long[])field(right, name)), name);
        verify(names(left).equals(names(right)), "signature IDs");
        Object a = field(left, "graph"), b = field(right, "graph");
        for (var name : new String[]{"codes", "absent"})
            verify(field(a, name).equals(field(b, name)), name);
        var first = (Map<?,?>)field(a, "rules");
        var second = (Map<?,?>)field(b, "rules");
        verify(first.keySet().equals(second.keySet()), "compiled routes");
        for (var key : first.keySet()) {
            var x = (VolumeGraph.Route)first.get(key);
            var y = (VolumeGraph.Route)second.get(key);
            verify(x.kind() == y.kind() && x.pair() == y.pair()
                   && Arrays.equals(x.links(), y.links()), "route");
        }
        for (var counter : new Object[]{left, right}) {
            Object reach = field(counter, "reach");
            verify(field(reach, "size").equals(0), "queue");
            for (var name : new String[]{"seen", "interior"}) {
                long[] bits = (long[])field(reach, name);
                if (bits != null) for (long word : bits) verify(word == 0, name);
            }
        }
    }

    private static long read(VolumeCount counter, PathTree question, VolumeMeter meter) {
        meter.begin(4_000_000_000L);
        return counter.evaluate(question);
    }

    public static void main(String[] args) throws Exception {
        try (var base = HDTManager.mapHDT(Path.of(args[0]))) {
            verify(base.getTriples().getNumberOfElements() <= 1024, "fixture only");
            var m = new VolumeMeter();
            var n = new VolumeMeter();
            var first = new VolumeCount(new VolumeGraph(base, m), m, true);
            var second = new HydratedCount(new VolumeGraph(base, n), n, true);
            var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
            int size = 0;
            String initial = null;
            for (String line; (line = input.readLine()) != null; size++) {
                var fields = line.split("\t", 3);
                long expected = Long.parseLong(fields[0]);
                long[] hints = Arrays.stream(fields[1].split(",")).mapToLong(Long::parseLong).toArray();
                var query = PathTree.parse(fields[2]);
                if (initial == null) initial = fields[2];
                long original = read(first, query, m);
                verify(original == expected, "original answer " + size);
                n.begin(4_000_000_000L);
                long actual = second.evaluate(query, hints);
                verify(actual == expected, "replacement answer " + size);
                state(first, second);
                System.out.println("V " + size + " " + actual + " " + m.fields() + " " + n.fields());
            }

            var cold = new VolumeCount(new VolumeGraph(base, m), m, true);
            var omitted = new VolumeCount(new VolumeGraph(base, n), n, true);
            var question = PathTree.parse(initial);
            long value = read(cold, question, m);
            verify(read(cold, question, m) == value && read(omitted, question, n) == value, "blind omission");
            verify(!m.fields().equals(n.fields()), "missing counterexample");
            System.out.println("B " + m.fields() + " " + n.fields());
            var pinned = new HydratedCount(new VolumeGraph(base, m), m, true);
            var nested = PathTree.parse("SELECT * WHERE { <urn:a> <urn:p> ?x . ?x <urn:p> ?y }");
            try {
                m.begin(4_000_000_000L);
                pinned.evaluate(nested, new long[]{1});
                throw new AssertionError("nested substitution accepted");
            } catch (IllegalArgumentException ex) {
                verify("nested cache".equals(ex.getMessage()), "wrong refusal");
            }
            System.out.println("E " + size + " " + ((long[])field(first, "cells")).length + " nested");
        }
    }
}
