import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import org.rdfhdt.hdt.enums.RDFNotation;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;
import org.rdfhdt.hdt.options.HDTOptions;

/** Fixture builder only. The source graph for a real run is the published HDT. */
public final class TinyHdt {
    public static void main(String[] args) throws Exception {
        Path source = Path.of(args[0]);
        if (!source.toString().endsWith(".nt") || Files.size(source) > 1_048_576) {
            throw new IllegalArgumentException("expected small N-Triples fixture");
        }
        try (HDT hdt = HDTManager.generateHDT(source, "urn:fixture:", RDFNotation.NTRIPLES,
                                             HDTOptions.of(), null);
             var stream = Files.newOutputStream(Path.of(args[1]), StandardOpenOption.CREATE_NEW)) {
            hdt.saveToHDT(stream, null);
        }
    }
}
