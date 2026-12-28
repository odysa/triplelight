// Shared positive-length reachability on one immutable, ordered predicate.
//
// Work counts successful adjacency replies and one END per finished row.
// A root's own zero-length prefix never proves a positive self-pair.
// See the accompanying ledger for memory, metadata and checker exclusions.

use std::mem::{self, size_of};

/// Each callback receives one unique raw ID, in strictly increasing order.
/// Start at the inclusive lower bound. Stop immediately on false. The two
/// directions must describe the same edge set. No iterator survives a call.
pub trait Graph {
    fn visit(&self, rev: bool, x: u64, lo: u64, f: impl FnMut(u64) -> bool);
    fn degree(&self, rev: bool, x: u64) -> u32;
}

#[derive(Debug)]
pub struct Outcome {
    pub answers: Vec<bool>,
    pub work: u64,
    /// All Graph::visit calls, including the offline checker in mode 5.
    pub visits: u64,
    /// Schedule vector payload high-water bound, excluding the offline checker.
    pub peak_bytes: u64,
    /// Exact minimum unit-prefix cost, requested only in mode 5.
    pub opt: Option<u64>,
}

#[derive(Default)]
struct Ledger {
    work: u64,
    visits: u64,
    live: u64,
    peak: u64,
}

fn payload<T>(v: &Vec<T>) -> u64 {
    (v.capacity() * size_of::<T>()) as u64
}

impl Ledger {
    fn hold(&mut self, bytes: u64) {
        self.live += bytes;
        self.peak = self.peak.max(self.live);
    }

    fn vector<T>(&mut self, capacity: usize) -> Vec<T> {
        let v = Vec::with_capacity(capacity);
        self.hold(payload(&v));
        v
    }

    fn push<T>(&mut self, v: &mut Vec<T>, value: T) {
        if v.len() == v.capacity() {
            let old = payload(v);
            v.reserve_exact(v.capacity().max(4));
            // Account conservatively for both buffers during relocation.
            self.hold(payload(v));
            self.live -= old;
        }
        v.push(value);
    }

    fn release<T>(&mut self, v: Vec<T>) {
        self.live -= payload(&v);
        drop(v);
    }
}

