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
 * Independent interpretation of connected positive path joins. Parse the
 * original SELECT * and use a fresh one-direction queue per bound endpoint.
 * The input is the mapped HDT. No TripleLight tables, plans or transcripts.
 */
public final class HdtSupport {
    private final HDT graph;
    private final int subjects;
    private final long shared;
    private final PrintWriter wire = new PrintWriter(
        new BufferedWriter(new OutputStreamWriter(System.out, StandardCharsets.UTF_8)));

    HdtSupport(HDT graph) {
        this.graph = graph;
        var dict = graph.getDictionary();
        subjects = Math.toIntExact(dict.getNsubjects());
        shared = dict.getNshared();
        Math.toIntExact(subjects + dict.getNobjects());
    }

    private int code(long number, TripleComponentRole role) {
        if (number < 1) throw new IllegalArgumentException("missing RDF term");
        return Math.toIntExact(role == OBJECT && number > shared ? subjects + number : number);
    }

    private String iri(int code) {
        var role = code > subjects ? OBJECT : SUBJECT;
        int rank = role == OBJECT ? code - subjects : code;
        String s = graph.getDictionary().idToString(rank, role).toString();
        if (s.isBlank() || s.startsWith("\"") || s.startsWith("_:") ||
                s.chars().anyMatch(Character::isWhitespace) ||
                graph.getDictionary().stringToId(s, role) != rank)
            throw new IllegalArgumentException("non-IRI or ambiguous term");
        return s;
    }

    private record Atom(int x, int p, int y, boolean closure, boolean identity) {}

    private final class Query {
        private final Map<String,Integer> names = new TreeMap<>();
        private final List<Atom> atoms = new ArrayList<>();
        private final Set<Integer> dictionary = new TreeSet<>();
        private int[] slots;
        private int width;
        private int count;
        private final Map<Atom,Set<Integer>> filters = new HashMap<>();

        private int term(Node n, TripleComponentRole role) {
            if (n.isVariable()) return names.computeIfAbsent(n.getName(), k -> ~width++);
            if (!n.isURI()) throw new IllegalArgumentException("invalid endpoint");
            return code(graph.getDictionary().stringToId(n.getURI(), role), role);
        }

        private void path(int x, org.apache.jena.sparql.path.Path p, int y) {
            if (p instanceof P_Seq s) {
                int middle = ~width++;
                path(x, s.getLeft(), middle);
                path(middle, s.getRight(), y);
                return;
            }
            boolean star = p instanceof P_ZeroOrMore1;
            boolean closure = star || p instanceof P_OneOrMore1;
            if (closure) p = ((P_Path1)p).getSubPath();
            if (!(p instanceof P_Link edge) || !edge.getNode().isURI())
                throw new IllegalArgumentException("unsupported path");
            long predicate = graph.getDictionary().stringToId(edge.getNode().getURI(), PREDICATE);
            if (predicate < 1) throw new IllegalArgumentException("absent predicate");
            atoms.add(new Atom(x, Math.toIntExact(predicate), y, closure, star));
        }

        private void read(TriplePath t) {
            path(term(t.getSubject(), SUBJECT), t.isTriple() ? new P_Link(t.getPredicate()) : t.getPath(),
                 term(t.getObject(), OBJECT));
        }

        private void visit(Element e) {
            if (e instanceof ElementGroup g) g.getElements().forEach(this::visit);
            else if (e instanceof ElementPathBlock b) b.patternElts().forEachRemaining(this::read);
            else if (e instanceof ElementTriplesBlock b) b.patternElts().forEachRemaining(t -> read(new TriplePath(t)));
            else throw new IllegalArgumentException("unsupported algebra");
        }

        int value(int id) {
            return id < 0 ? slots[~id] : id;
        }

