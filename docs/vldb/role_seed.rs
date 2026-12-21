//! Replace only the accounting module of the registered role_support.rs
//! cursor. Use private retained tapes to price Meeting in row order.
//! Statistics are for occupied entries and usable table capacities.
//! No allocation metadata or RSS is modeled.

use super::{Cursor, Graph, HashMap, HashSet, Mode, Policy};

pub(super) type Bill = [usize; 4];

pub(super) struct Axis {
    pub(super) rank: HashMap<usize, usize>,
    keys: Vec<usize>,
    weights: Vec<u128>,
}

impl Axis {
    pub(super) fn new(g: &Graph, mode: Mode, d: usize, values: &[(u64, u64)]) -> Self {
        let mut rank = HashMap::new();
        let mut weights = vec![];
        let mut keys = vec![];
        for &(id, weight) in values {
            if weight > 0 {
                let key = g.key(mode, d, g.ranks[&id]);
                let position = *rank.entry(key).or_insert_with(|| {
                    keys.push(key);
                    weights.push(0u128);
                    keys.len() - 1
                });
                weights[position] += u128::from(weight);
            }
        }
        Self {
            rank,
            keys,
            weights,
        }
    }
}

#[derive(Default)]
struct Totals {
    events: [usize; 2],
    starts: [usize; 2],
    returns: usize,
    alias_returns: usize,
    singletons: usize,
    exceptions: usize,
    peaks: [usize; 3],
}

#[derive(Default, Clone, Copy)]
struct Counts {
    present: usize,
    max_live: usize,
    inserted: usize,
}

impl Counts {
    fn update(&mut self, size: usize) {
        self.inserted += size.saturating_sub(self.present);
        self.max_live = self.max_live.max(size);
        self.present = size;
    }

    fn price(self) -> [usize; 4] {
        let occupied = self.present;
        let nominal = capacity(self.max_live);
        let floor = nominal
            .saturating_sub(self.inserted - self.present)
            .max(occupied);
        let ceiling = capacity(self.inserted);
        [occupied, floor, nominal, ceiling].map(|n| 16 * n)
    }
}

// Empirical append-only capacity curve, separately checked on the build host.
// Direct keys expire. Their usable capacities are bounded conditionally.
fn capacity(count: usize) -> usize {
    match count {
        0 => 0,
        1..=3 => 3,
        4..=7 => 7,
        n => 7 * n.div_ceil(7).next_power_of_two(),
    }
}

#[derive(Clone, Copy)]
struct Core {
    records: usize,
    occupied: usize,
    usable: usize,
}

impl Core {
    fn prices(self, exposed: [usize; 2], d: Counts) -> [usize; METRICS] {
        let [occupied, floor, nominal, ceiling] = d.price();
        let records = self.records + d.present;
        [
            exposed[0] + records,
            exposed[1] + records,
            self.occupied + occupied,
            self.occupied,
            self.usable,
            self.usable + floor,
            self.usable + nominal,
            self.usable + ceiling,
        ]
    }
}

const ARMS: usize = 14;
const METRICS: usize = 8;
type Table = [[usize; METRICS]; ARMS];
const EMPTY: Table = [[0; METRICS]; ARMS];

struct Search {
    cursor: Cursor,
    joint: bool,
    absent: usize,
    ended: bool,
    returned: bool,
    canonical: usize,
    direct: Counts,
    exceptions: Counts,
    empties: HashSet<usize>,
}

impl Search {
    fn new(d: usize, mode: Mode, key: usize, joint: bool, absent: usize) -> Self {
        Self {
            cursor: Cursor::new(d, mode, key),
            joint,
            absent,
            ended: false,
            returned: false,
            canonical: 0,
            direct: Counts::default(),
            exceptions: Counts::default(),
            empties: HashSet::new(),
        }
    }

    fn start(&mut self, log: &mut Totals) {
        if !self.cursor.active {
            self.cursor.start();
            log.starts[self.cursor.d] += 1;
        }
    }

