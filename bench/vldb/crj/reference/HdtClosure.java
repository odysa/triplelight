import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.*;
import org.apache.jena.graph.Node;
import org.apache.jena.query.QueryFactory;
import org.apache.jena.query.Syntax;
import org.apache.jena.sparql.core.TriplePath;
import org.apache.jena.sparql.path.*;
import org.apache.jena.sparql.syntax.*;
import org.rdfhdt.hdt.enums.TripleComponentRole;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;
import org.rdfhdt.hdt.triples.TripleID;

import static org.rdfhdt.hdt.enums.TripleComponentRole.*;

/**
 * Independent bag checker for positive conjunctive paths on a numeric HDT view.
 * Expand sequences into fresh slots, join the links, then test reachability by
 * complete one-direction BFS. No TripleLight term order, scheduling or traces.
 * The narrow protocol rejects unsupported shapes and non-IRI answers.
 */
public final class HdtClosure {
    private final HDT graph;
    private final int subjects;
    private final long shared;
    private final Map<Relation, Edges> tables = new HashMap<>();
    private final Map<Integer, String> labels = new HashMap<>();
    private final PrintWriter wire = new PrintWriter(
        new BufferedWriter(new OutputStreamWriter(System.out, StandardCharsets.UTF_8)));

    private HdtClosure(HDT hdt) {
        graph = hdt;
        subjects = Math.toIntExact(graph.getDictionary().getNsubjects());
        shared = graph.getDictionary().getNshared();
        Math.toIntExact(subjects + graph.getDictionary().getNobjects());
    }

    // Positive identifiers for RDF nodes, negative codes for slots.
    // Subject-only and object-only HDT positions are distinct namespaces.
    private int node(long id, TripleComponentRole role) {
        if (id <= 0) throw new IllegalArgumentException("expected a stored endpoint");
        return Math.toIntExact(role == OBJECT && id > shared ? subjects + id : id);
    }

    private String iri(int number) {
        return labels.computeIfAbsent(number, id -> {
            var role = id > subjects ? OBJECT : SUBJECT;
            int rank = role == OBJECT ? id - subjects : id;
            String value = graph.getDictionary().idToString(rank, role).toString();
            if (value.startsWith("\"") || value.startsWith("_:") || value.isBlank()
                    || value.chars().anyMatch(Character::isWhitespace)
                    || graph.getDictionary().stringToId(value, role) != rank) {
                throw new IllegalArgumentException("non-IRI or ambiguous answer");
            }
            return value;
        });
    }

    private static long edge(int first, int second) {
        return ((long) first << 32) | Integer.toUnsignedLong(second);
    }

    private record Relation(int predicate, int subject, int object) {}

    private static final class Edges {
        long[] data = new long[1024];
        int size;
        Edges reverse;
        Edges backwards() {
            if (reverse == null) {
                reverse = new Edges();
                for (int i = 0; i < size; i++) reverse.add(last(i),first(i));
                reverse.seal();
                reverse.reverse = this;
            }
            return reverse;
        }

        void add(int x, int y) {
            if (size == data.length) data = Arrays.copyOf(data, Math.multiplyExact(2, size));
            data[size++] = edge(x,y);
        }
        void seal() {
            data = Arrays.copyOf(data, size);
            Arrays.sort(data);
            for (int i = 1; i < size; i++) {
                if (data[i-1] == data[i]) throw new IllegalArgumentException("duplicate physical triple");
            }
        }
        int seek(int x) {
            int at = Arrays.binarySearch(data, edge(x, 0));
            return ~at;
        }
        int first(int i) { return (int)(data[i] >>> 32); }
        int last(int i) { return (int)data[i]; }

        // A seed counts as a positive arrival only on a nonempty return.
        Set<Integer> reach(int x) {
            var reached = new HashSet<Integer>();
            var queue = new ArrayDeque<Integer>();
            queue.add(x);
            while (!queue.isEmpty()) {
                int v = queue.removeFirst();
                for (int i = seek(v); i < size && first(i) == v; i++) {
                    int w = last(i);
                    if (reached.add(w) && w != x) queue.addLast(w);
                }
            }
            return reached;
        }
    }

