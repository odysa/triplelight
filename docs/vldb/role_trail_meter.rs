// Replay the charged cursor of the pre-existing support oracle. A chronologically
// ordered vector adds one live word per retained positive literal, under either
// scan direction. Keep all byte and record totals aligned to the same event.
use super::{Demand, Endpoint, Graph, HashMap, HashSet, Mode, Policy, VecDeque};

type Bill = [usize; 4];
const N: usize = 20;
type Prices = [usize; N];

struct Axis {
    rank: HashMap<usize, usize>,
}

fn slots(n: usize) -> usize {
    match n {
        0 => 0,
        1..=3 => 3,
        _ => 7 * n.div_ceil(7).next_power_of_two(),
    }
}

fn vector(n: usize) -> usize {
    if n == 0 {
        0
    } else {
        n.max(4).next_power_of_two()
    }
}

impl Cursor {
    fn prices(&self, exposed: bool) -> Prices {
        let [_, _, plain, stream] = self.records(exposed);
        let literals = self.literals.len();
        let mut prices = [0; N];
        prices[..4].copy_from_slice(&[plain, stream, plain + literals, stream + literals]);
        let seen = self.seen.len();
        let direct = self.support.len();
        // One optional u64 continuation key, one u64 positive key, and in
        // the wide control a (class, generation) pair per reached target.
        for i in 0..4 {
            let base = 4 + 3 * i;
            let register = if i % 2 == 0 { direct } else { 0 };
            let history = if i >= 2 { literals } else { 0 };
            let capacity =
                16 * (slots(seen) + slots(register)) + 8 * (slots(literals) + vector(history));
            prices[base] = 16 * (seen + register) + 8 * (literals + history);
            prices[base + 1] = capacity;
            prices[base + 2] = capacity;
        }
        prices[19] = 1;
        prices
    }
}

pub(super) struct Replay {
    mode: Mode,
    policy: Policy,
    initial: Prices,
    cursors: [HashMap<usize, Cursor>; 2],
    goals: [Axis; 2],
    live: Prices,
    pub peak: Prices,
    pub rejected: usize,
}

impl Replay {
    pub fn new(mode: Mode, policy: Policy, demand: &Demand) -> Self {
        let mut base = demand.diagonal.len();
        let goals = [&demand.right, &demand.left].map(|factor| {
            let mut rank = HashMap::new();
            for (&key, class) in &factor.groups {
                base += 3 + if demand.star { class.ids.len() } else { 1 };
                rank.insert(key, rank.len());
            }
            Axis { rank }
        });
        let mut live = [0; N];
        live[..4].fill(base);
        let mut peak = live;
        if demand.star {
            peak[..4].fill(base + demand.left.nodes.len());
        }
        // Append Group(24) on first class, then Candidate(16) for each
        // saved literal. A second distinct candidate exists only on star.
        for factor in [&demand.left, &demand.right] {
            let mut lengths = [0; 2];
            for node in &factor.nodes {
                let first = factor.groups[&node.class]
                    .ids
                    .iter()
                    .position(|&x| x == node.term);
                let save = first == Some(0) || (demand.star && first == Some(1));
                for (k, needed, width) in [(0, first == Some(0), 24), (1, save, 16)] {
                    if needed {
                        let old = vector(lengths[k]);
                        lengths[k] += 1;
                        let new = vector(lengths[k]);
                        peak[16] += width;
                        if new != old {
                            peak[18] = peak[18].max(peak[17] + new * width);
                            peak[17] += (new - old) * width;
                        }
                    }
                }
            }
        }
        Self {
            mode,
            policy,
            initial: live,
            cursors: Default::default(),
            goals,
            live,
            peak,
            rejected: 0,
        }
    }

    fn replace(&mut self, before: Prices, after: Prices, old_buffer: usize) {
        for j in 0..N {
            self.live[j] = self.live[j] - before[j] + after[j];
            let extra = if j == 12 || j == 15 {
                8 * old_buffer
            } else {
                0
            };
            self.peak[j] = self.peak[j].max(self.live[j] + extra);
        }
    }

    pub fn pivot(
        &mut self,
        g: &Graph,
        pair: [Endpoint; 2],
        state: &[HashMap<usize, super::Cursor>; 2],
        events: [usize; 2],
    ) {
        for d in 0..2 {
            let root = pair[d].class;
            if !state[d].contains_key(&root) {
                continue;
            }
            if self.policy == Policy::Reverse {
                // The native sweep keeps only one reverse role at a time.
                // Its ordered calls are that role's row-major subsequence.
                self.live = self.initial;
                let c = self.cursors[d]
                    .entry(root)
                    .or_insert_with(|| Cursor::new(d, self.mode, root));
                c.start();
                let after = c.prices(false);
                self.replace([0; N], after, 0);
                continue;
            }
            if !self.cursors[d].contains_key(&root) {
                let mut c = Cursor::new(d, self.mode, root);
                c.start();
                self.replace([0; N], c.prices(false), 0);
                self.cursors[d].insert(root, c);
            }
        }
        for at in 0..events[0].max(events[1]) {
            for d in 0..2 {
                if at >= events[d] {
                    continue;
                }
                let c = self.cursors[d].get_mut(&pair[d].class).unwrap();
                let before = c.prices(false);
                let exposed = c.prices(true);
                let old = vector(c.literals.len());
                if let Some(x) = c.advance(g, &self.goals[d], 0, self.policy == Policy::Meeting) {
                    let owner = g.key(self.mode, 1 - d, x);
                    self.rejected += usize::from(!self.goals[d].rank.contains_key(&owner));
                }
                let replaced = if vector(c.literals.len()) > old {
                    old
                } else {
                    0
                };
                let after = c.prices(false);
                self.replace(before, exposed, 0);
                self.replace(exposed, after, replaced);
            }
        }
        for d in 0..2 {
            let root = pair[d].class;
            if let Some(f) = state[d].get(&root) {
                let c = &self.cursors[d][&root];
                let k = pair[1 - d].class;
                assert_eq!(c.exhausted(), f.exhausted());
                assert_eq!(c.literals.len(), f.labels.len());
                assert_eq!(c.seen.len(), f.seen.len());
                assert_eq!(
                    c.decide(k, self.goals[d].rank[&k]) == Some(true),
                    f.first.contains_key(&k)
                );
            }
        }
    }

    pub fn retire(&mut self, source: Endpoint, demand: &Demand) {
        let class = &demand.left.groups[&source.class];
        if source.term == class.ids[class.selected - 1] {
            if let Some(c) = self.cursors[0].remove(&source.class) {
                self.replace(c.prices(false), [0; N], 0);
            }
        }
    }
}
