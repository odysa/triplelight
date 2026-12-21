// Compiled inside a module with the G10 row and cursor. Its two row
// expansion policies provide independent Marks and Stream peak estimates.
use super::{Demand, Endpoint, Graph, HashMap, HashSet, Mode, Policy, VecDeque};

type Bill = [usize; 4];

struct Axis {
    rank: HashMap<usize, usize>,
}

pub(super) struct Replay {
    mode: Mode,
    policy: Policy,
    cursors: [HashMap<usize, Cursor>; 2],
    goals: [Axis; 2],
    base: usize,
    live: Bill,
    pub peak: Bill,
    pub rejected: usize,
}

impl Replay {
    pub fn new(mode: Mode, policy: Policy, demand: &Demand) -> Self {
        let mut base = demand.diagonal.len();
        let goals = [&demand.right, &demand.left].map(|factor| {
            let mut rank = HashMap::new();
            for (&key, class) in &factor.groups {
                // One aggregate and one rank, one selection group, plus
                // the first term and a possible second (even if unpromoted).
                base += 3 + if demand.star { class.ids.len() } else { 1 };
                rank.insert(key, rank.len());
            }
            Axis { rank }
        });
        let setup = if demand.star {
            demand.left.nodes.len()
        } else {
            0
        };
        Self {
            mode,
            policy,
            cursors: Default::default(),
            goals,
            base,
            live: [base; 4],
            peak: [base + setup; 4],
            rejected: 0,
        }
    }

    fn replace(&mut self, before: Bill, after: Bill) {
        for j in 0..4 {
            self.live[j] = self.live[j] - before[j] + after[j];
            self.peak[j] = self.peak[j].max(self.live[j]);
        }
    }

    pub fn pivot(
        &mut self,
        g: &Graph,
        pair: [Endpoint; 2],
        state: &[HashMap<usize, super::Cursor>; 2],
        events: [usize; 2],
    ) {
        let reverse = self.policy == Policy::Reverse;
        for d in 0..2 {
            let root = pair[d].class;
            if !state[d].contains_key(&root) {
                continue;
            }
            let c = self.cursors[d]
                .entry(root)
                .or_insert_with(|| Cursor::new(d, self.mode, root));
            let old = c.records(false);
            c.start();
            let new = c.records(false);
            if reverse {
                // Each reverse class is isolated. G14b preserves the same
                // subsequence per class and keeps no other root live.
                self.live = [self.base; 4];
                self.replace([0; 4], new);
            } else {
                self.replace(old, new);
            }
        }
        for pos in 0..events[0].max(events[1]) {
            for d in 0..2 {
                if pos >= events[d] {
                    continue;
                }
                let root = pair[d].class;
                let c = self.cursors[d].get_mut(&root).unwrap();
                let old = c.records(false);
                let expose = c.records(true);
                let result = c.advance(g, &self.goals[d], 0, self.policy == Policy::Meeting);
                if let Some(x) = result {
                    let key = g.key(self.mode, 1 - d, x);
                    self.rejected += usize::from(!self.goals[d].rank.contains_key(&key));
                }
                let new = c.records(false);
                self.replace(old, expose);
                self.replace(expose, new);
            }
        }
        for d in 0..2 {
            let root = pair[d].class;
            if let Some(f) = state[d].get(&root) {
                let c = &self.cursors[d][&root];
                let key = pair[1 - d].class;
                let rank = self.goals[d].rank[&key];
                assert_eq!(c.exhausted(), f.exhausted());
                assert_eq!(
                    c.decide(key, rank) == Some(true),
                    f.first.contains_key(&key)
                );
            }
        }
    }

    pub fn retire(&mut self, source: Endpoint, demand: &Demand) {
        let class = &demand.left.groups[&source.class];
        if class.ids[class.selected - 1] == source.term {
            if let Some(c) = self.cursors[0].remove(&source.class) {
                self.replace(c.records(false), [0; 4]);
            }
        }
    }
}