    private Edges read(Relation request) {
        int s = request.subject, o = request.object;
        if (s > subjects || (o > shared && o <= subjects)) return new Edges();
        var match = new TripleID(s, request.predicate, o > subjects ? o - subjects : o);
        var hits = graph.getTriples().search(match);
        var edges = new Edges();
        while (hits.hasNext()) {
            var triple = hits.next();
            int x = node(triple.getSubject(), SUBJECT), y = node(triple.getObject(), OBJECT);
            if ((s != 0 && x != s) || (o != 0 && y != o) || triple.getPredicate() != request.predicate)
                throw new IllegalArgumentException("HDT mismatch");
            edges.add(x, y);
        }
        edges.seal();
        return edges;
    }

    private record Link(int x, int y, Edges edges) {}
    private record Test(int x, int y, Edges edges, boolean zero, Map<Integer,Set<Integer>> cache) {
        boolean accepts(int[] slots) {
            int s = value(x, slots), t = value(y, slots);
            if (s == 0 || t == 0) throw new IllegalArgumentException("free closure variable");
            if (zero && s == t) return true;
            if (y > 0) return cache.computeIfAbsent(t, k -> edges.backwards().reach(k)).contains(s);
            return cache.computeIfAbsent(s, edges::reach).contains(t);
        }
    }
    private static int value(int code, int[] slots) {
        return code < 0 ? slots[~code] : code;
    }

    private final class Query {
        final Map<String,Integer> visible = new TreeMap<>();
        final List<Link> links = new ArrayList<>();
        final List<Test> tests = new ArrayList<>();
        int width;
        int[] slots;
        int[] projected;
        long answers;
        final Set<Integer> terms = new TreeSet<>();

        int endpoint(Node n, TripleComponentRole role) {
            if (n.isVariable()) return visible.computeIfAbsent(n.getName(), k -> ~width++);
            if (!n.isURI()) throw new IllegalArgumentException("unsupported constant");
            return node(graph.getDictionary().stringToId(n.getURI(), role), role);
        }
        int predicate(Node n) {
            if (!n.isURI()) throw new IllegalArgumentException("variable predicate");
            int p = Math.toIntExact(graph.getDictionary().stringToId(n.getURI(), PREDICATE));
            if (p < 1) throw new IllegalArgumentException("absent predicate");
            return p;
        }

        void step(int x, org.apache.jena.sparql.path.Path path, int y) {
            if (path instanceof P_Seq seq) {
                int hidden = ~width++;
                step(x, seq.getLeft(), hidden);
                step(hidden, seq.getRight(), y);
            } else if (path instanceof P_Link link) {
                var key = new Relation(predicate(link.getNode()), Math.max(0,x), Math.max(0,y));
                links.add(new Link(x, y, tables.computeIfAbsent(key, HdtClosure.this::read)));
            } else if ((path instanceof P_OneOrMore1 || path instanceof P_ZeroOrMore1)
                    && ((P_Path1)path).getSubPath() instanceof P_Link link) {
                var key = new Relation(predicate(link.getNode()), 0, 0);
                tests.add(new Test(x, y, tables.computeIfAbsent(key, HdtClosure.this::read),
                        path instanceof P_ZeroOrMore1, new HashMap<>()));
            } else throw new IllegalArgumentException("unsupported path");
        }

        void triple(TriplePath path) {
            step(endpoint(path.getSubject(), SUBJECT),
                    path.isTriple() ? new P_Link(path.getPredicate()) : path.getPath(),
                    endpoint(path.getObject(), OBJECT));
        }

        void parse(Element element) {
            if (element instanceof ElementGroup group) {
                for (var child : group.getElements()) parse(child);
            } else if (element instanceof ElementPathBlock paths) {
                paths.patternElts().forEachRemaining(this::triple);
            } else if (element instanceof ElementTriplesBlock triples) {
                triples.patternElts().forEachRemaining(t -> triple(new TriplePath(t)));
            } else throw new IllegalArgumentException("unsupported element");
        }

