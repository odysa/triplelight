import static org.rdfhdt.hdt.options.HDTOptionsKeys.*;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;
import org.rdfhdt.hdt.listener.ProgressListener;
import org.rdfhdt.hdt.options.ControlInformation;
import org.rdfhdt.hdt.options.HDTOptions;
import org.rdfhdt.hdt.triples.TriplesPrivate;
import org.rdfhdt.hdt.util.io.CountInputStream;

/** Explicit FOQ storage. Automatic index generation can overwrite files beside the HDT. */
public final class HdtIndex {
    static void load(HDT hdt, Path path) throws IOException {
        try (var input = new CountInputStream(new BufferedInputStream(Files.newInputStream(path)))) {
            var control = new ControlInformation();
            control.load(input);
            var triples = (TriplesPrivate) hdt.getTriples();
            triples.mapIndex(input, path.toFile(), control, ProgressListener.ignore());
            if (input.read() != -1) throw new IOException("trailing index bytes");
        }
    }

    public static void main(String[] args) throws IOException {
        Path source = Path.of(args[0]);
        Path output = Path.of(args[1]);
        long expected = Long.parseLong(args[2]);
        long subjects = Long.parseLong(args[3]);
        HDTOptions options = HDTOptions.of(
            BITMAPTRIPLES_INDEX_METHOD_KEY, BITMAPTRIPLES_INDEX_METHOD_VALUE_DISK,
            BITMAPTRIPLES_SEQUENCE_DISK, true,
            BITMAPTRIPLES_SEQUENCE_DISK_SUBINDEX, true,
            BITMAPTRIPLES_DISK_WORKER_KEY, 1,
            BITMAPTRIPLES_DISK_CHUNK_SIZE_KEY, Long.parseLong(args[4]),
            BITMAPTRIPLES_DISK_KWAY_KEY, 5,
            BITMAPTRIPLES_DISK_BUFFER_SIZE_KEY, 128 << 10
        );
        try (HDT hdt = HDTManager.mapHDT(source)) {
            if (hdt.getTriples().getNumberOfElements() != expected
                    || (subjects > 0 && hdt.getDictionary().getNsubjects() != subjects)) {
                throw new IOException("unexpected graph cardinality");
            }
            var triples = (TriplesPrivate) hdt.getTriples();
            triples.generateIndex(ProgressListener.ignore(), options, hdt.getDictionary());
            try (var out = new BufferedOutputStream(Files.newOutputStream(output, StandardOpenOption.CREATE_NEW))) {
                triples.saveIndex(out, new ControlInformation(), ProgressListener.ignore());
            }
        }
        // Validate a fresh read before the supervisor publishes the index receipt.
        try (HDT hdt = HDTManager.mapHDT(source)) {
            load(hdt, output);
        }
    }
}
