import java.nio.file.Path;
import java.util.BitSet;
import java.util.concurrent.TimeUnit;
import org.apache.jena.query.QueryExecution;
import org.apache.jena.rdf.model.ModelFactory;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;
import org.rdfhdt.hdt.triples.TripleID;
import org.rdfhdt.hdtjena.HDTGraph;
import static org.rdfhdt.hdt.enums.TripleComponentRole.*;

/** A subject can equal an object only in the shared section of this
 * four-section dictionary. The verified variant changes object-only terms
 * without introducing any alias. Scan the two entire predicate relations
 * independently of the engine's sorted seek or join implementation. */
public final class HdtDisjoint {
    private static BitSet section(HDT view, String uri, boolean subject) {
        var dict = view.getDictionary();
        long p = dict.stringToId(uri, PREDICATE);
        if (p <= 0 || !uri.equals(dict.idToString(p, PREDICATE).toString())) throw new IllegalArgumentException();
        var postings = view.getTriples().search(new TripleID(0, p, 0));
        long rows = 0;
        var common = new BitSet();
        while (postings.hasNext()) {
            var triple = postings.next();
            if (triple.getPredicate() != p) throw new IllegalStateException();
            rows++;
            long id = subject ? triple.getSubject() : triple.getObject();
            if (id <= 0 || id > (subject ? dict.getNsubjects() : dict.getNobjects())) throw new IllegalStateException();
            if (id <= dict.getNshared()) common.set(Math.toIntExact(id));
        }
        System.out.println("role=" + (subject ? "subject" : "object") + " rows=" + rows +
                           " shared_terms=" + common.cardinality());
        return common;
    }

    public static void main(String[] args) throws Exception {
        try (var hdt = HDTManager.mapHDT(Path.of(args[0]))) {
            HdtIndex.load(hdt, Path.of(args[5]));
            if (hdt.getTriples().getNumberOfElements() != 1253567798L) throw new IllegalArgumentException();
            var view = HdtVariant.checkedView(hdt, args);
            var left = section(view, args[1], true);
            var right = section(view, args[2], false);
            left.and(right);
            System.out.println("joint_terms=" + left.cardinality());
            if (!left.isEmpty()) throw new IllegalStateException("a witness exists");
            var graph = ModelFactory.createModelForGraph(new HDTGraph(view, false));
            for (boolean transpose : new boolean[]{true, false}) {
                String a = "?x3 <" + args[1] + "> ?x4 . ";
                String b = "?x6 <" + args[2] + "> ?x3 . ";
                String query = "SELECT * WHERE { " + (transpose ? b+a : a+b) + " } LIMIT 1";
                try (var execution = QueryExecution.model(graph).query(query).timeout(60000, TimeUnit.MILLISECONDS).build()) {
                    if (execution.execSelect().hasNext()) throw new IllegalStateException("ARQ witness");
                    System.out.println("jena reversed=" + transpose + " empty");
                } catch (org.apache.jena.query.QueryCancelledException e) {
                    System.out.println("jena reversed=" + transpose + " timeout");
                }
            }
            graph.close();
        }
    }
}