        // Independent complete BFS. Equal endpoints in a plus still need
        // a real return edge. Duplicate paths emit one pair per anchor.
        private Set<Integer> neighbors(Atom atom, int anchor, boolean reverse) {
            Set<Integer> result = new HashSet<>();
            if (atom.identity) result.add(anchor);
            var pending = new ArrayDeque<Integer>();
            pending.add(anchor);
            while (!pending.isEmpty()) {
                int start = pending.remove();
                if (reverse ? start > shared && start <= subjects : start > subjects) continue;
                int local = start > subjects ? start - subjects : start;
                var hits = graph.getTriples().search(new TripleID(reverse ? 0 : local,
                                                                atom.p, reverse ? local : 0));
                while (hits.hasNext()) {
                    var triple = hits.next();
                    int s = code(triple.getSubject(), SUBJECT), t = code(triple.getObject(), OBJECT);
                    if (triple.getPredicate() != atom.p || (reverse ? t : s) != start)
                        throw new IllegalStateException("incorrect HDT selection");
                    int next = reverse ? s : t;
                    if (result.add(next) && atom.closure && next != anchor) pending.add(next);
                    if (result.size() > 2_000_000) throw new IllegalStateException("reference frontier cap");
                }
            }
            return result;
        }

        private void enumerate(int depth) {
            if (depth == atoms.size()) {
                var line = new StringBuilder("R");
                for (int key : names.values()) {
                    int id = value(key);
                    if (id <= 0) throw new IllegalStateException("unbound output");
                    dictionary.add(id);
                    line.append(' ').append(id);
                }
                if (++count > 1_000_000) throw new IllegalStateException("reference answer cap");
                wire.println(line);
                return;
            }
            int position = -1, best = Integer.MAX_VALUE;
            for (int i = depth; i < atoms.size(); i++) {
                Atom atom = atoms.get(i);
                int x = value(atom.x), y = value(atom.y);
                if (x == 0 && y == 0) continue;
                // Follow a connected component before starting another anchor.
                // Otherwise two unrelated initial BFS sets form a cross product.
                int rank = x != 0 && y != 0 ? 0 : atom.x < 0 && atom.y < 0 ? 1 : 2;
                if (rank < best) {
                    best = rank;
                    position = i;
                }
            }
            // A disconnected remainder is vacuous only after an earlier
            // atom produced no solutions. Never assume an open atom empty.
            if (position < 0) throw new IllegalArgumentException("fully open remainder");
            Collections.swap(atoms, position, depth);
            Atom atom = atoms.get(depth);
            int x = value(atom.x), y = value(atom.y);
            if (x != 0 && y != 0) {
                boolean hit = atom.y > 0
                    ? filters.computeIfAbsent(atom, a -> neighbors(a, y, true)).contains(x)
                    : neighbors(atom, x, false).contains(y);
                if (hit) enumerate(depth+1);
            } else {
                int slot = ~(x == 0 ? atom.x : atom.y);
                for (int id : neighbors(atom, x == 0 ? y : x, x == 0)) {
                    slots[slot] = id;
                    enumerate(depth+1);
                }
                slots[slot] = 0;
            }
            Collections.swap(atoms, position, depth);
        }

        void evaluate(String text) {
            var q = QueryFactory.create(text, Syntax.syntaxSPARQL_11);
            if (!q.isSelectType() || !q.isQueryResultStar() || q.isDistinct() || q.isReduced()
                || q.hasLimit() || q.hasOffset() || q.hasOrderBy() || q.hasDatasetDescription()
                || q.hasGroupBy() || q.hasHaving() || q.hasAggregators() || q.hasValues())
                throw new IllegalArgumentException("expected SELECT *");
            visit(q.getQueryPattern());
            slots = new int[width];
            wire.println("H " + String.join(" ", names.keySet()));
            enumerate(0);
            for (int id : dictionary) wire.println("D " + id + " " + iri(id));
            wire.println("E " + count);
            wire.flush();
            if (wire.checkError()) throw new IllegalStateException("reference output failed");
        }
    }
    public static void main(String[] args) throws Exception {
        try (var base = HDTManager.mapHDT(Path.of(args[0]))) {
            if (base.getTriples().getNumberOfElements() != Long.parseLong(args[1])
                    || base.getDictionary().getNsubjects() != Long.parseLong(args[4]))
                throw new IllegalArgumentException("HDT counts disagree");
            HdtIndex.load(base, Path.of(args[5]));
            var interpreter = new HdtSupport(HdtVariant.checkedView(base, args));
            var reader = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
            for (String text; (text = reader.readLine()) != null;) interpreter.new Query().evaluate(text);
        }
    }
}
