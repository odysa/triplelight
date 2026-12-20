import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.*;
import org.apache.jena.query.QueryFactory;
import org.apache.jena.query.Syntax;
import org.apache.jena.sparql.path.*;
import org.apache.jena.sparql.syntax.*;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;
import org.rdfhdt.hdt.triples.TripleID;

import static org.rdfhdt.hdt.enums.TripleComponentRole.*;

/** Counts every hidden key of an unbound p* / q sequence, retaining
 * complete bags up to the response cap. All numeric IDs are HDT-local.
 */
public final class HdtOpen {
    private record Shape(String source, String target, String step, String suffix) {}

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
        var a = t.getSubject();
        var b = t.getObject();
        if (it.hasNext() || t.isTriple() || !a.isVariable() || !b.isVariable() || a.equals(b)
                || !(t.getPath() instanceof P_Seq seq)
                || !(seq.getLeft() instanceof P_ZeroOrMore1 star)
                || !(star.getSubPath() instanceof P_Link p) || !p.getNode().isURI()
                || !(seq.getRight() instanceof P_Link r) || !r.getNode().isURI())
            throw new IllegalArgumentException("expected unbound p* / q");
        return new Shape(a.getName(), b.getName(), p.getNode().getURI(), r.getNode().getURI());
    }

    // One numeric SPO pass retains only the requested predicates.
    // Chunk growth avoids duplicating an entire relation on expansion.
    private static final class Arcs {
        final ArrayList<long[]> chunks = new ArrayList<>();
        int size;
        void add(int s, int o) {
            if ((size & 16383) == 0) chunks.add(new long[16384]);
            chunks.get(size >> 14)[size & 16383] = ((long)s << 32) | o;
            size = Math.incrementExact(size);
        }
        long pair(int i) { return chunks.get(i >> 14)[i & 16383]; }
        int subject(int i) { return (int)(pair(i) >>> 32); }
        int object(int i) { return (int)pair(i); }
    }

    private static int predicate(HDT graph, String iri) {
        int p = Math.toIntExact(graph.getDictionary().stringToId(iri, PREDICATE));
        if (p <= 0) throw new IllegalArgumentException("missing predicate");
        return p;
    }

    private static Arcs[] read(HDT graph, List<Shape> queries) {
        var kept = new Arcs[1 + Math.toIntExact(graph.getDictionary().getNpredicates())];
        for (var q : queries) {
            kept[predicate(graph, q.step)] = new Arcs();
            kept[predicate(graph, q.suffix)] = new Arcs();
        }
        var hits = graph.getTriples().search(new TripleID(0, 0, 0));
        long n = 0;
        while (hits.hasNext()) {
            var t = hits.next();
            var relation = kept[Math.toIntExact(t.getPredicate())];
            if (relation != null)
                relation.add(Math.toIntExact(t.getSubject()), Math.toIntExact(t.getObject()));
            if (++n % 200000000 == 0) System.err.println("SPO triples read " + n);
        }
        if (n != graph.getTriples().getNumberOfElements())
            throw new IllegalStateException("incomplete HDT scan");
        return kept;
    }

    /** Only a shared-role HDT ID may continue from a subject to an object.
     * Subject-only predecessors still contribute their starting bindings.
     */
    private static final class Reverse {
        final int[] objects, begin, incoming, queue;
        final long[] seen;
        int roots, used;
        long edges;
        int active, largest, loop;
        long postingValues;

        Reverse(HDT graph, Arcs step) {
            int shared = Math.toIntExact(graph.getDictionary().getNshared());
            // A subject-only ID can coincide numerically with an unrelated
            // object-only value. Only the shared interval can continue.
            var domain = new BitSet(shared + 1);
            for (int i = 0; i < step.size; i++) {
                int o = step.object(i);
                if (o <= shared) domain.set(o);
            }
            objects = domain.stream().toArray();
            roots = objects.length;
            begin = new int[roots + 1];
            seen = new long[Math.toIntExact(graph.getDictionary().getNsubjects() / 64) + 1];
            edges = step.size;
            for (int i = 0; i < step.size; i++) {
                int o = step.object(i);
                if (o <= shared) begin[Arrays.binarySearch(objects, o)]++;
            }
            for (int i = 1; i < begin.length; i++)
                begin[i] = Math.addExact(begin[i], begin[i - 1]);
            incoming = new int[begin[roots]];
            queue = new int[Math.addExact(incoming.length, 1)];
            for (int i = 0; i < step.size; i++) {
                int o = step.object(i);
                if (o <= shared) incoming[--begin[Arrays.binarySearch(objects, o)]] = step.subject(i);
            }
        }

        int degree(int key) {
            int i = Arrays.binarySearch(objects, key);
            return i >= 0 ? begin[i + 1] - begin[i] : 0;
        }

        int reach(int key) {
            for (int i = 0; i < used; i++) seen[queue[i] >>> 6] = 0;
            queue[0] = key;
            seen[key >>> 6] = 1L << (key & 63);
            used = 1;
            active = largest = loop = 0;
            postingValues = 0;
            for (int j = 0; j < used; j++) {
                int x = Arrays.binarySearch(objects, queue[j]);
                if (x < 0) continue;
                // Observe the fully decoded BFS. Nothing is skipped by
                // cardinality, the target intersection or a selected pivot.
                active++;
                int size = begin[x + 1] - begin[x];
                largest = Math.max(largest, size);
                postingValues = Math.addExact(postingValues, size);
                for (int i = begin[x]; i < begin[x + 1]; i++) {
                    int s = incoming[i];
                    if (j == 0 && s == key) loop++;
                    long mask = 1L << (s & 63);
                    if ((seen[s >>> 6] & mask) == 0) {
                        seen[s >>> 6] |= mask;
                        queue[used++] = s;
                    }
                }
            }
            return used;
        }
    }

    private static void term(HDT graph, PrintWriter out, boolean source, int id) {
        var role = source ? SUBJECT : OBJECT;
        var dictionary = graph.getDictionary();
        String value = dictionary.idToString(id, role).toString();
        if (value.isBlank() || value.startsWith("\"") || value.chars().anyMatch(Character::isWhitespace)
                || dictionary.stringToId(value, role) != id)
            throw new IllegalArgumentException("unexpected answer term");
        if (source && value.startsWith("_:"))
            throw new IllegalArgumentException("blank source needs general isomorphism");
        out.println("D " + (source ? "S" : "O") + id + " " +
                (value.startsWith("_:") ? "bnode" : "uri " + value));
    }

    private static void verify(HDT graph, Arcs[] arcs, Shape shape, Set<Integer> aliases, int limit, PrintWriter out) {
        System.err.println("Verifying relation with " + arcs[predicate(graph, shape.step)].size + " edges");
        var reverse = new Reverse(graph, arcs[predicate(graph, shape.step)]);
        var suffix = arcs[predicate(graph, shape.suffix)];
        var subjects = new BitSet();
        int[] starts = new int[limit], ends = new int[limit];
        long suffixEdges = 0, links = 0, rows = 0;
        int last = 0, shared = 0, maxVisited = 0, maxActive = 0;
        long visited = 0, active = 0, pivot = 0, residual = 0, loops = 0;
        for (int index = 0; index < suffix.size; index++) {
            int k = suffix.subject(index);
            int y = suffix.object(index);
            suffixEdges++;
            if (!subjects.get(k)) {
                subjects.set(k);
                if (reverse.degree(k) > 0) shared++;
            }
            links += reverse.degree(k);
            if (k < last) throw new IllegalArgumentException("unordered suffix");
            if (last != k) {
                reverse.reach(k);
                if (reverse.active > 0) {
                    visited = Math.addExact(visited, reverse.used);
                    maxVisited = Math.max(maxVisited, reverse.used);
                    active = Math.addExact(active, reverse.active);
                    maxActive = Math.max(maxActive, reverse.active);
                    pivot = Math.addExact(pivot, reverse.largest);
                    residual = Math.addExact(residual, reverse.postingValues - reverse.largest);
                }
            }
            loops = Math.addExact(loops, reverse.loop);
            last = k;
            rows = Math.addExact(rows, reverse.used);
            if (rows <= starts.length) {
                int first = Math.toIntExact(rows) - reverse.used;
                System.arraycopy(reverse.queue, 0, starts, first, reverse.used);
                Arrays.fill(ends, first, Math.toIntExact(rows), y);
            }
        }
        out.printf(Locale.ROOT, "C %s %s %d %d %d %d %d %d %d%n", shape.source, shape.target,
                reverse.edges, reverse.roots, suffixEdges, subjects.cardinality(), shared, links, rows);
        out.printf(Locale.ROOT, "W %d %d %d %d %d %d %d %d%n", visited, maxVisited,
                active, maxActive, pivot, residual, suffixEdges + links - loops,
                visited + subjects.cardinality() - shared);
        if (rows <= starts.length) {
            var sources = new TreeSet<Integer>();
            var targets = new TreeSet<Integer>();
            for (int i = 0; i < rows; i++) {
                sources.add(starts[i]);
                targets.add(ends[i]);
                out.println("R S" + starts[i] + " O" + ends[i]);
            }
            for (int id : sources) term(graph, out, true, id);
            for (int id : targets) {
                if (aliases.contains(id)) throw new IllegalStateException("object lexical form remapped");
                term(graph, out, false, id);
            }
        }
        out.println("E");
        out.flush();
        if (out.checkError()) throw new UncheckedIOException(new IOException("broken output"));
    }

    public static void main(String[] args) throws Exception {
        var in = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        var out = new PrintWriter(new BufferedWriter(new OutputStreamWriter(System.out, StandardCharsets.UTF_8)));
        try (var base = HDTManager.mapHDT(Path.of(args[0]))) {
            if (base.getTriples().getNumberOfElements() != Long.parseLong(args[1])
                    || base.getDictionary().getNsubjects() != Long.parseLong(args[4]))
                throw new IllegalArgumentException("HDT count mismatch");
            if (args[2].equals("mapping")) {
                HdtIndex.load(base, Path.of(args[5]));
                HdtVariant.checkedView(base, args);
                return;
            }
            if (!args[2].equals("numeric")) throw new IllegalArgumentException("unknown stage");
            var queries = new ArrayList<Shape>();
            for (String line; (line = in.readLine()) != null; ) queries.add(parse(line));
            var aliases = new HashSet<Integer>();
            aliases.add(Integer.parseInt(args[6]));
            for (int i = 10; i < args.length; i++) aliases.add(Integer.parseInt(args[i]));
            if (aliases.size() != 55) throw new IllegalArgumentException("unexpected mapping");
            var arcs = read(base, queries);
            int limit = Integer.parseInt(args[3]);
            if (limit != 100000 && limit != 700000) throw new IllegalArgumentException("unknown row budget");
            for (var q : queries) verify(base, arcs, q, aliases, limit, out);
        }
    }
}
