import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import org.apache.jena.query.Query;
import org.apache.jena.query.QueryExecution;
import org.apache.jena.query.QueryFactory;
import org.apache.jena.query.ResultSetFormatter;
import org.apache.jena.rdf.model.Model;
import org.apache.jena.rdf.model.ModelFactory;
import org.apache.jena.riot.Lang;
import org.apache.jena.riot.RDFDataMgr;

/** Emit one independent SELECT result as SPARQL Results JSON. */
public final class ArqCrossover {
    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            throw new IllegalArgumentException("expected a fixture .nt and a query .rq");
        }
        Model model = ModelFactory.createDefaultModel();
        try {
            try (InputStream input = Files.newInputStream(Path.of(args[0]))) {
                RDFDataMgr.read(model, input, Lang.NTRIPLES);
            }
            if (model.size() != 227328L) {
                throw new IllegalArgumentException("unexpected graph size");
            }
            Query query = QueryFactory.create(Files.readString(Path.of(args[1])));
            if (!query.isSelectType()) {
                throw new IllegalArgumentException("expected SELECT");
            }
            try (QueryExecution run = QueryExecution.create(query, model)) {
                ResultSetFormatter.outputAsJSON(System.out, run.execSelect());
            }
        } finally {
            model.close();
        }
    }
}
