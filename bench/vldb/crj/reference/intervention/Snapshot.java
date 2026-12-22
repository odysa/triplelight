import java.io.ByteArrayOutputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Comparator;
import java.util.HexFormat;
import java.util.Map;
import java.util.TreeMap;

/** Canonical image of every semantic cache entry. Ignore unused queue pages and hash table layout. */
final class Snapshot {
    private final MessageDigest digest;
    private final ByteBuffer block = ByteBuffer.allocate(64 * 1024);

    Snapshot() throws Exception {
        digest = MessageDigest.getInstance("SHA-256");
    }

    private static Object read(Object owner, String name) throws ReflectiveOperationException {
        var field = owner.getClass().getDeclaredField(name);
        field.setAccessible(true);
        return field.get(owner);
    }

    private static void text(DataOutputStream out, String value) throws IOException {
        if (value == null) {
            out.writeInt(-1);
        } else {
            var bytes = value.getBytes(StandardCharsets.UTF_8);
            out.writeInt(bytes.length);
            out.write(bytes);
        }
    }

    private static void route(DataOutputStream out, PathBlock.Route path) throws IOException {
        out.writeInt(path.kind().ordinal());
        out.writeInt(path.pair().ordinal());
        out.writeInt(path.choices().size());
        for (var step : path.choices()) {
            text(out, step.predicate());
            out.writeBoolean(step.inverse());
        }
    }

    private static void edge(DataOutputStream out, PathTree.Edge pattern) throws IOException {
        out.writeInt(pattern.routes().size());
        for (var p : pattern.routes()) route(out, p);
        var next = pattern.child();
        out.writeInt(next.tests().size());
        for (var test : next.tests()) {
            route(out, test.route());
            text(out, test.target());
        }
        out.writeInt(next.edges().size());
        for (var e : next.edges()) edge(out, e);
    }

    @SuppressWarnings("unchecked")
    private static void metadata(DataOutputStream out, Object counter) throws Exception {
        var names = (Map<?, Integer>) read(counter, "names");
        out.writeInt(names.size());
        var ordered = names.entrySet().stream().sorted(Comparator.comparingInt(Map.Entry::getValue)).toList();
        int expected = 0;
        for (var entry : ordered) {
            if (entry.getValue() != ++expected) throw new IllegalStateException("noncompact signatures");
            out.writeInt(entry.getValue());
            out.writeBoolean((boolean) read(entry.getKey(), "anchored"));
            edge(out, (PathTree.Edge) read(entry.getKey(), "edge"));
        }
        var graph = read(counter, "graph");
        out.writeInt((int) read(graph, "absent"));
        var codes = (Map<String, Integer>) read(graph, "codes");
        out.writeInt(codes.size());
        for (var item : new TreeMap<>(codes).entrySet()) {
            text(out, item.getKey());
            out.writeInt(item.getValue());
        }
        var rules = (Map<PathBlock.Route, VolumeGraph.Route>) read(graph, "rules");
        var entries = new TreeMap<ByteBuffer, VolumeGraph.Route>();
        for (var entry : rules.entrySet()) {
            var bytes = new ByteArrayOutputStream();
            route(new DataOutputStream(bytes), entry.getKey());
            if (entries.put(ByteBuffer.wrap(bytes.toByteArray()), entry.getValue()) != null)
                throw new IllegalStateException("nonunique route encoding");
        }
        out.writeInt(entries.size());
        for (var entry : entries.entrySet()) {
            out.write(entry.getKey().array());
            var p = entry.getValue();
            out.writeInt(p.kind().ordinal());
            out.writeInt(p.pair().ordinal());
            out.writeInt(p.links().length);
            for (var link : p.links()) {
                out.writeInt(link.predicate());
                out.writeBoolean(link.inverse());
            }
        }
    }

    private void add(long[] array) {
        digest.update(block.clear().putLong(array.length).flip());
        var longs = block.clear().asLongBuffer();
        for (int at = 0; at < array.length; at += longs.capacity()) {
            int n = Math.min(longs.capacity(), array.length - at);
            longs.clear().put(array, at, n);
            digest.update(block.array(), 0, Long.BYTES * n);
        }
    }

    private static void clear(long[] array) {
        if (array == null) return;
        long dirty = 0;
        for (long word : array) dirty |= word;
        if (dirty != 0) throw new IllegalStateException("residual visited bit");
    }

    String image(Object counter) throws Exception {
        var reach = read(counter, "reach");
        if ((int) read(reach, "size") != 0) throw new IllegalStateException("incomplete traversal");
        clear((long[]) read(reach, "seen"));
        clear((long[]) read(reach, "interior"));
        var bytes = new ByteArrayOutputStream();
        metadata(new DataOutputStream(bytes), counter);
        digest.update(bytes.toByteArray());
        add((long[]) read(counter, "cells"));
        add((long[]) read(counter, "answers"));
        return HexFormat.of().formatHex(digest.digest());
    }
}
