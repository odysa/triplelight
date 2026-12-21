//! Alternate accounting module for the pinned role_support.rs traversal.
//! Reuse its immutable graph, cursor and event ABI, including alias exposure.
//! Keep the full history as a reference, check projected membership online.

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
            if weight == 0 {
                continue;
            }
            let key = g.key(mode, d, g.ranks[&id]);
            let i = *rank.entry(key).or_insert_with(|| {
                keys.push(key);
                weights.push(0u128);
                keys.len() - 1
            });
            weights[i] += u128::from(weight);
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
    meetings: usize,
    reused: usize,
    new_min: usize,
    decreases: usize,
    late_root: usize,
    unknown: usize,
}

// The minima stand for extra fields in the existing discovery entries.
// unknown holds terminal ranks with no corresponding live discovery key.
struct Probe {
    tape: Cursor,
    minima: HashMap<usize, (usize, usize)>,
    positive_seed: bool,
    unknown: HashSet<usize>,
    credited: bool,
}

impl Probe {
    fn new(d: usize, mode: Mode, key: usize) -> Self {
        Self {
            tape: Cursor::new(d, mode, key),
            minima: HashMap::new(),
            positive_seed: false,
            unknown: HashSet::new(),
            credited: false,
        }
    }

    fn expire(&mut self, rank: usize) {
        self.tape.support.remove(&rank);
        self.unknown.remove(&rank);
    }

    fn overlap(&self, other: &Self) -> bool {
        let (x, y) = (&self.minima, &other.minima);
        let (small, large) = if x.len() < y.len() { (x, y) } else { (y, x) };
        let overlap = small
            .values()
            .any(|&(id, key)| large.get(&key).is_some_and(|&(v, _)| v == id));
        assert_eq!(
            overlap,
            !self.tape.literals.is_disjoint(&other.tape.literals)
        );
        overlap
    }

    fn update(&self, event: Option<(usize, usize)>) -> bool {
        event.is_some_and(|(id, key)| self.minima.get(&key).is_some_and(|&(v, _)| v == id))
    }

    fn decide(&self, goal: usize, rank: usize, cfg: &Config) -> Option<bool> {
        let t = &self.tape;
        let answer = t.decide(goal, rank);
        let yes = answer == Some(true);
        if cfg.meet() {
            assert_eq!(t.literals.contains(&goal), yes);
        }
        if t.mode == Mode::Raw || cfg.joint {
            let has = if goal == cfg.dead() {
                false
            } else if goal == t.key {
                self.positive_seed
            } else {
                t.seen.contains(&goal)
            };
            assert_eq!(has || self.unknown.contains(&rank), yes);
        }
        answer
    }

    fn step(
        &mut self,
        cfg: &Config,
        axis: &Axis,
        at: usize,
        log: &mut Totals,
    ) -> Option<(usize, usize)> {
        assert!(!self.credited);
        let t = &mut self.tape;
        let g = cfg.graph;
        log.events[t.d] += 1;
        let id = t.advance(g, axis, at, cfg.meet())?;
        let next = g.key(t.mode, t.d, id);
        let terminal = g.key(t.mode, 1 - t.d, id);
        if cfg.meet() {
            // A genuine owner is never the empty terminal class. The
            // first delivery in its class must be its leader.
            assert!(t.literals.contains(&terminal));
        }
        if next == cfg.dead() {
            if cfg.joint {
                if let Some(&r) = axis.rank.get(&terminal) {
                    if r >= at && self.unknown.insert(r) {
                        log.unknown += 1;
                    }
                }
            }
            return None;
        }
        assert!(t.seen.contains(&next));
        if cfg.joint || t.mode == Mode::Raw {
            assert_eq!(terminal, next);
        }
        if next == t.key && !self.positive_seed {
            self.positive_seed = true;
            log.late_root += 1;
        }
        if !cfg.meet() {
            return None;
        }
        let prior = self.minima.entry(next).or_insert((usize::MAX, usize::MAX));
        if id >= prior.0 {
            return None;
        }
        log.new_min += usize::from(prior.0 == usize::MAX);
        log.decreases += usize::from(prior.0 != usize::MAX);
        *prior = (id, terminal);
        Some(*prior)
    }
}

struct Config<'a> {
    graph: &'a Graph,
    policy: Policy,
    joint: bool,
}

impl Config<'_> {
    fn dead(&self) -> usize {
        self.graph.minimum.len()
    }

    fn meet(&self) -> bool {
        self.policy == Policy::Meeting
    }

    fn paired(&self) -> bool {
        !matches!(self.policy, Policy::Forward | Policy::Reverse)
    }
}

// Base, full-literal leader and raw discovery reuse, minima alone,
// minima with raw, then joint live keys, then an outer-cursor epoch.
// Entries at offsets 0,1 are prefiltered and streamed alias exposure.
const WIDTH: usize = 12;
type Prices = [usize; WIDTH];