// Slots hold one-based discovery ordinals. Zero and MAX are both legal IDs.
// No deletion, and the discovery vector doubles as the FIFO queue.
fn home(id: u64, mask: usize) -> usize {
    let a = (id ^ (id >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
    let b = (a ^ (a >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
    (b ^ (b >> 31)) as usize & mask
}

fn insert_slot(slots: &mut [usize], id: u64, ordinal: usize) {
    let mask = slots.len() - 1;
    let mut i = home(id, mask);
    while slots[i] != 0 {
        i = (i + 1) & mask;
    }
    slots[i] = ordinal;
}

struct Tape {
    start: u64,
    order: Vec<u64>,
    slots: Vec<usize>,
    head: usize,
    // None means that MAX was returned. The next logical reply must be END.
    lower: Option<u64>,
    cycle: bool,
}

impl Tape {
    fn new(start: u64) -> Self {
        Self {
            start,
            order: Vec::new(),
            slots: Vec::new(),
            head: 0,
            lower: Some(0),
            cycle: false,
        }
    }

    fn release(&mut self, ledger: &mut Ledger) {
        ledger.release(mem::take(&mut self.order));
        ledger.release(mem::take(&mut self.slots));
    }

    fn contains(&self, x: u64) -> bool {
        if x == self.start {
            return true;
        }
        if self.slots.is_empty() {
            return self.order.contains(&x);
        }
        let mask = self.slots.len() - 1;
        let mut i = home(x, mask);
        loop {
            let j = self.slots[i];
            if j == 0 {
                return false;
            }
            if self.order[j - 1] == x {
                return true;
            }
            i = (i + 1) & mask;
        }
    }

    fn positive(&self, x: u64) -> bool {
        if x == self.start {
            self.cycle
        } else {
            self.contains(x)
        }
    }

    fn done(&self) -> bool {
        self.head != 0 && self.head == self.order.len()
    }

    fn current(&mut self, ledger: &mut Ledger) -> u64 {
        if self.order.is_empty() {
            ledger.push(&mut self.order, self.start);
        }
        self.order[self.head]
    }

    // Return true exactly on first discovery by a nonempty path.
    fn observe(&mut self, x: u64, ledger: &mut Ledger) -> bool {
        if x == self.start {
            return !mem::replace(&mut self.cycle, true);
        }
        if self.contains(x) {
            return false;
        }
        let n = self.order.len();
        if n >= 8 && n >= (self.slots.len() / 4) * 3 {
            let cap = (self.slots.len() * 2).max(16);
            let mut rebuilt = ledger.vector(cap);
            rebuilt.resize(cap, 0);
            for (i, &id) in self.order.iter().enumerate() {
                insert_slot(&mut rebuilt, id, i + 1);
            }
            ledger.release(mem::replace(&mut self.slots, rebuilt));
        }
        ledger.push(&mut self.order, x);
        if !self.slots.is_empty() {
            insert_slot(&mut self.slots, x, n + 1);
        }
        true
    }

    // Exactly one logical event. No next-row prefetch or borrowed cursor.
    fn tick(&mut self, g: &impl Graph, rev: bool, ledger: &mut Ledger) -> Option<u64> {
        let row = self.current(ledger);
        let mut reply = None;
        if let Some(lo) = self.lower {
            ledger.visits += 1;
            g.visit(rev, row, lo, |v| {
                debug_assert!(reply.is_none() && v >= lo);
                reply = Some(v);
                false
            });
        }
        ledger.work += 1;
        if let Some(v) = reply {
            self.observe(v, ledger);
            self.lower = v.checked_add(1);
        } else {
            self.head += 1;
            self.lower = Some(0);
        }
        reply
    }
}

#[derive(Eq, Ord, PartialEq, PartialOrd)]
struct Job {
    reverse: bool,
    root: u64,
    target: u64,
    output: usize,
}

// Modes 0-2 can stream a complete row in one visit, stopping on the last
// unresolved target. They pay the same logical units as a suspended tape.
fn one_way(
    g: &impl Graph,
    pairs: &[(u64, u64)],
    mode: u8,
    answers: &mut [bool],
    ledger: &mut Ledger,
) {
    let mut jobs = ledger.vector(pairs.len());
    for (output, &(s, t)) in pairs.iter().enumerate() {
        let reverse = mode == 1 || (mode == 2 && g.degree(true, t) < g.degree(false, s));
        let (root, target) = if reverse { (t, s) } else { (s, t) };
        jobs.push(Job {
            reverse,
            root,
            target,
            output,
        });
    }
    jobs.sort_unstable();
    for group in jobs.chunk_by(|a, b| a.reverse == b.reverse && a.root == b.root) {
        let mut tape = Tape::new(group[0].root);
        let mut remaining = group.chunk_by(|a, b| a.target == b.target).count();
        while remaining > 0 && !tape.done() {
            let x = tape.current(ledger);
            ledger.visits += 1;
            g.visit(group[0].reverse, x, 0, |v| {
                ledger.work += 1;
                if tape.observe(v, ledger)
                    && group.binary_search_by_key(&v, |job| job.target).is_ok()
                {
                    remaining -= 1;
                }
                remaining != 0
            });
            if remaining > 0 {
                ledger.work += 1;
                tape.head += 1;
            }
        }
        for job in group {
            answers[job.output] = tape.positive(job.target);
        }
        tape.release(ledger);
    }
    ledger.release(jobs);
}

fn paired(g: &impl Graph, f: &mut Tape, r: &mut Tape, ledger: &mut Ledger) -> bool {
    // The pair can inherit two prefixes advanced for other demands.
    if f.positive(r.start) || r.positive(f.start) {
        return true;
    }
    if f.done() || r.done() {
        return false;
    }
    let (small, large) = if f.order.len() < r.order.len() {
        (&*f, &*r)
    } else {
        (&*r, &*f)
    };
    if small
        .order
        .iter()
        .any(|&v| v != small.start && large.contains(v))
    {
        return true;
    }

    loop {
        // Both events are committed before reconsidering this pair. Every
        // feasible offline prefix plan must include at least one of them.
        let a = f.tick(g, false, ledger);
        let b = r.tick(g, true, ledger);
        if a.is_some_and(|x| r.contains(x)) || b.is_some_and(|x| f.contains(x)) {
            return true;
        }
        if f.done() || r.done() {
            return false;
        }
    }
}

struct Clock {
    tape: Tape,
    remaining: usize,
}

impl Clock {
    fn used(&mut self, ledger: &mut Ledger) {
        self.remaining -= 1;
        if self.remaining == 0 {
            self.tape.release(ledger);
        }
    }
}

fn clocks(pairs: &[(u64, u64)], rev: bool, ledger: &mut Ledger) -> Vec<Clock> {
    let mut ids = ledger.vector(pairs.len());
    ids.extend(pairs.iter().map(|&(s, t)| if rev { t } else { s }));
    ids.sort_unstable();
    let mut roots = ledger.vector(ids.chunk_by(|a, b| a == b).count());
    for group in ids.chunk_by(|a, b| a == b) {
        roots.push(Clock {
            tape: Tape::new(group[0]),
            remaining: group.len(),
        });
    }
    ledger.release(ids);
    roots
}

fn shared(g: &impl Graph, pairs: &[(u64, u64)], answers: &mut [bool], ledger: &mut Ledger) {
    let mut forward = clocks(pairs, false, ledger);
    let mut reverse = clocks(pairs, true, ledger);
    for (i, &(s, t)) in pairs.iter().enumerate() {
        let a = forward.binary_search_by_key(&s, |c| c.tape.start).unwrap();
        let b = reverse.binary_search_by_key(&t, |c| c.tape.start).unwrap();
        let f = &mut forward[a];
        let r = &mut reverse[b];
        answers[i] = paired(g, &mut f.tape, &mut r.tape, ledger);
        f.used(ledger);
        r.used(ledger);
    }
    ledger.release(forward);
    ledger.release(reverse);
}

/// Modes 0-2 share forward, reverse, or degree-chosen one-way scans.
/// Mode 3 uses two fresh clocks per pair. Modes 4-5 share the clocks.
/// Mode 5 also runs an offline exact checker, intended for small panels.
/// Mode 6 defers prepaid replies, preferring the smaller start degree.
/// Mode 7 adds the unchanged mode 5 checker to mode 6.
pub fn solve(g: &impl Graph, pairs: &[(u64, u64)], mode: u8) -> Outcome {
    if matches!(mode, 6 | 7) {
        return deferred::solve(g, pairs, mode == 7);
    }
    let mut ledger = Ledger::default();
    let mut answers = ledger.vector(pairs.len());
    answers.resize(pairs.len(), false);
    match mode {
        0..=2 => one_way(g, pairs, mode, &mut answers, &mut ledger),
        3 => {
            for (i, &(s, t)) in pairs.iter().enumerate() {
                let mut f = Tape::new(s);
                let mut r = Tape::new(t);
                answers[i] = paired(g, &mut f, &mut r, &mut ledger);
                f.release(&mut ledger);
                r.release(&mut ledger);
            }
        }
        4 | 5 => shared(g, pairs, &mut answers, &mut ledger),
        _ => panic!("unknown reachability mode {mode}"),
    }
    debug_assert_eq!(ledger.live, payload(&answers));
    let opt = if mode == 5 {
        let value = exact::optimum(g, pairs, &answers, &mut ledger.visits);
        assert!(value <= ledger.work, "schedule below independent optimum");
        assert!(
            ledger.work / 2 <= value && ledger.work % 2 == 0,
            "factor-two bound"
        );
        Some(value)
    } else {
        None
    };
    Outcome {
        answers,
        work: ledger.work,
        visits: ledger.visits,
        peak_bytes: ledger.peak,
        opt,
    }
}

// A credit reserves the next event without reading it. It never certifies
// an answer. Modes 0-5 allocate none of this state.
mod deferred {
    use super::{Clock, Graph, Ledger, Outcome, Tape, clocks, exact, payload};

    #[derive(Clone, Copy, Default)]
    struct Ticket {
        degree: u32,
        known: bool,
        pending: bool,
    }

    struct Arm<'a> {
        clock: &'a mut Clock,
        ticket: &'a mut Ticket,
        reverse: bool,
    }

    impl<'a> Arm<'a> {
        fn at(roots: &'a mut [Clock], tickets: &'a mut [Ticket], id: u64, reverse: bool) -> Self {
            let i = roots.binary_search_by_key(&id, |c| c.tape.start).unwrap();
            Self {
                clock: &mut roots[i],
                ticket: &mut tickets[i],
                reverse,
            }
        }

        fn degree(&mut self, g: &impl Graph) -> u32 {
            if !self.ticket.known {
                self.ticket.degree = g.degree(self.reverse, self.clock.tape.start);
                self.ticket.known = true;
            }
            self.ticket.degree
        }

        fn spend(&mut self, g: &impl Graph, other: &Tape, ledger: &mut Ledger) -> Option<bool> {
            debug_assert!(self.ticket.pending && !self.clock.tape.done());
            self.ticket.pending = false;
            match self.clock.tape.tick(g, self.reverse, ledger) {
                Some(v) => other.contains(v).then_some(true),
                None => self.clock.tape.done().then_some(false),
            }
        }

        fn finish(self, ledger: &mut Ledger) -> u64 {
            self.clock.used(ledger);
            if self.clock.remaining == 0 && self.ticket.pending {
                self.ticket.pending = false;
                return 1;
            }
            0
        }
    }

    fn inherited(f: &Tape, r: &Tape) -> Option<bool> {
        if f.positive(r.start) || r.positive(f.start) {
            return Some(true);
        }
        if f.done() || r.done() {
            return Some(false);
        }
        let (a, b) = if f.order.len() <= r.order.len() {
            (f, r)
        } else {
            (r, f)
        };
        a.order
            .iter()
            .any(|&x| x != a.start && b.contains(x))
            .then_some(true)
    }

    fn pair(
        g: &impl Graph,
        f: &mut Arm<'_>,
        r: &mut Arm<'_>,
        ledger: &mut Ledger,
        pivots: &mut u64,
        mut first_reverse: Option<bool>,
    ) -> bool {
        if let Some(answer) = inherited(&f.clock.tape, &r.clock.tape) {
            return answer;
        }
        loop {
            // Never pledge an event twice. Spend any older credits still
            // needed by this pair before funding another round.
            if !f.ticket.pending && !r.ticket.pending {
                *pivots += 1;
                f.ticket.pending = true;
                r.ticket.pending = true;
            }
            let reverse = match (f.ticket.pending, r.ticket.pending) {
                (true, false) => false,
                (false, true) => true,
                (true, true) => *first_reverse.get_or_insert_with(|| r.degree(g) < f.degree(g)),
                (false, false) => unreachable!(),
            };
            let answer = if reverse {
                r.spend(g, &f.clock.tape, ledger)
            } else {
                f.spend(g, &r.clock.tape, ledger)
            };
            if let Some(value) = answer {
                return value;
            }
        }
    }

    pub(super) fn solve(g: &impl Graph, pairs: &[(u64, u64)], check: bool) -> Outcome {
        run(g, pairs, check, None)
    }

    fn run(
        g: &impl Graph,
        pairs: &[(u64, u64)],
        check: bool,
        first_reverse: Option<bool>,
    ) -> Outcome {
        let mut ledger = Ledger::default();
        let mut answers = ledger.vector(pairs.len());
        answers.resize(pairs.len(), false);
        let mut forward = clocks(pairs, false, &mut ledger);
        let mut reverse = clocks(pairs, true, &mut ledger);
        let n = forward.len() + reverse.len();
        let mut credits = ledger.vector(n);
        credits.resize(n, Ticket::default());
        let (left, right) = credits.split_at_mut(forward.len());
        let (mut pivots, mut retired) = (0_u64, 0_u64);
        for (i, &(s, t)) in pairs.iter().enumerate() {
            let mut f = Arm::at(&mut forward, left, s, false);
            let mut r = Arm::at(&mut reverse, right, t, true);
            answers[i] = pair(g, &mut f, &mut r, &mut ledger, &mut pivots, first_reverse);
            retired += f.finish(&mut ledger) + r.finish(&mut ledger);
        }
        debug_assert!(credits.iter().all(|c| !c.pending));
        ledger.release(credits);
        ledger.release(forward);
        ledger.release(reverse);
        debug_assert_eq!(ledger.live, payload(&answers));
        assert_eq!(
            u128::from(ledger.work) + u128::from(retired),
            2 * u128::from(pivots)
        );
        let opt = if check {
            let value = exact::optimum(g, pairs, &answers, &mut ledger.visits);
            assert!(
                pivots <= value && value <= ledger.work,
                "funded prefix bound"
            );
            assert!(ledger.work.div_ceil(2) <= value, "factor-two bound");
            Some(value)
        } else {
            None
        };
        Outcome {
            answers,
            work: ledger.work,
            visits: ledger.visits,
            peak_bytes: ledger.peak,
            opt,
        }
    }
}

// The diagnostic checker deliberately shares no cursor, reachability state or
// stopping decisions with the online traversal.
mod exact {
    use super::Graph;
    use std::collections::{BTreeMap, VecDeque, btree_map::Entry};

    type Root = (bool, u64);

    struct Trace {
        // First strictly positive arrival. A return to start is recorded here
        // but never enqueued again.
        first: BTreeMap<u64, u64>,
        complete: Option<u64>,
    }

    fn trace(g: &impl Graph, (rev, start): Root, bound: u64, visits: &mut u64) -> Trace {
        let mut first = BTreeMap::new();
        let mut queue = VecDeque::from([start]);
        let mut n = 0;
        while let Some(x) = queue.pop_front() {
            *visits += 1;
            g.visit(rev, x, 0, |v| {
                n += 1;
                if let Entry::Vacant(at) = first.entry(v) {
                    at.insert(n);
                    if v != start {
                        queue.push_back(v);
                    }
                }
                n < bound
            });
            // The last success did not buy the list's terminal reply.
            if n == bound {
                return Trace {
                    first,
                    complete: None,
                };
            }
            n += 1;
            if n == bound {
                break;
            }
        }
        Trace {
            first,
            complete: queue.is_empty().then_some(n),
        }
    }

    // All minimal ways to finish one certificate, without the invalid
    // zero-by-zero meet at a self-pair.
    fn frontier(s: u64, t: u64, f: &Trace, r: &Trace) -> (Vec<(u64, u64)>, bool) {
        let mut options = Vec::new();
        if let Some(&n) = f.first.get(&t) {
            options.push((n, 0));
        }
        if let Some(&n) = r.first.get(&s) {
            options.push((0, n));
        }
        for (&v, &a) in &f.first {
            if let Some(&b) = r.first.get(&v) {
                options.push((a, b));
            }
        }
        let positive = !options.is_empty();
        if let Some(n) = f.complete {
            options.push((n, 0));
        }
        if let Some(n) = r.complete {
            options.push((0, n));
        }
        options.sort_unstable();
        let mut best = u64::MAX;
        options.retain(|&(_, b)| {
            if b >= best {
                return false;
            }
            best = b;
            true
        });
        (options, positive)
    }

    const SOURCE: usize = 0;
    const SINK: usize = 1;

    // Integer blocking flow. A residual pair has consecutive edge indices.
    struct Network {
        adj: Vec<Vec<usize>>,
        to: Vec<usize>,
        residual: Vec<u64>,
    }

    impl Network {
        fn new() -> Self {
            Self {
                adj: vec![vec![], vec![]],
                to: vec![],
                residual: vec![],
            }
        }

        fn node(&mut self) -> usize {
            let id = self.adj.len();
            self.adj.push(Vec::new());
            id
        }

        fn arc(&mut self, u: usize, v: usize, capacity: u64) {
            let e = self.to.len();
            self.adj[u].push(e);
            self.adj[v].push(e + 1);
            self.to.extend([v, u]);
            self.residual.extend([capacity, 0]);
        }

        fn below(mut self, cap: u64) -> Option<u64> {
            let mut total = 0;
            loop {
                let mut level = vec![usize::MAX; self.adj.len()];
                level[SOURCE] = 0;
                let mut queue = VecDeque::from([SOURCE]);
                while let Some(u) = queue.pop_front() {
                    for &e in &self.adj[u] {
                        let v = self.to[e];
                        if self.residual[e] > 0 && level[v] == usize::MAX {
                            level[v] = level[u] + 1;
                            queue.push_back(v);
                        }
                    }
                }
                if level[SINK] == usize::MAX {
                    return Some(total);
                }
                let mut at = vec![0; self.adj.len()];
                let mut path: Vec<usize> = Vec::new();
                let mut u = SOURCE;
                loop {
                    if u == SINK {
                        let delta = path.iter().map(|&e| self.residual[e]).min().unwrap();
                        if delta >= cap - total {
                            return None;
                        }
                        total += delta;
                        for &e in &path {
                            self.residual[e] -= delta;
                            self.residual[e ^ 1] += delta;
                        }
                        let first = path.iter().position(|&e| self.residual[e] == 0).unwrap();
                        u = self.to[path[first] ^ 1];
                        path.truncate(first);
                    } else if at[u] == self.adj[u].len() {
                        let Some(back) = path.pop() else { break };
                        u = self.to[back ^ 1];
                        at[u] += 1;
                    } else {
                        let e = self.adj[u][at[u]];
                        let v = self.to[e];
                        if self.residual[e] > 0 && level[v] == level[u] + 1 {
                            path.push(e);
                            u = v;
                        } else {
                            at[u] += 1;
                        }
                    }
                }
            }
        }
    }

    // Threshold events with equal root and depth are one shared decision.
    struct Cut {
        graph: Network,
        ids: BTreeMap<Root, BTreeMap<u64, usize>>,
        hard: u64,
    }

    impl Cut {
        fn event(&mut self, key: Root, n: u64) -> usize {
            let ids = self.ids.entry(key).or_default();
            *ids.entry(n).or_insert_with(|| self.graph.node())
        }

        fn demand(&mut self, s: u64, t: u64, options: &[(u64, u64)]) {
            // The distinct points (a_i,b_i) increase in a and decrease in b.
            // To escape an infeasible corner buy F>=a_i or R>=b_(i-1).
            // An absent literal is fixed false using a terminal.
            let mut previous = SOURCE;
            for &(a, b) in options {
                if a > 0 {
                    let f = self.event((false, s), a);
                    self.graph.arc(previous, f, self.hard);
                }
                if b == 0 {
                    return;
                }
                previous = self.event((true, t), b);
            }
            self.graph.arc(previous, SINK, self.hard);
        }

        fn solve(mut self) -> Option<u64> {
            for ((rev, _), events) in self.ids {
                let mut previous = None;
                let mut paid = 0;
                for (n, v) in events {
                    if rev {
                        self.graph.arc(SOURCE, v, n - paid);
                    } else {
                        self.graph.arc(v, SINK, n - paid);
                    }
                    if let Some(u) = previous {
                        if rev {
                            self.graph.arc(u, v, self.hard);
                        } else {
                            self.graph.arc(v, u, self.hard);
                        }
                    }
                    previous = Some(v);
                    paid = n;
                }
            }
            self.graph.below(self.hard)
        }
    }

    fn bounded(
        g: &impl Graph,
        pairs: &BTreeMap<(u64, u64), bool>,
        visits: &mut u64,
        bound: u64,
    ) -> Option<u64> {
        let mut tapes = BTreeMap::new();
        let mut cut = Cut {
            graph: Network::new(),
            ids: BTreeMap::new(),
            hard: bound + 1,
        };
        for (&(s, t), &answer) in pairs {
            let f = (false, s);
            let r = (true, t);
            for key in [f, r] {
                tapes
                    .entry(key)
                    .or_insert_with(|| trace(g, key, bound, visits));
            }
            let (options, positive) = frontier(s, t, &tapes[&f], &tapes[&r]);
            if options.is_empty() {
                return None;
            }
            // As soon as a certificate exists, its truth value is final.
            // The supplied answer never participates in the minimization.
            assert_eq!(positive, answer, "checker disagrees on {s} -> {t}");
            cut.demand(s, t, &options);
        }
        cut.solve()
    }

    pub(super) fn optimum(
        g: &impl Graph,
        pairs: &[(u64, u64)],
        answers: &[bool],
        visits: &mut u64,
    ) -> u64 {
        let mut distinct = BTreeMap::new();
        for (&pair, &answer) in pairs.iter().zip(answers) {
            if let Some(old) = distinct.insert(pair, answer) {
                assert_eq!(old, answer, "inconsistent duplicate {pair:?}");
            }
        }
        let mut bound = 1;
        loop {
            if let Some(exact) = bounded(g, &distinct, visits, bound) {
                // Every excluded plan spends more than bound on one tape.
                return exact;
            }
            bound = bound.checked_mul(2).expect("offline prefix bound overflow");
        }
    }
}