    fn expire(&mut self, rank: usize) {
        self.cursor.support.remove(&rank);
        self.empties.remove(&rank);
        self.direct.update(self.cursor.support.len());
        self.exceptions.update(self.empties.len());
    }

    fn step(&mut self, g: &Graph, axis: &Axis, rank: usize, log: &mut Totals) -> Option<usize> {
        assert!(!self.ended);
        let t = &mut self.cursor;
        log.events[t.d] += 1;
        let old = t.seen.len();
        let id = t.advance(g, axis, rank, true)?;
        let key = g.key(t.mode, t.d, id);
        let terminal = g.key(t.mode, 1 - t.d, id);
        assert!(t.literals.contains(&terminal));
        if key != self.absent && (self.joint || t.mode == Mode::Raw) {
            assert_eq!(key, terminal);
        }
        self.direct.update(t.support.len());
        if key == self.absent {
            if self.joint {
                if let Some(&q) = axis.rank.get(&terminal) {
                    if q >= rank {
                        self.empties.insert(q);
                        self.exceptions.update(self.empties.len());
                    }
                }
            }
        } else {
            let root = key == t.key && !self.returned;
            if root {
                self.returned = true;
                log.returns += 1;
                log.alias_returns += usize::from(id != key);
            }
            if root || t.seen.len() > old {
                if key == id && terminal == id {
                    self.canonical += 1;
                    log.singletons += 1;
                } else {
                    assert!(!self.joint && t.mode != Mode::Raw);
                    log.exceptions += 1;
                }
            }
        }
        let n = [t.seen.len(), t.literals.len(), t.support.len()];
        for (x, y) in log.peaks.iter_mut().zip(n) {
            *x = (*x).max(y);
        }
        Some(id)
    }

    fn state(&self, exposure: bool) -> Table {
        let t = &self.cursor;
        if self.ended || !t.active {
            return EMPTY;
        }
        let d = t.seen.len();
        let l = t.literals.len();
        let omitted = usize::from(!self.returned && t.key != self.absent);
        let none = usize::from(t.seen.contains(&self.absent));
        let h = d - none;
        let m = h - omitted;
        let c = self.canonical;
        let e = m - c;
        let unit = t.mode == Mode::Raw || self.joint;
        assert!(m <= l && (!unit || e == 0));
        let all = Core {
            records: d + l,
            occupied: 16 * d + 8 * l,
            usable: 16 * capacity(d) + 8 * capacity(l),
        };
        let early = Core {
            records: d,
            occupied: 24 * h,
            usable: 24 * capacity(h),
        };
        let seed = Core {
            records: d,
            occupied: 24 * m,
            usable: 24 * capacity(m),
        };
        let late = Core {
            records: d - omitted,
            ..seed
        };
        let scalar = if unit {
            Core {
                records: d,
                occupied: 8 * m,
                usable: 8 * capacity(m),
            }
        } else {
            seed
        };
        let split = Core {
            records: d,
            occupied: 8 * c + 24 * e,
            usable: 8 * capacity(c) + 24 * capacity(e),
        };
        assert!(seed.occupied <= all.occupied && seed.usable <= all.usable);
        assert!(split.occupied <= seed.occupied && 3 * split.usable <= 4 * seed.usable);
        assert!(m < 4 || 6 * split.usable <= 7 * seed.usable);
        let zero = Counts::default();
        let min = self.direct;
        let raw = if t.mode == Mode::Raw { zero } else { min };
        let joint = if self.joint { self.exceptions } else { raw };
        let epoch = if t.d == 0 { zero } else { joint };
        // The cursor oracle accounts for exposure of an alias before
        // filtering. Keep every charge except the tables being replaced.
        let bill = t.records(exposure);
        let base = d + l + min.present;
        let fixed = [bill[2] - base, bill[3] - base];
        [
            (all, min),
            (all, zero),
            (early, min),
            (early, raw),
            (early, joint),
            (early, epoch),
            (seed, min),
            (seed, epoch),
            (late, min),
            (late, epoch),
            (scalar, min),
            (scalar, epoch),
            (split, min),
            (split, epoch),
        ]
        .map(|(core, direct)| core.prices(fixed, direct))
    }
}

