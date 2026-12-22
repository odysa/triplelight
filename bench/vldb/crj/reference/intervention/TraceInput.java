import java.io.BufferedReader;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;

/** Read the exact SELECTs and the command stream before opening the graph. */
record TraceInput(Mode mode, List<Question> queries, List<Call> calls) {
    enum Mode {
        BASE, REPLAY, LIVE_BASE, LIVE_HINT;

        boolean live() { return this == LIVE_BASE || this == LIVE_HINT; }
        boolean candidate() { return this == REPLAY || this == LIVE_HINT; }
    }

    record Question(PathTree tree, String status) {
        static Question parse(String line) {
            try {
                return new Question(PathTree.parse(line), "ready");
            } catch (PathBlock.Invalid e) {
                return new Question(null, e.getMessage());
            }
        }
    }

    record Call(String phase, int index, long stop, long[] hints, String expected) {
        static Call parse(String line, Mode mode, int queries, boolean fixture) {
            var parts = line.split(" ", -1);
            if (parts.length != 5) throw new IllegalArgumentException("packet width");
            var phase = parts[0];
            int index = Integer.parseInt(parts[1]);
            long stop = Long.parseLong(parts[2]);
            var expected = parts[4];
            if (index < 0 || index >= queries || stop < -1 || (mode != Mode.REPLAY && stop != 0))
                throw new IllegalArgumentException("invalid command");
            if (!(mode == Mode.REPLAY ? expected.matches("[0-9a-f]{64}") : expected.equals("-")))
                throw new IllegalArgumentException("missing or extraneous state");
            if (mode.live() != phase.equals("live") || (!fixture && phase.equals("abort")))
                throw new IllegalArgumentException("inconsistent phase");
            long[] hints = null;
            if (!parts[3].equals("-")) {
                if (!mode.candidate() || stop != 0) throw new IllegalArgumentException("unexpected hint");
                var fields = parts[3].split(",", -1);
                hints = new long[fields.length];
                boolean present = false;
                for (int i = 0; i < hints.length; i++) {
                    long n = Long.parseLong(fields[i]);
                    if (n < -1 || n == 0) throw new IllegalArgumentException("nonpositive hint");
                    hints[i] = n;
                    present |= n > 0;
                }
                if (!present) throw new IllegalArgumentException("empty hint");
            }
            return new Call(phase, index, stop, hints, expected);
        }

        long allowance(Mode mode, long elapsed) {
            int seconds = switch (phase) {
                case "primary", "secondary", "live" -> 4;
                case "repeat" -> 20;
                case "abort" -> 0;
                default -> throw new IllegalArgumentException("unknown phase");
            };
            int limit = switch (phase) {
                case "primary", "abort" -> 1360;
                case "repeat" -> 1450;
                case "secondary" -> 1550;
                case "live" -> 120;
                default -> throw new IllegalArgumentException("unknown deadline");
            };
            if (mode == Mode.REPLAY) {
                seconds = 60;
                limit = 1700;
            }
            return Math.min(seconds * 1_000_000_000L, limit * 1_000_000_000L - elapsed);
        }
    }

    static TraceInput read(BufferedReader reader, boolean fixture) throws IOException {
        var header = reader.readLine().split(" ", -1);
        if (header.length != 3) throw new IllegalArgumentException("invalid header");
        var mode = Mode.valueOf(header[0]);
        int size = Integer.parseInt(header[1]);
        int count = Integer.parseInt(header[2]);
        if (size < 1 || count < 1 || (!fixture && (size != 481 || count != (mode.live() ? 58 : 558))))
            throw new IllegalArgumentException("roster size");
        var queries = new ArrayList<Question>();
        var calls = new ArrayList<Call>();
        for (int i = 0; i < size; i++) queries.add(Question.parse(reader.readLine()));
        for (int i = 0; i < count; i++) calls.add(Call.parse(reader.readLine(), mode, size, fixture));
        if (reader.readLine() != null) throw new IllegalArgumentException("extra input");
        return new TraceInput(mode, queries, calls);
    }
}
