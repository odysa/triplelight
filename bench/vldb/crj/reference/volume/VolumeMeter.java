/** Counters are cumulative within one attempt, including abandoned work. */
final class VolumeMeter {
    static final class Refused extends RuntimeException {
        Refused(String reason) { super(reason); }
    }

    private long deadline;
    private long searches, visits, discoveries, traversals, lookups, hits, writes;
    private int peak;

    void begin(long nanos) {
        deadline = System.nanoTime() + nanos;
        searches = visits = discoveries = traversals = lookups = hits = writes = 0;
        peak = 0;
    }

    void check() {
        if (System.nanoTime() - deadline >= 0) throw new Refused("timeout");
    }

    void search() {
        if (++searches > 20_000_000) throw new Refused("searches");
        if ((searches & 1023) == 0) check();
    }

    void visit() {
        if (++visits > 150_000_000) throw new Refused("visits");
        if ((visits & 4095) == 0) check();
    }

    void discover(int live) {
        if (++discoveries > 150_000_000) throw new Refused("discoveries");
        if ((discoveries & 4095) == 0) check();
        peak = Math.max(peak, live);
    }

    void traverse() { traversals++; }
    void lookup() { if ((++lookups & 4095) == 0) check(); }
    void hit() { hits++; }
    void write() { writes++; }

    String fields() {
        return searches + " " + visits + " " + traversals + " " + discoveries + " "
            + peak + " " + lookups + " " + hits + " " + writes;
    }
}
