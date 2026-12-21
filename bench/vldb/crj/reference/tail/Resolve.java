import java.io.BufferedInputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.Base64;
import java.util.HashMap;
import org.apache.jena.graph.Node;
import org.apache.jena.graph.NodeFactory;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;
import org.rdfhdt.hdtjena.NodeDictionary;
import static org.rdfhdt.hdt.enums.TripleComponentRole.*;

/** Resolve the output vocabulary through the same checked HDT graph view as ARQ. */
public final class Resolve {
    private final int subjects, objects, predicates;
    private final NodeDictionary nodes;
    private final HashMap<Integer,String> outside = new HashMap<>();

    Resolve(HDT view, Path catalog) throws Exception {
        var d = view.getDictionary();
        subjects = Math.toIntExact(d.getNsubjects());
        objects = Math.toIntExact(d.getNobjects());
        predicates = Math.toIntExact(d.getNpredicates());
        nodes = new NodeDictionary(d);
        for (String line : Files.readAllLines(catalog)) {
            if (!line.startsWith("Q")) continue;
            var fields = line.split(" ");
            int id = Integer.parseInt(fields[1]);
            if (id > subjects+objects+predicates) {
                String iri = "http://www.wikidata.org/entity/"+fields[0];
                if (d.stringToId(iri,SUBJECT)>0 || d.stringToId(iri,OBJECT)>0
                        || outside.put(id,iri)!=null) throw new IOException("unexpected absent endpoint");
            }
        }
    }

    private static String code(String s) {
        return Base64.getEncoder().encodeToString(s.getBytes(StandardCharsets.UTF_8));
    }

    private String term(int key) throws IOException {
        Node node;
        if (key <= subjects) node = nodes.getNode(key, SUBJECT);
        else if (key <= subjects+objects) node = nodes.getNode(key-subjects, OBJECT);
        else if (key <= subjects+objects+predicates) node = nodes.getNode(key-subjects-objects, PREDICATE);
        else node = NodeFactory.createURI(outside.get(key));
        if (node.isURI()) return "U\t"+code(node.getURI());
        if (node.isBlank()) return "B\t"+code(node.getBlankNodeLabel());
        if (!node.isLiteral()) throw new IOException("unsupported RDF term");
        String language = node.getLiteralLanguage();
        String type = node.getLiteralDatatypeURI();
        return "L\t"+code(node.getLiteralLexicalForm())+"\t"+code(language)+"\t"+code(type==null?"":type);
    }

    public static void main(String[] args) throws Exception {
        Path input = Path.of(args[2]);
        try (HDT raw = HDTManager.mapHDT(Path.of(args[0]));
             var ids = new DataInputStream(new BufferedInputStream(Files.newInputStream(input.resolve("keys.bin"))));
             var writer = Files.newBufferedWriter(input.resolve("terms.tsv"), StandardOpenOption.CREATE_NEW)) {
            HdtIndex.load(raw, Path.of(args[5]));
            var decode = new Resolve(HdtVariant.checkedView(raw,args), Path.of(args[3]));
            int previous = 0;
            long size = Files.size(input.resolve("keys.bin"));
            if (size%4 != 0) throw new IOException("partial ID");
            for (long i=0; i<size; i+=4) {
                int key = Integer.reverseBytes(ids.readInt());
                if (key<=previous) throw new IOException("unordered ID");
                previous=key;
                writer.write(key+"\t"+decode.term(key)+"\n");
            }
        }
    }
}
