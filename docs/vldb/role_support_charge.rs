//! Combine local pivot envelopes with the idle reverse cursors. Evaluate
//! all variants against one independently simulated positive-length trace.
use super::{Cursor, Graph, HashMap, Mode, Policy};

pub(super) type Bill = [usize; 4];

pub(super) struct Axis {
    pub(super) rank: HashMap<usize, usize>,
    keys: Vec<usize>,
    weights: Vec<u128>,
}

impl Axis {
    pub(super) fn new(g: &Graph, mode: Mode, dir: usize, entries: &[(u64, u64)]) -> Self {
        let mut rank = HashMap::new();
        let mut keys = vec![];
        let mut weights = vec![];
        for &(id, w) in entries {
            if w == 0 {
                continue;
            }
            let key = g.key(mode, dir, g.ranks[&id]);
            let i = *rank.entry(key).or_insert_with(|| {
                keys.push(key);
                weights.push(0u128);
                keys.len() - 1
            });
            weights[i] += u128::from(w);
        }
        Self {
            rank,
            keys,
            weights,
        }
    }
}

#[derive(Default)]
struct Log {
    events: [usize; 2],
    starts: [usize; 2],
    reused: usize,
    meetings: usize,
    positive: u128,
    early_paid: u128,
    closed: [usize; 2],
    skipped: usize,
    credited: usize,
}

#[derive(Default)]
struct Envelope(Bill);

impl Envelope {
    fn observe(&mut self, a: Bill, b: Bill) {
        for k in 0..4 {
            self.0[k] = self.0[k].max(a[k] + b[k]);
        }
    }
}

struct Job<'a> {
    g: &'a Graph,
    left: &'a Axis,
    right: &'a Axis,
    policy: Policy,
    log: Log,
}

impl Job<'_> {
    fn positive(
        &mut self,
        i: usize,
        j: usize,
        f: &mut Cursor,
        r: &mut Cursor,
        peak: &mut Envelope,
    ) -> bool {
        let meeting = self.policy == Policy::Meeting;
        let paired = !matches!(self.policy, Policy::Forward | Policy::Reverse);
        f.start();
        if let Some(v) = f.decide(r.key, j) {
            peak.observe(f.records(false), r.records(false));
            return v;
        }
        if paired {
            r.start();
            if let Some(v) = r.decide(f.key, i) {
                peak.observe(f.records(false), r.records(false));
                return v;
            }
            if meeting && !f.literals.is_disjoint(&r.literals) {
                self.log.meetings += 1;
                peak.observe(f.records(false), r.records(false));
                return true;
            }
        }
        loop {
            peak.observe(f.records(true), r.records(false));
            let x = f.advance(self.g, self.right, j, meeting);
            self.log.events[f.d] += 1;
            let direct = f.decide(r.key, j);
            if !paired || (self.policy == Policy::Early && direct.is_some()) {
                peak.observe(f.records(false), r.records(false));
                if let Some(v) = direct {
                    return v;
                }
                continue;
            }
            peak.observe(f.records(false), r.records(true));
            let y = r.advance(self.g, self.left, i, meeting);
            self.log.events[r.d] += 1;
            peak.observe(f.records(false), r.records(false));
            let reverse = r.decide(f.key, i);
            if let Some(v) = direct.or(reverse) {
                assert!(direct.is_none() || reverse.is_none() || direct == reverse);
                return v;
            }
            if meeting
                && (x.is_some_and(|id| r.literals.contains(&id))
                    || y.is_some_and(|id| f.literals.contains(&id)))
            {
                self.log.meetings += 1;
                return true;
            }
        }
    }
}

// Retire, restrict terminal support, release last uses, also release on
// exhaustion, instead release on saturation, or accept either certificate.
const VARIANTS: usize = 6;
type Prices = [[usize; 2]; VARIANTS];

#[derive(Default)]
struct Release {
    end: bool,
    saturated: bool,
    expired: bool,
}

