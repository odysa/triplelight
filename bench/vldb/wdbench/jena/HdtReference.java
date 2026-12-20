import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.concurrent.TimeUnit;
import java.util.function.UnaryOperator;
import org.apache.jena.query.QueryCancelledException;
import org.apache.jena.query.QueryExecution;
import org.apache.jena.query.QueryParseException;
import org.apache.jena.query.ResultSet;
import org.apache.jena.query.ResultSetFormatter;
import org.apache.jena.rdf.model.Model;
import org.apache.jena.rdf.model.ModelFactory;
import org.apache.jena.sparql.resultset.ResultSetWrapper;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;
import org.rdfhdt.hdtjena.HDTGraph;

/** One mapped HDT, one complete SELECT per line, no query text in diagnostics. */
public final class HdtReference {
    private static final class Limit extends RuntimeException {
        final String status;

        Limit(String status) {
            this.status = status;
        }
    }

    private static final class Body extends ByteArrayOutputStream {
        final int cap;

        Body(int cap) {
            this.cap = cap;
        }

        @Override public void write(int b) {
            if (count == cap) throw new Limit("oversized_bytes");
            super.write(b);
        }

        @Override public void write(byte[] b, int offset, int n) {
            if (n > cap - count) throw new Limit("oversized_bytes");
            super.write(b, offset, n);
        }
    }

    private static void execute(Model graph, String query, long timeout, int rows, int bytes,
                                PrintStream wire) throws IOException {
        long start = System.nanoTime();
        long budget = TimeUnit.MILLISECONDS.toNanos(timeout);
        Body body = new Body(bytes);
        String status = "ok";
        int seen = 0;
        try (QueryExecution execution = QueryExecution.model(graph).query(query)
                .timeout(timeout, TimeUnit.MILLISECONDS).build()) {
            ResultSet result = new ResultSetWrapper(execution.execSelect()) {
                @Override public boolean hasNext() {
                    boolean more = super.hasNext();
                    if (System.nanoTime() - start > budget) throw new Limit("timeout");
                    // Accept exactly the cap only after observing end of stream.
                    if (more && getRowNumber() >= rows) throw new Limit("oversized_rows");
                    return more;
                }
            };
            ResultSetFormatter.outputAsJSON(body, result);
            seen = result.getRowNumber();
        } catch (Limit e) {
            status = e.status;
        } catch (QueryCancelledException e) {
            status = "timeout";
        } catch (QueryParseException e) {
            status = "syntax";
        } catch (RuntimeException e) {
            status = "error";
        }
        long ns = System.nanoTime() - start;
        // A cancelled iterator must never be mistaken for a complete answer.
        if (status.equals("ok") && ns > budget) status = "timeout";
        boolean ok = status.equals("ok");
        wire.println(status + " " + ns + " " + seen + " " + (ok ? body.size() : 0));
        if (ok) body.writeTo(wire);
        wire.flush();
    }

    public static void main(String[] args) throws Exception {
        run(args, UnaryOperator.identity());
    }

    static void run(String[] args, UnaryOperator<HDT> view) throws Exception {
        PrintStream wire = System.out;
        System.setOut(new PrintStream(OutputStream.nullOutputStream()));
        long timeout = Long.parseLong(args[1]);
        int rows = Integer.parseInt(args[2]);
        int bytes = Integer.parseInt(args[3]);
        long subjects = Long.parseLong(args[4]);
        try (HDT hdt = HDTManager.mapHDT(Path.of(args[0]))) {
            if (args.length > 5) HdtIndex.load(hdt, Path.of(args[5]));
            if (subjects > 0 && hdt.getDictionary().getNsubjects() != subjects) {
                throw new IOException("wrong subject count");
            }
            Model graph = ModelFactory.createModelForGraph(new HDTGraph(view.apply(hdt), false));
            wire.println("ready " + hdt.getTriples().getNumberOfElements());
            wire.flush();
            var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
            for (String line; (line = input.readLine()) != null;) {
                execute(graph, line, timeout, rows, bytes, wire);
            }
            graph.close();
        }
    }
}