fn prices(q: &Probe, cfg: &Config, outer: bool, expose: bool) -> Prices {
    if q.credited {
        return [0; WIDTH];
    }
    let t = &q.tape;
    let cost = t.records(expose);
    let direct = t.support.len();
    let literal = t.literals.len();
    let raw = t.mode == Mode::Raw;
    let saved = if cfg.meet() || raw { direct } else { 0 };
    let raw_saved = if raw { direct } else { 0 };
    let combined = if raw {
        direct
    } else if cfg.joint {
        direct - q.unknown.len()
    } else {
        0
    };
    let outer_saved = if outer { direct } else { combined };
    let deductions = [
        0,
        saved,
        literal,
        literal + raw_saved,
        literal + combined,
        literal + outer_saved,
    ];
    std::array::from_fn(|j| cost[2 + j % 2] - deductions[j / 2])
}

struct Monitor<'a> {
    peak: &'a mut Prices,
    idle: Prices,
}

impl Monitor<'_> {
    fn observe(&mut self, cfg: &Config, a: &Probe, b: &Probe, advance: Option<bool>) {
        let f = prices(a, cfg, true, advance == Some(false));
        let r = prices(b, cfg, false, advance == Some(true));
        for k in 0..WIDTH {
            self.peak[k] = self.peak[k].max(self.idle[k] + f[k] + r[k]);
        }
    }
}

fn pivot(
    cfg: &Config,
    axes: [&Axis; 2],
    a: &mut Probe,
    b: &mut Probe,
    log: &mut Totals,
    cost: &mut Monitor,
) -> bool {
    let s = a.tape.key;
    let t = b.tape.key;
    let i = axes[0].rank[&s];
    let j = axes[1].rank[&t];
    a.tape.start();
    if let Some(v) = a.decide(t, j, cfg) {
        cost.observe(cfg, a, b, None);
        return v;
    }
    if cfg.paired() {
        b.tape.start();
        if let Some(v) = b.decide(s, i, cfg) {
            cost.observe(cfg, a, b, None);
            return v;
        }
        if cfg.meet() && a.overlap(b) {
            log.meetings += 1;
            cost.observe(cfg, a, b, None);
            return true;
        }
    }
    loop {
        cost.observe(cfg, a, b, Some(false));
        let x = a.step(cfg, axes[1], j, log);
        let first = a.decide(t, j, cfg);
        if !cfg.paired() || (cfg.policy == Policy::Early && first.is_some()) {
            cost.observe(cfg, a, b, None);
            if let Some(v) = first {
                return v;
            }
            continue;
        }
        cost.observe(cfg, a, b, Some(true));
        let y = b.step(cfg, axes[0], i, log);
        cost.observe(cfg, a, b, None);
        let other = b.decide(s, i, cfg);
        if let Some(v) = first.or(other) {
            return v;
        }
        if cfg.meet() && (a.update(y) || b.update(x)) {
            assert!(a.overlap(b));
            log.meetings += 1;
            return true;
        }
    }
}

pub(super) fn compare(graph: &Graph, mode: Mode, policy: Policy, axes: &[Axis; 2]) {
    let cfg = Config {
        graph,
        policy,
        joint: std::env::args().nth(2).as_deref() == Some("joint"),
    };
    let d = usize::from(policy == Policy::Reverse);
    let axes = [&axes[d], &axes[1 - d]];
    let m = axes[0].keys.len();
    let n = axes[1].keys.len();
    let fixed = 2 * (m + n);
    let mut peak = [fixed; WIDTH];
    let mut columns: Vec<_> = axes[1]
        .keys
        .iter()
        .map(|&t| Probe::new(1 - d, mode, t))
        .collect();
    let mut log = Totals::default();
    let mut mass = 0u128;
    for (i, &s) in axes[0].keys.iter().enumerate() {
        let mut row = Probe::new(d, mode, s);
        for j in 0..n {
            let mut idle = [fixed; WIDTH];
            for (k, r) in columns.iter().enumerate() {
                if j != k {
                    let p = prices(r, &cfg, false, false);
                    for h in 0..WIDTH {
                        idle[h] += p[h];
                    }
                }
            }
            let (b, was) = (&mut columns[j], log.events);
            let mut cost = Monitor {
                peak: &mut peak,
                idle,
            };
            if pivot(&cfg, axes, &mut row, b, &mut log, &mut cost) {
                mass += axes[0].weights[i] * axes[1].weights[j];
            }
            log.reused += usize::from(was == log.events);
            if b.credited {
                assert_eq!(was, log.events);
            }
            row.expire(j);
            b.expire(i);
            b.credited |=
                b.tape.active && (b.tape.exhausted() || b.tape.support.len() == m - i - 1);
        }
    }
    print!(
        "{mode:?} {policy:?} {mass} {} {} {} {} {} {} {} {}",
        log.events[0],
        log.events[1],
        log.meetings,
        log.reused,
        log.new_min,
        log.decreases,
        log.late_root,
        log.unknown
    );
    for p in peak {
        print!(" {p}");
    }
    println!();
}
