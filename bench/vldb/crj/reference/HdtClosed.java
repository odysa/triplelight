import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.*;
import org.apache.jena.graph.Node;
import org.apache.jena.query.QueryFactory;
import org.apache.jena.query.Syntax;
import org.apache.jena.sparql.path.*;
import org.apache.jena.sparql.syntax.*;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;
import org.rdfhdt.hdt.triples.TripleID;

import static org.rdfhdt.hdt.enums.TripleComponentRole.*;

/** Independent SELECT * checker for a variable closed by two links and a
 * positive suffix. Count every pair of prefix witnesses, once per return.
 * The HDT walk uses neither component labels nor the engine's dictionary.
 */
public final class HdtClosed {
    private record Shape(String variable, String iri) {}

    private static void flatten(org.apache.jena.sparql.path.Path p, List<org.apache.jena.sparql.path.Path> out) {
        if (p instanceof P_Seq seq) {
            flatten(seq.getLeft(), out);
            flatten(seq.getRight(), out);
        } else out.add(p);
    }

    private static Shape parse(String query) {
        var q = QueryFactory.create(query, Syntax.syntaxSPARQL_11);
        if (!q.isSelectType() || !q.isQueryResultStar() || q.isDistinct() || q.isReduced()
                || q.hasLimit() || q.hasOffset() || q.hasOrderBy() || q.hasDatasetDescription()
                || q.hasGroupBy() || q.hasHaving() || q.hasAggregators() || q.hasValues()
                || !(q.getQueryPattern() instanceof ElementGroup g) || g.getElements().size() != 1
                || !(g.getElements().get(0) instanceof ElementPathBlock paths))
            throw new IllegalArgumentException("expected SELECT * and a single path");
        var it = paths.patternElts();
        var t = it.next();
        Node x = t.getSubject();
        if (it.hasNext() || t.isTriple() || !x.isVariable() || !x.equals(t.getObject()))
            throw new IllegalArgumentException("expected one repeated variable");
        var parts = new ArrayList<org.apache.jena.sparql.path.Path>();
        flatten(t.getPath(), parts);
        if (parts.size() != 3 || !(parts.get(0) instanceof P_Link a)
                || !(parts.get(1) instanceof P_Link b) || !(parts.get(2) instanceof P_OneOrMore1 plus)
                || !(plus.getSubPath() instanceof P_Link c) || !a.getNode().isURI()
                || !a.getNode().equals(b.getNode()) || !a.getNode().equals(c.getNode()))
            throw new IllegalArgumentException("expected three links of the same predicate");
        return new Shape(x.getName(), a.getNode().getURI());
    }

    private static final class Relation {
        final Map<Integer, List<Integer>> out = new HashMap<>(), in = new HashMap<>();

        // On a returning walk all nodes occur as both subjects and objects.
        // A subject-only ID and an object-only ID may be numerically equal.
        // They never enter the shared HDT dictionary interval.
        Relation(HDT graph, String iri) {
            long shared = graph.getDictionary().getNshared();
            long pred = graph.getDictionary().stringToId(iri, PREDICATE);
            if (pred <= 0) throw new IllegalArgumentException("missing predicate");
            var match = new TripleID(0, pred, 0);
            var domain = new BitSet();
            var incoming = new BitSet();
            var hits = graph.getTriples().search(match);
            while (hits.hasNext()) {
                var t = hits.next();
                if (t.getPredicate() != pred) throw new IllegalArgumentException("predicate mismatch");
                if (t.getSubject() <= shared) domain.set(Math.toIntExact(t.getSubject()));
                if (t.getObject() <= shared) incoming.set(Math.toIntExact(t.getObject()));
            }
            domain.and(incoming);
            var edges = graph.getTriples().search(match);
            while (edges.hasNext()) {
                var t = edges.next();
                if (t.getPredicate() != pred) throw new IllegalArgumentException("predicate mismatch");
                int s = Math.toIntExact(t.getSubject()), o = Math.toIntExact(t.getObject());
                if (domain.get(s) && domain.get(o)) {
                    out.computeIfAbsent(s, k -> new ArrayList<>()).add(o);
                    in.computeIfAbsent(o, k -> new ArrayList<>()).add(s);
                }
            }
        }

        // Start with the root's incoming links. A root only enters the
        // answer set after a nonempty return, even for a repeated prefix.
        Set<Integer> reverseReach(int root) {
            var seen = new HashSet<Integer>();
            var queue = new ArrayDeque<Integer>();
            queue.add(root);
            while (!queue.isEmpty()) {
                int t = queue.removeFirst();
                for (int s : in.getOrDefault(t, List.of()))
                    if (seen.add(s) && s != root) queue.addLast(s);
            }
            return seen;
        }

        long occurrences(int x) {
            Set<Integer> returning = reverseReach(x);
            long n = 0;
            for (int m : out.get(x))
                for (int t : out.getOrDefault(m, List.of()))
                    if (returning.contains(t)) n = Math.addExact(n, 1);
            return n;
        }
    }

    private static void verify(HDT graph, Shape shape) {
        var relation = new Relation(graph, shape.iri);
        var dict = graph.getDictionary();
        var wire = new PrintWriter(new BufferedWriter(new OutputStreamWriter(System.out, StandardCharsets.UTF_8)));
        wire.println("H " + shape.variable);
        var terms = new TreeSet<Integer>();
        long total = 0;
        for (int x : relation.out.keySet()) {
            long n = relation.occurrences(x);
            if (n == 0) continue;
            terms.add(x);
            total = Math.addExact(total, n);
            for (long i = 0; i < n; i++) wire.println("R " + x);
        }
        for (int x : terms) {
            String iri = dict.idToString(x, SUBJECT).toString();
            if (iri.isBlank() || iri.startsWith("_:") || iri.startsWith("\"")
                    || iri.chars().anyMatch(Character::isWhitespace)
                    || dict.stringToId(iri, SUBJECT) != x || dict.stringToId(iri, OBJECT) != x)
                throw new IllegalArgumentException("ambiguous or non-IRI answer");
            wire.println("D " + x + " " + iri);
        }
        wire.println("E " + total);
        wire.flush();
        if (wire.checkError()) throw new UncheckedIOException(new IOException("broken output"));
    }

    public static void main(String[] args) throws Exception {
        var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        Shape shape = parse(input.readLine());
        if (input.readLine() != null) throw new IllegalArgumentException("expected one query");
        try (var base = HDTManager.mapHDT(Path.of(args[0]))) {
            if (base.getTriples().getNumberOfElements() != Long.parseLong(args[1])
                    || base.getDictionary().getNsubjects() != Long.parseLong(args[4]))
                throw new IllegalArgumentException("HDT count mismatch");
            HdtIndex.load(base, Path.of(args[5]));
            verify(HdtVariant.checkedView(base, args), shape);
        }
    }
}