        void enumerate(int at) {
            if (at == links.size()) {
                for (var test : tests) if (!test.accepts(slots)) return;
                StringBuilder ids = new StringBuilder("R");
                for (int index : projected) {
                    int id = slots[index];
                    if (id == 0) throw new IllegalArgumentException("unbound projection");
                    terms.add(id);
                    ids.append(' ').append(id);
                }
                wire.println(ids);
                answers++;
                return;
            }
            var link = links.get(at);
            var edges = link.edges;
            int x = value(link.x, slots), y = value(link.y, slots);
            if (x != 0 && y != 0) {
                if (Arrays.binarySearch(edges.data, edge(x,y)) >= 0) enumerate(at+1);
                return;
            }
            if (x == 0 && y != 0) {
                var reversed = edges.backwards();
                for (int i = reversed.seek(y); i < reversed.size && reversed.first(i) == y; i++) {
                    slots[~link.x] = reversed.last(i);
                    enumerate(at+1);
                }
                slots[~link.x] = 0;
                return;
            }
            for (int i = x == 0 ? 0 : edges.seek(x); i < edges.size; i++) {
                int s = edges.first(i), o = edges.last(i);
                if (x != 0 && x != s) break;
                if ((y != 0 && y != o) || (link.x == link.y && s != o)) continue;
                if (x == 0) slots[~link.x] = s;
                if (y == 0) slots[~link.y] = o;
                enumerate(at+1);
                if (x == 0) slots[~link.x] = 0;
                if (y == 0) slots[~link.y] = 0;
            }
        }

        void evaluate(String text) {
            var q = QueryFactory.create(text, Syntax.syntaxSPARQL_11);
            if (!q.isSelectType() || !q.isQueryResultStar() || q.isDistinct() || q.isReduced()
                || q.hasLimit() || q.hasOffset() || q.hasOrderBy() || q.hasDatasetDescription()
                || q.hasGroupBy() || q.hasHaving() || q.hasAggregators() || q.hasValues())
                throw new IllegalArgumentException("expected SELECT *");
            parse(q.getQueryPattern());
            slots = new int[width];
            projected = visible.values().stream().mapToInt(v -> ~v).toArray();
            // Start at the shortest filtered relation. Prefer fully
            // bound membership and then single-key probes.
            Set<Integer> known = new HashSet<>();
            for (int i = 0; i < links.size(); i++) {
                var rest = links.subList(i,links.size());
                int best = -1;
                long score = Long.MAX_VALUE;
                for (int j = 0; j < rest.size(); j++) {
                    var link = rest.get(j);
                    boolean probe = link.x > 0 || known.contains(link.x);
                    boolean hit = link.y > 0 || known.contains(link.y);
                    // Equal constants do not connect two unbound slots.
                    boolean connected = (link.x < 0 && probe) || (link.y < 0 && hit);
                    long cost = probe && hit ? 0 : connected ? 1 : 2L + link.edges.size;
                    if (cost < score) { best = j; score = cost; }
                }
                Collections.swap(rest, 0, best);
                known.add(rest.get(0).x);
                known.add(rest.get(0).y);
            }
            for (var test : tests) {
                if ((test.x < 0 && !known.contains(test.x)) || (test.y < 0 && !known.contains(test.y)))
                    throw new IllegalArgumentException("closure variable has no link");
            }
            wire.println("H " + String.join(" ", visible.keySet()));
            enumerate(0);
            for (int term : terms) wire.println("D " + term + " " + iri(term));
            wire.println("E " + answers);
            wire.flush();
            if (wire.checkError()) throw new UncheckedIOException(new IOException("broken output"));
        }
    }

    public static void main(String[] args) throws Exception {
        try (var base = HDTManager.mapHDT(Path.of(args[0]))) {
            if (base.getTriples().getNumberOfElements() != Long.parseLong(args[1])
                    || base.getDictionary().getNsubjects() != Long.parseLong(args[4]))
                throw new IllegalArgumentException("HDT counts disagree");
            HdtIndex.load(base, Path.of(args[5]));
            var interpreter = new HdtClosure(HdtVariant.checkedView(base, args));
            var reader = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
            for (String text; (text = reader.readLine()) != null;) interpreter.new Query().evaluate(text);
        }
    }
}
