import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.TimeUnit;
import org.apache.jena.datatypes.xsd.XSDDatatype;
import org.apache.jena.graph.NodeFactory;
import org.apache.jena.query.QueryParseException;
import org.apache.jena.query.ResultSetFormatter;
import org.apache.jena.sparql.core.Var;
import org.apache.jena.sparql.engine.ResultSetStream;
import org.apache.jena.sparql.engine.binding.Binding;
import org.apache.jena.sparql.engine.binding.BindingBuilder;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;

/** A bounded scalar and, when small enough, a complete typed SELECT.
 * A truncated SELECT is always discarded. Never print query text. */
public final class OptionalReference {
    private static final class Capacity extends RuntimeException {}

    private static final class Body extends ByteArrayOutputStream {
        final int limit;
        Body(int limit) { this.limit = limit; }
        @Override public void write(int b) {
            if (count == limit) throw new Capacity();
            super.write(b);
        }
        @Override public void write(byte[] data, int start, int size) {
            if (size > limit - count) throw new Capacity();
            super.write(data, start, size);
        }
    }

    private static Body json(List<Var> columns, List<Binding> bindings, int bytes) {
        var result = new Body(bytes);
        ResultSetFormatter.outputAsJSON(result, ResultSetStream.create(columns, bindings.iterator()));
        return result;
    }

    private record Service(HDT raw, HDT view, long[] mapped, int rows, int bytes, long nanos) {
        void execute(String text, PrintStream wire) throws Exception {
            long stop = System.nanoTime() + nanos;
            var query = QueryShape.parse(text);
            var solver = new HdtBag(raw, view, mapped, query.columns(), rows, stop);
            var result = solver.evaluate(query.components());
            var variable = Var.alloc("n");
            var value = NodeFactory.createLiteral(result.count().toString(), XSDDatatype.XSDinteger);
            var binding = BindingBuilder.create().add(variable, value).build();
            Body scalar = json(List.of(variable), List.of(binding), 4096);
            String status = "oversized_rows";
            Body bag = null;
            if (result.rows() != null) {
                try {
                    bag = json(query.columns(), result.rows(), bytes);
                    status = "ok";
                } catch (Capacity e) {
                    status = "oversized_bytes";
                }
            }
            if (System.nanoTime() - stop >= 0) throw new HdtBag.Deadline();
            wire.println("ok " + result.count() + " " + scalar.size() + " " + status + " "
                         + (bag == null ? 0 : bag.size()) + " " + query.components().size() + " "
                         + result.searches() + " " + result.visits() + " " + result.leaves() + " "
                         + result.mappedHits() + " " + result.rawConstants() + " " + result.aliasConstants());
            scalar.writeTo(wire);
            if (bag != null) bag.writeTo(wire);
        }
    }

    private static long[] replacements(String[] args) {
        if (args.length == 6) return new long[0];
        var mapped = new long[55];
        mapped[0] = Long.parseLong(args[6]);
        for (int i = 1; i < mapped.length; i++) mapped[i] = Long.parseLong(args[i+9]);
        Arrays.sort(mapped);
        return mapped;
    }

    public static void main(String[] args) throws Exception {
        PrintStream wire = System.out;
        System.setOut(new PrintStream(OutputStream.nullOutputStream()));
        var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        if (args.length == 1 && args[0].equals("syntax")) {
            for (String line; (line = input.readLine()) != null;) {
                var syntax = QueryShape.parse(line);
                wire.println(syntax.columns().size() + " " + syntax.components().size());
            }
            return;
        }
        try (HDT raw = HDTManager.mapHDT(Path.of(args[0]))) {
            if (!args[5].equals("-")) HdtIndex.load(raw, Path.of(args[5]));
            if (raw.getDictionary().getNsubjects() != Long.parseLong(args[4])) {
                throw new IllegalArgumentException("subject cardinality");
            }
            HDT view = args.length == 6 ? raw : HdtVariant.checkedView(raw, args);
            var solver = new Service(raw, view, replacements(args), Integer.parseInt(args[2]),
                                     Integer.parseInt(args[3]), TimeUnit.MILLISECONDS.toNanos(Long.parseLong(args[1])));
            wire.println("ready " + view.getTriples().getNumberOfElements());
            wire.flush();
            for (String line; (line = input.readLine()) != null;) {
                try {
                    solver.execute(line, wire);
                } catch (UnsupportedOperationException | QueryParseException e) {
                    wire.println("unsupported");
                } catch (HdtBag.Deadline e) {
                    wire.println("timeout");
                } catch (ArithmeticException e) {
                    wire.println("overflow");
                } catch (RuntimeException e) {
                    wire.println("error");
                }
                wire.flush();
                if (wire.checkError()) throw new IllegalStateException("output failed");
            }
        }
    }
}
