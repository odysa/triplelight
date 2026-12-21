//! Forecast compact discovery storage from the prior logical traversal.
//! No physical worker code runs here. Direct keys enter before discovery.

use super::{Cursor, Graph, HashMap, HashSet, Mode, Policy};

pub(super) type Bill = [usize; 4];
const CUT: [usize; 3] = [8, 64, usize::MAX];

pub(super) struct Axis {
    pub(super) rank: HashMap<usize, usize>,
    entries: Vec<(usize, u128)>,
}

impl Axis {
    pub(super) fn new(g: &Graph, mode: Mode, d: usize, values: &[(u64, u64)]) -> Self {
        let mut axis = Self {
            rank: HashMap::new(),
            entries: Vec::new(),
        };
        for &(id, weight) in values.iter().filter(|v| v.1 != 0) {
            let key = g.key(mode, d, g.ranks[&id]);
            let i = *axis.rank.entry(key).or_insert_with(|| {
                axis.entries.push((key, 0));
                axis.entries.len() - 1
            });
            axis.entries[i].1 += u128::from(weight);
        }
        axis
    }
}

fn capacity(n: usize) -> usize {
    match n {
        0 => 0,
        1..=3 => 3,
        4..=7 => 7,
        _ => 7 * n.div_ceil(7).next_power_of_two(),
    }
}

// Compare against a hash table with logically deleted keys. Its observed
// usable capacity may differ from the append-only curve.
#[derive(Default)]
struct Credits {
    set: HashSet<usize>,
    added: usize,
    high: usize,
}

impl Credits {
    fn admit(&mut self, rank: usize) {
        self.added += usize::from(self.set.insert(rank));
        self.high = self.high.max(self.set.len());
    }

    fn prices(&self) -> [usize; 4] {
        let now = self.set.len();
        let ideal = capacity(self.high);
        let low = ideal.saturating_sub(self.added - now).max(now);
        [now, low, ideal, capacity(self.added)].map(|n| 16 * n)
    }
}

#[derive(Default)]
struct Traffic {
    grows: usize,
    copies: usize,
    shifts: usize,
    lifts: usize,
    transfers: usize,
}

// Count shifts off the hot path, including for the unbounded control.
// Within each kind, insertion moves only entries strictly on one side
// of the incoming key. The two sides use opposite order statistics.
fn movements(keys: &[(usize, bool)], log: &mut [Traffic; 3]) {
    for exception in [false, true] {
        let mut ordered: Vec<_> = keys
            .iter()
            .filter(|p| p.1 == exception)
            .map(|p| p.0)
            .collect();
        ordered.sort_unstable();
        assert!(ordered.windows(2).all(|w| w[0] < w[1]));
        let mut bit = vec![0usize; ordered.len() + 1];
        let mut count = 0;
        for (i, &(key, other)) in keys.iter().enumerate() {
            if other != exception {
                continue;
            }
            let rank = ordered.binary_search(&key).unwrap() + 1;
            let mut j = rank;
            let mut below = 0;
            while j > 0 {
                below += bit[j];
                j &= j - 1;
            }
            let shift = if exception { 3 * below } else { count - below };
            for (traffic, cut) in log.iter_mut().zip(CUT) {
                if i < cut {
                    traffic.shifts += shift;
                }
            }
            j = rank;
            while j < bit.len() {
                bit[j] += 1;
                j += j & j.wrapping_neg();
            }
            count += 1;
        }
    }
}

#[derive(Clone, Copy, Default)]
struct Store {
    used: usize,
    slots: usize,
}

impl Store {
    // Return the previous vector still present at allocation or lift.
    fn insert(
        &mut self,
        n: usize,
        extra: usize,
        width: usize,
        cut: usize,
        log: &mut Traffic,
    ) -> usize {
        let old = self.slots;
        if n > cut {
            self.used = n * width;
            self.slots = capacity(n) * width;
            if n - cut == 1 {
                log.lifts += 1;
                log.transfers += n - 1;
                return old;
            }
        } else {
            let demand = n + 2 * extra;
            if demand > old {
                log.grows += 1;
                log.copies += self.used;
                self.slots = demand.next_power_of_two().min(3 * capacity(n));
                self.used = demand;
                return old;
            }
            self.used = demand;
        }
        0
    }
}

type Prices = [[usize; 10]; 6];
const EMPTY: Prices = [[0; 10]; 6];

#[derive(Default)]
struct Run {
    events: [usize; 2],
    turns: [usize; 2],
    traffic: [Traffic; 3],
    canonical: usize,
    extra: usize,
    peaks: Prices,
}

struct Track {
    tape: Cursor,
    joint: bool,
    ended: bool,
    keys: Vec<(usize, bool)>,
    extras: usize,
    live: HashSet<usize>,
    direct: Credits,
    stamps: Credits,
    stores: [Store; 3],
}

impl Track {
    fn new(d: usize, mode: Mode, key: usize, joint: bool) -> Self {
        Self {
            tape: Cursor::new(d, mode, key),
            joint,
            ended: false,
            keys: vec![],
            extras: 0,
            live: HashSet::new(),
            direct: Credits::default(),
            stamps: Credits::default(),
            stores: [Store::default(); 3],
        }
    }

    fn start(&mut self, log: &mut Run) {
        if !self.tape.active {
            self.tape.start();
            log.turns[self.tape.d] += 1;
        }
    }

    fn expire(&mut self, rank: usize) {
        self.direct.set.remove(&rank);
        self.stamps.set.remove(&rank);
        self.tape.support.remove(&rank);
    }

