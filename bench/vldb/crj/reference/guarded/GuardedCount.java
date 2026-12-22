import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.BitSet;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import org.rdfhdt.hdt.dictionary.Dictionary;
import org.rdfhdt.hdt.hdt.HDT;
import org.rdfhdt.hdt.hdt.HDTManager;
import org.rdfhdt.hdt.triples.TripleID;

import static java.lang.Math.toIntExact;
import static org.rdfhdt.hdt.enums.TripleComponentRole.PREDICATE;
import static org.rdfhdt.hdt.enums.TripleComponentRole.SUBJECT;

/** Seal the fixed subject's object IDs, then intersect that support with a fresh strict SPO scan. */
public final class GuardedCount implements StrictSpo.Fold {
    private record Pattern(int anchor, int member, int other) {
        static Pattern check(String text, Dictionary dict) {
            var shape = SizeShape.parse(text);
            if (!shape.arms().isEmpty() || shape.required().size() != 3)
                throw new IllegalArgumentException("expected three mandatory triples");
            var a = shape.required().get(0);
            var b = shape.required().get(1);
            var c = shape.required().get(2);
            var vars = List.of(a.getSubject(), a.getObject(), b.getSubject(), b.getObject());
            var fixed = List.of(a.getPredicate(), b.getPredicate(), c.getSubject());
            if (vars.stream().anyMatch(v -> !v.isVariable()) || new HashSet<>(vars).size() != 4
                    || fixed.stream().anyMatch(v -> !v.isURI()) || new HashSet<>(fixed).size() != 3
                    || !a.getPredicate().equals(c.getPredicate()) || !a.getObject().equals(c.getObject()))
                throw new IllegalArgumentException("different role or incidence");
            if (dict == null) return null;
            return new Pattern(SubjectSweep.id(dict, c.getSubject(), SUBJECT),
                    SubjectSweep.id(dict, a.getPredicate(), PREDICATE),
                    SubjectSweep.id(dict, b.getPredicate(), PREDICATE));
        }
    }

    private final Pattern pattern;
    private final BitSet sealed;
    private int matchedAnchor;
    private long members, companion, accepted, roots;
    private boolean qualifies;

    private GuardedCount(HDT graph, Pattern pattern, int objects) {
        this.pattern = pattern;
        sealed = new BitSet(objects + 1);
        if (pattern.anchor <= 0 || pattern.member <= 0) return;
        var hits = graph.getTriples().search(new TripleID(pattern.anchor, pattern.member, 0));
        int previous = 0;
        while (hits.hasNext()) {
            var triple = hits.next();
            int term = toIntExact(triple.getObject());
            if (triple.getSubject() != pattern.anchor || triple.getPredicate() != pattern.member
                    || term <= previous || term > objects)
                throw new IllegalStateException("unexpected anchor hit");
            sealed.set(term);
            previous = term;
        }
    }

    @Override public void hit(int s, int p, int o) {
        if (p == pattern.other) companion++;
        if (p != pattern.member) return;
        members++;
        boolean hit = sealed.get(o);
        if (s == pattern.anchor) {
            if (!hit) throw new IllegalStateException("missing anchored object");
            matchedAnchor++;
        }
        if (hit) {
            qualifies = true;
            accepted++;
        }
    }

    @Override public void end(int s) {
        if (qualifies) roots++;
        qualifies = false;
    }

    private static long bytes(int codes) { return (codes / 64L + 1) * 8L; }

    private static void evaluate(HDT graph, String query) {
        var domain = StrictSpo.Domain.of(graph);
        long expected = 2 * bytes(domain.objects()) + bytes(domain.predicates());
        if (expected > (256L << 20)) throw new IllegalArgumentException("array bound");
        var worker = new GuardedCount(graph, Pattern.check(query, graph.getDictionary()), domain.objects());
        var scan = new StrictSpo(graph, domain);
        if (expected != scan.payload() + worker.sealed.size() / 8L)
            throw new IllegalStateException("allocation discrepancy");
        System.out.printf("H %d %d %d %d %d %d%n", domain.triples(), domain.subjects(),
                domain.predicates(), domain.objects(), domain.shared(), expected);
        scan.read(worker);
        if (worker.matchedAnchor != worker.sealed.cardinality())
            throw new IllegalStateException("extra anchored object");
        var rows = BigInteger.valueOf(worker.accepted).multiply(BigInteger.valueOf(worker.companion));
        System.out.printf("A %d %d %d %d %d %s%n", worker.matchedAnchor, worker.members, worker.companion,
                worker.roots, worker.accepted, rows);
        System.out.println("E 1");
    }

    public static void main(String[] args) throws Exception {
        Locale.setDefault(Locale.ROOT);
        String query;
        try (var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8))) {
            query = input.readLine();
            if (query == null || input.readLine() != null)
                throw new IllegalArgumentException("expected one question");
        }
        if (args.length == 0) {
            Pattern.check(query, null);
            System.out.println("E 1");
            return;
        }
        try (var base = HDTManager.mapHDT(Path.of(args[0]))) {
            var n = base.getTriples().getNumberOfElements();
            if (n != Long.parseLong(args[1])) throw new IllegalStateException("wrong graph");
            if (args.length == 3 && args[2].equals("fixture") && n <= 100_000) {
                evaluate(base, query);
                return;
            }
            if (args.length < 11 || !args[2].equals("mapped") || !args[3].equals("-")
                    || base.getDictionary().getNsubjects() != Long.parseLong(args[4]))
                throw new IllegalArgumentException("unrecognized mapping");
            HdtIndex.load(base, Path.of(args[5]));
            evaluate(HdtVariant.checkedView(base, args), query);
        }
    }
}