impl Release {
    fn done(&self, policy: usize) -> bool {
        match policy {
            0 | 1 => false,
            2 => self.expired,
            3 => self.expired || self.end,
            4 => self.expired || self.saturated,
            5 => self.expired || self.end || self.saturated,
            _ => unreachable!(),
        }
    }

    fn close(&mut self, job: &mut Job<'_>, i: usize, j: usize, reverse: &Cursor) {
        let paid = self.done(5);
        let left = job.left.keys.len() - i - 1;
        self.expired = left == 0;
        self.end = reverse.exhausted();
        self.saturated = reverse.active && reverse.support.len() == left;
        if !paid && self.done(5) && left > 0 {
            job.log.closed[usize::from(!self.end)] += 1;
            job.log.skipped += left;
            job.log.credited += reverse.support.len();
            for &h in &reverse.support {
                assert!(h > i);
                job.log.early_paid += job.left.weights[h] * job.right.weights[j];
            }
        }
    }
}

fn add(bill: &mut Prices, cost: Bill, release: &Release, without: Bill) {
    for k in 0..VARIANTS {
        let p = if release.done(k) { without } else { cost };
        for u in 0..2 {
            bill[k][u] += p[u + 2 * usize::from(k > 0)];
        }
    }
}

pub(super) fn compare(g: &Graph, mode: Mode, policy: Policy, axes: &[Axis; 2]) {
    let d = usize::from(policy == Policy::Reverse);
    let mut job = Job {
        g,
        left: &axes[d],
        right: &axes[1 - d],
        policy,
        log: Log::default(),
    };
    let m = job.left.keys.len();
    let n = job.right.keys.len();
    let base = 2 * (m + n);
    let mut peak = [[base; 2]; VARIANTS];
    let mut columns: Vec<_> = job
        .right
        .keys
        .iter()
        .map(|&key| (Cursor::new(1 - d, mode, key), Release::default()))
        .collect();
    for i in 0..m {
        let mut row = Cursor::new(d, mode, job.left.keys[i]);
        for j in 0..n {
            let mut price = [[base; 2]; VARIANTS];
            for (other, (c, flag)) in columns.iter().enumerate() {
                if other != j {
                    add(&mut price, c.records(false), flag, [0; 4]);
                }
            }
            let (column, release) = &mut columns[j];
            let old = job.log.events;
            let mut pair = Envelope::default();
            let yes = job.positive(i, j, &mut row, column, &mut pair);
            let idle = old == job.log.events;
            job.log.reused += usize::from(idle);
            if yes {
                let due = job.left.weights[i] * job.right.weights[j];
                job.log.positive += due;
                if !release.done(5) {
                    job.log.early_paid += due;
                }
            }
            if release.done(5) {
                assert!(idle && column.decide(row.key, i) == Some(yes));
            }
            add(&mut price, pair.0, release, row.records(false));
            for k in 0..VARIANTS {
                for u in 0..2 {
                    peak[k][u] = peak[k][u].max(price[k][u]);
                }
            }
            row.support.remove(&j);
            column.support.remove(&i);
            release.close(&mut job, i, j, column);
        }
        job.log.starts[d] += usize::from(row.active);
    }
    let log = job.log;
    assert_eq!(log.early_paid, log.positive);
    let mut starts = log.starts;
    starts[1 - d] = columns.iter().filter(|(r, _)| r.active).count();
    print!(
        "{mode:?} {policy:?} {} {} {} {} {} {} {} {} {} {} {} {} {}",
        log.positive,
        m * n,
        log.events[0],
        log.events[1],
        starts[0],
        starts[1],
        log.reused,
        log.meetings,
        log.closed[0],
        log.closed[1],
        log.skipped,
        log.credited,
        columns.iter().filter(|(r, _)| r.exhausted()).count()
    );
    for p in peak {
        print!(" {} {}", p[0], p[1]);
    }
    println!();
}