    fn step(
        &mut self,
        g: &Graph,
        axis: &Axis,
        rank: usize,
        log: &mut Run,
    ) -> (Option<usize>, [usize; 3]) {
        assert!(!self.ended);
        let t = &mut self.tape;
        log.events[t.d] += 1;
        let Some(x) = t.advance(g, axis, rank, true) else {
            return (None, [0; 3]);
        };
        let key = g.key(t.mode, t.d, x);
        let terminal = g.key(t.mode, 1 - t.d, x);
        let masked = key == g.minimum.len();
        if let Some(&r) = axis.rank.get(&terminal) {
            if r >= rank {
                self.direct.admit(r);
                if t.d == 1 && t.mode != Mode::Raw && (!self.joint || masked) {
                    self.stamps.admit(r);
                }
            }
        }
        assert_eq!(self.direct.set.len(), t.support.len());
        if masked || !self.live.insert(key) {
            return (Some(x), [0; 3]);
        }
        let exceptional = key != x || terminal != x;
        let small = t.mode == Mode::Raw || self.joint;
        assert!(!small || !exceptional);
        self.keys.push((key, exceptional));
        self.extras += usize::from(exceptional);
        log.canonical += usize::from(!exceptional);
        log.extra += usize::from(exceptional);
        let n = self.keys.len();
        let old = std::array::from_fn(|i| {
            let old = self.stores[i].insert(
                n,
                self.extras,
                if small { 1 } else { 3 },
                CUT[i],
                &mut log.traffic[i],
            );
            assert!(self.stores[i].used <= 3 * n && self.stores[i].slots <= 3 * capacity(n));
            old
        });
        (Some(x), old)
    }

    fn prices(&self, old: [usize; 3]) -> Prices {
        if self.ended || !self.tape.active {
            return EMPTY;
        }
        debug_assert!(self.tape.records(false)[2] >= self.keys.len());
        let direct = [self.direct.prices(), self.stamps.prices()];
        std::array::from_fn(|i| {
            let contact = self.stores[i / 2];
            let [active, lo, mid, hi] = direct[i % 2];
            let x = 8 * contact.used;
            let y = 8 * contact.slots;
            let z = y + 8 * old[i / 2];
            [
                x,
                y,
                x + active,
                y + lo,
                y + mid,
                y + hi,
                z,
                z + lo,
                z + mid,
                z + hi,
            ]
        })
    }

    fn close(&mut self, log: &mut Run) {
        movements(&self.keys, &mut log.traffic);
        self.keys.clear();
        self.ended = true;
    }
}

fn plus(a: Prices, b: Prices) -> Prices {
    std::array::from_fn(|i| std::array::from_fn(|k| a[i][k] + b[i][k]))
}

fn observe(peak: &mut Prices, value: Prices) {
    for (out, row) in peak.iter_mut().zip(value) {
        for (x, n) in out.iter_mut().zip(row) {
            *x = (*x).max(n);
        }
    }
}

pub(super) fn compare(g: &Graph, mode: Mode, policy: Policy, axes: &[Axis; 2]) {
    if policy != Policy::Meeting {
        return;
    }
    let joint = std::env::args().nth(2).as_deref() == Some("joint");
    let mut columns: Vec<_> = axes[1]
        .entries
        .iter()
        .map(|&(t, _)| Track::new(1, mode, t, joint))
        .collect();
    let mut log = Run::default();
    let mut mass = 0u128;
    for (i, &(s, w)) in axes[0].entries.iter().enumerate() {
        let mut a = Track::new(0, mode, s, joint);
        a.start(&mut log);
        for (j, &(t, v)) in axes[1].entries.iter().enumerate() {
            let idle = columns
                .iter()
                .enumerate()
                .filter(|(q, _)| *q != j)
                .fold(EMPTY, |z, (_, track)| plus(z, track.prices([0; 3])));
            let b = &mut columns[j];
            let mut answer = a.tape.decide(t, j);
            if answer.is_none() {
                b.start(&mut log);
                answer = b.tape.decide(s, i);
            }
            if answer.is_none() && !a.tape.literals.is_disjoint(&b.tape.literals) {
                answer = Some(true);
            }
            while answer.is_none() {
                let (x, old) = a.step(g, &axes[1], j, &mut log);
                observe(
                    &mut log.peaks,
                    plus(idle, plus(a.prices(old), b.prices([0; 3]))),
                );
                let (y, old) = b.step(g, &axes[0], i, &mut log);
                observe(
                    &mut log.peaks,
                    plus(idle, plus(a.prices([0; 3]), b.prices(old))),
                );
                answer = a.tape.decide(t, j).or_else(|| b.tape.decide(s, i));
                if answer.is_none()
                    && (x.is_some_and(|z| b.tape.literals.contains(&z))
                        || y.is_some_and(|z| a.tape.literals.contains(&z)))
                {
                    answer = Some(true);
                }
            }
            if answer == Some(true) {
                mass += w * v;
            }
            a.expire(j);
            b.expire(i);
            if b.tape.active
                && !b.ended
                && (b.tape.exhausted() || b.tape.support.len() == axes[0].entries.len() - 1 - i)
            {
                b.close(&mut log);
            }
        }
        a.close(&mut log);
    }
    assert!(columns.iter().all(|b| b.ended || !b.tape.active));
    print!("{mode:?} {mass}");
    for n in log
        .events
        .into_iter()
        .chain(log.turns)
        .chain([log.canonical, log.extra])
        .chain(
            log.traffic
                .into_iter()
                .flat_map(|t| [t.grows, t.copies, t.shifts, t.lifts, t.transfers]),
        )
        .chain(log.peaks.into_iter().flatten())
    {
        print!(" {n}");
    }
    println!();
}
