import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

import org.rdfhdt.hdt.enums.RDFNotation;
import org.rdfhdt.hdt.hdt.HDTManager;
import org.rdfhdt.hdt.options.HDTOptions;

/** Test-only adapter. Not compiled into the registered collector. */
public final class HdtWitnessFixture {
    public static void main(String[] args) throws Exception {
        var graph = Path.of(args[0]);
        if (!graph.toString().endsWith(".nt") || Files.size(graph) > 16_384)
            throw new IllegalArgumentException("small N-Triples fixture required");
        var out = System.out;
        System.setOut(new PrintStream(OutputStream.nullOutputStream()));
        try (var fixture = HDTManager.generateHDT(graph, "urn:fixture:", RDFNotation.NTRIPLES, HDTOptions.of(), null)) {
            var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
            HdtWitness.serve(fixture, input, out);
        }
    }
}