struct Monitor<'a> {
    peak: &'a mut Table,
    idle: Table,
}

impl Monitor<'_> {
    fn observe(&mut self, a: &Search, b: &Search, expose: Option<usize>) {
        let forward = a.state(expose == Some(0));
        let reverse = b.state(expose == Some(1));
        for (k, totals) in self.peak.iter_mut().enumerate() {
            for (z, slot) in totals.iter_mut().enumerate() {
                *slot = (*slot).max(self.idle[k][z] + forward[k][z] + reverse[k][z]);
            }
        }
    }
}

fn pivot(
    graph: &Graph,
    axes: &[Axis; 2],
    a: &mut Search,
    b: &mut Search,
    log: &mut Totals,
    cost: &mut Monitor,
) -> bool {
    let s = a.cursor.key;
    let t = b.cursor.key;
    let i = axes[0].rank[&s];
    let j = axes[1].rank[&t];
    a.start(log);
    if let Some(v) = a.cursor.decide(t, j) {
        cost.observe(a, b, None);
        return v;
    }
    b.start(log);
    if let Some(v) = b.cursor.decide(s, i) {
        cost.observe(a, b, None);
        return v;
    }
    if !a.cursor.literals.is_disjoint(&b.cursor.literals) {
        cost.observe(a, b, None);
        return true;
    }
    loop {
        cost.observe(a, b, Some(0));
        let x = a.step(graph, &axes[1], j, log);
        cost.observe(a, b, Some(1));
        let y = b.step(graph, &axes[0], i, log);
        cost.observe(a, b, None);
        if let Some(v) = a.cursor.decide(t, j).or_else(|| b.cursor.decide(s, i)) {
            return v;
        }
        if x.is_some_and(|v| b.cursor.literals.contains(&v))
            || y.is_some_and(|v| a.cursor.literals.contains(&v))
        {
            return true;
        }
    }
}

pub(super) fn compare(graph: &Graph, mode: Mode, policy: Policy, axes: &[Axis; 2]) {
    if policy != Policy::Meeting {
        return;
    }
    let joint = std::env::args().nth(2).as_deref() == Some("joint");
    let new = |d, k| Search::new(d, mode, k, joint, graph.minimum.len());
    let m = axes[0].keys.len();
    let n = axes[1].keys.len();
    let mut fixed = EMPTY;
    for prices in &mut fixed {
        prices[..2].fill(2 * (m + n));
    }
    let mut peak = fixed;
    let mut columns: Vec<_> = axes[1].keys.iter().map(|&t| new(1, t)).collect();
    let mut log = Totals::default();
    let mut mass = 0u128;
    for (i, &s) in axes[0].keys.iter().enumerate() {
        let mut row = new(0, s);
        for j in 0..n {
            let mut idle = fixed;
            for (k, r) in columns.iter().enumerate() {
                if k != j {
                    let p = r.state(false);
                    for (dest, src) in idle.iter_mut().zip(p) {
                        for (x, y) in dest.iter_mut().zip(src) {
                            *x += y;
                        }
                    }
                }
            }
            let b = &mut columns[j];
            let mut cost = Monitor {
                peak: &mut peak,
                idle,
            };
            if pivot(graph, axes, &mut row, b, &mut log, &mut cost) {
                mass += axes[0].weights[i] * axes[1].weights[j];
            }
            row.expire(j);
            b.expire(i);
            b.ended |=
                b.cursor.active && (b.cursor.exhausted() || b.cursor.support.len() == m - i - 1);
        }
    }
    print!("{mode:?} {mass}");
    for p in log
        .events
        .into_iter()
        .chain(log.starts)
        .chain([
            log.returns,
            log.alias_returns,
            log.singletons,
            log.exceptions,
        ])
        .chain(log.peaks)
        .chain(peak.into_iter().flatten())
    {
        print!(" {p}");
    }
    println!();
}
