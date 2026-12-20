import java.io.BufferedOutputStream;
import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.security.DigestOutputStream;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.concurrent.TimeUnit;
import org.apache.jena.query.QueryCancelledException;
import org.apache.jena.query.QueryExecution;
import org.apache.jena.query.QueryParseException;
import org.apache.jena.query.ResultSetFormatter;
import org.apache.jena.rdf.model.Model;
import org.apache.jena.rdf.model.ModelFactory;
import org.apache.jena.sparql.resultset.ResultSetWrapper;
import org.rdfhdt.hdt.hdt.HDTManager;
import org.rdfhdt.hdtjena.HDTGraph;

/** Untimed derived-graph verification. Only a closed, complete file can receive an acknowledgement. */
public final class HdtSpool {
    private static final class Limit extends RuntimeException {
        Limit(String status) { super(status); }
    }

    private static final class Capped extends OutputStream {
        final OutputStream out;
        long remaining;
        Capped(OutputStream out, long remaining) {
            this.out = out;
            this.remaining = remaining;
        }

        @Override public void write(int b) { write(new byte[] { (byte)b }, 0, 1); }

        @Override public void write(byte[] b, int offset, int n) {
            if (n > remaining) throw new Limit("oversized_bytes");
            remaining -= n;
            // A formatter can swallow checked write failures. Never acknowledge a partial file.
            try {
                out.write(b, offset, n);
            } catch (IOException e) {
                throw new Limit("io_error");
            }
        }
    }

    private static String capture(Model graph, String query, long timeout, int rows, long bytes) throws Exception {
        var path = Path.of(System.getProperty("java.io.tmpdir"), "answer.json");
        var sha = MessageDigest.getInstance("SHA-256");
        long start = System.nanoTime();
        long budget = TimeUnit.MILLISECONDS.toNanos(timeout);
        int seen;
        try (var execution = QueryExecution.model(graph).query(query).timeout(timeout, TimeUnit.MILLISECONDS).build();
             var file = new BufferedOutputStream(Files.newOutputStream(path, StandardOpenOption.CREATE_NEW))) {
            var result = new ResultSetWrapper(execution.execSelect()) {
                boolean drained;
                @Override public boolean hasNext() {
                    boolean more = super.hasNext();
                    if (System.nanoTime() - start > budget) throw new Limit("timeout");
                    if (more && getRowNumber() >= rows) throw new Limit("oversized_rows");
                    drained = !more;
                    return more;
                }
            };
            var output = new Capped(new DigestOutputStream(file, sha), bytes);
            ResultSetFormatter.outputAsJSON(output, result);
            if (!result.drained) return "error";
            seen = result.getRowNumber();
        } catch (Limit e) {
            return e.getMessage();
        } catch (QueryCancelledException e) {
            return "timeout";
        } catch (QueryParseException e) {
            return "syntax";
        } catch (IOException e) {
            return "io_error";
        } catch (RuntimeException e) {
            return "error";
        }
        if (System.nanoTime() - start > budget) return "timeout";
        return "ok " + seen + " " + Files.size(path) + " " + HexFormat.of().formatHex(sha.digest());
    }

    public static void main(String[] args) throws Exception {
        PrintStream wire = System.out;
        System.setOut(new PrintStream(OutputStream.nullOutputStream()));
        long timeout = Long.parseLong(args[1]);
        int rows = Integer.parseInt(args[2]);
        long bytes = Long.parseLong(args[3]);
        long subjects = Long.parseLong(args[4]);
        try (var source = HDTManager.mapHDT(Path.of(args[0]))) {
            HdtIndex.load(source, Path.of(args[5]));
            if (subjects > 0 && source.getDictionary().getNsubjects() != subjects) {
                throw new IOException("wrong subject count");
            }
            var view = HdtVariant.checkedView(source, args);
            Model graph = ModelFactory.createModelForGraph(new HDTGraph(view, false));
            wire.println("ready " + view.getTriples().getNumberOfElements());
            wire.flush();
            var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
            for (String line; (line = input.readLine()) != null;) {
                wire.println(capture(graph, line, timeout, rows, bytes));
                wire.flush();
            }
            graph.close();
        }
    }
}
