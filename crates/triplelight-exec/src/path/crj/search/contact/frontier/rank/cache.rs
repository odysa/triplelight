//! Lazy cancellation of local first-label hits and packed rank proofs.
//! A suppression bit means every active leaf of that class in this
//! interval has a reverse hit on this first label. It remains safe
//! after a rank assignment because installation requires every
//! unassigned leaf to have a local hit as well.
use super::{END, Maxima, Plan, Space, TermId};
use crate::path::crj::index::{Record, Table};
use std::fmt::Write;

#[derive(Clone, Copy)]
struct Rule {
    label: TermId,
    node: u32,
    hidden: u32,
}

impl Record for Rule {
    type Key = (TermId, u32);
    fn key(&self) -> Self::Key {
        (self.label, self.node)
    }
}

#[derive(Default)]
pub(super) struct Work {
    queries: u64,
    nodes: u64,
    probes: u64,
    local: u64,
    reuses: u64,
    fills: u64,
    bits: u64,
    cleared: u64,
    live: usize,
    high: usize,
    records: usize,
    bytes: u64,
    compactions: u64,
    limited_at: Option<u64>,
}

impl Work {
    pub(super) fn record(&self, out: &mut String) {
        if self.queries == 0 {
            return;
        }
        write!(
            out,
            r#","mask_queries":{},"mask_nodes":{},"mask_probes":{},"mask_local":{},"mask_reuses":{}"#,
            self.queries, self.nodes, self.probes, self.local, self.reuses,
        ).unwrap();
        write!(
            out,
            r#","mask_fills":{},"mask_bits":{},"mask_cleared":{},"mask_live":{},"mask_high":{}"#,
            self.fills, self.bits, self.cleared, self.live, self.high,
        )
        .unwrap();
        if let Some(ordinal) = self.limited_at {
            write!(out, r#","mask_limited_at":{ordinal}"#).unwrap();
        }
        write!(
            out,
            r#","mask_records":{},"mask_bytes":{},"mask_compactions":{},"mask_limited":{}"#,
            self.records,
            self.bytes,
            self.compactions,
            self.limited_at.is_some(),
        )
        .unwrap();
    }
}

pub(super) struct Memo {
    rules: Table<Rule>,
    plan: Plan,
    live: usize,
}

impl Memo {
    pub(super) fn new(plan: Plan) -> Self {
        Self {
            rules: Table::new(),
            plan,
            live: 0,
        }
    }

    /// The switching control waits for the first rank jump whose
    /// landing is itself skipped by local proofs. Until then the
    /// cheaper sparse successor has not observed any alternation.
    pub(super) fn active(&self, alternations: u64) -> bool {
        self.plan != Plan::Switch || alternations != 0
    }

    pub(super) fn bytes(&self) -> u64 {
        self.rules.bytes()
    }

    /// Owner bits are immutable within one epoch. Removing local
    /// proofs on epoch change does not undo any charged decision.
    pub(super) fn invalidate(&mut self, work: &mut Work, space: &mut Space<'_>) -> u64 {
        std::mem::replace(&mut self.rules, Table::new()).discard(space);
        self.live = 0;
        work.live = 0;
        work.records = 0;
        work.bytes = 0;
        work.bits - work.cleared
    }

    fn hidden(&self, key: (TermId, u32)) -> u32 {
        self.rules
            .find(key)
            .map_or(0, |id| self.rules.get(id).hidden)
    }

    /// Empty child masks become tombstones. Rebuild only after enough
    /// such removals can pay for a linear scan. The prior table remains
    /// valid if the replacement cannot be funded.
    fn compact(&mut self, space: &mut Space<'_>) -> Option<()> {
        let mut next = Table::new();
        for i in 0..self.rules.len() {
            if i.is_multiple_of(4096) {
                space.check();
            }
            let rule = *self.rules.get(i as u32);
            if rule.hidden != 0 && next.intern(rule, space).is_none() {
                next.discard(space);
                return None;
            }
        }
        std::mem::replace(&mut self.rules, next).discard(space);
        Some(())
    }

    fn learn(
        &mut self,
        rule: Rule,
        children_are_internal: bool,
        work: &mut Work,
        space: &mut Space<'_>,
    ) -> Option<()> {
        if self.rules.len() >= 16 && 2 * self.live <= self.rules.len() {
            self.compact(space)?;
            work.compactions += 1;
        }
        let (id, fresh) = self.rules.intern(rule, space)?;
        let entry = self.rules.edit(id);
        self.live += usize::from(fresh || entry.hidden == 0);
        entry.hidden |= rule.hidden;
        work.fills += 1;
        work.bits += u64::from(rule.hidden.count_ones());
        if (self.plan.adaptive_slots() || matches!(self.plan, Plan::Fold | Plan::Switch))
            && children_are_internal
        {
            // Descents inherit the new bits. Lift those bits from
            // the immediate child roots and retire empty entries.
            for node in [2 * rule.node, 2 * rule.node + 1] {
                let Some(i) = self.rules.find((rule.label, node)) else {
                    continue;
                };
                let child = self.rules.edit(i);
                let common = child.hidden & rule.hidden;
                if common != 0 {
                    child.hidden ^= common;
                    work.cleared += u64::from(common.count_ones());
                    self.live -= usize::from(child.hidden == 0);
                }
            }
        }
        work.high = work.high.max(self.live);
        Some(())
    }

    pub(super) fn first(
        &mut self,
        tree: &Maxima,
        (label, start, reached): (TermId, u32, u32),
        local: impl Fn(u32) -> bool,
        work: &mut Work,
        space: &mut Space<'_>,
    ) -> u32 {
        debug_assert!(reached < 1 << 31);
        work.queries += 1;
        let mut search = Search {
            tree,
            memo: self,
            label,
            start: start as usize,
            reached,
            local,
            work,
            space,
        };
        let result = search.scan(1, 0, tree.width(), 0);
        work.live = self.live;
        work.records = self.rules.len();
        work.bytes = self.bytes();
        match result {
            Outcome::Found(k) => k,
            _ => END,
        }
    }
}

struct Search<'a, 'b, F> {
    tree: &'a Maxima,
    memo: &'a mut Memo,
    label: TermId,
    start: usize,
    reached: u32,
    local: F,
    work: &'a mut Work,
    space: &'a mut Space<'b>,
}

enum Outcome {
    Found(u32),
    Pruned,
    Explored,
}

impl<F: Fn(u32) -> bool> Search<'_, '_, F> {
    fn scan(&mut self, node: usize, begin: usize, width: usize, inherited: u32) -> Outcome {
        if self.work.nodes.is_multiple_of(4096) {
            self.space.check();
        }
        self.work.nodes += 1;
        let exposed = self.tree.mask(node) & !self.reached;
        if exposed == 0 {
            return Outcome::Pruned;
        }
        let hidden = if width > 1 {
            inherited | self.memo.hidden((self.label, node as u32))
        } else {
            inherited
        };
        let missing = exposed & !hidden;
        if missing == 0 {
            self.work.reuses += 1;
            return Outcome::Pruned;
        }
        if width == 1 {
            self.work.probes += 1;
            if !(self.local)(begin as u32) {
                return Outcome::Found(begin as u32);
            }
            self.work.local += 1;
            return Outcome::Explored;
        }

        let half = width / 2;
        let left = if self.start < begin + half {
            self.scan(2 * node, begin, half, hidden)
        } else {
            Outcome::Pruned
        };
        if matches!(left, Outcome::Found(_)) {
            return left;
        }
        let right = self.scan(2 * node + 1, begin + half, half, hidden);
        if matches!(right, Outcome::Found(_)) {
            return right;
        }

        // A suffix failure says nothing about earlier positions.
        // In branch mode require evidence of a local hit in both
        // subtrees, so every stored key names a branching ancestor.
        let fork = matches!((left, right), (Outcome::Explored, Outcome::Explored));
        if self.start <= begin
            && self.work.limited_at.is_none()
            && (self.memo.plan != Plan::Branch || fork)
        {
            let rule = Rule {
                label: self.label,
                node: node as u32,
                hidden: missing,
            };
            if self
                .memo
                .learn(rule, half > 1, self.work, self.space)
                .is_none()
            {
                self.work.limited_at = Some(self.work.queries);
            }
        }
        Outcome::Explored
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::MemoryBudget;

    #[test]
    fn an_old_rule_cannot_hide_a_new_owner_of_the_same_bit() {
        let budget = MemoryBudget::new(4096);
        let mut space = Space::new(Some(&budget), 0, None).unwrap();
        let mut tree = Maxima::new(64, false, true, &space).unwrap();
        let mut memo = Memo::new(Plan::Reset);
        let mut work = Work::default();
        let mut slots = super::super::slots::Work::default();
        tree.lower(0, 1);
        for i in 1..63 {
            tree.lower(i, 2);
        }
        let local = |k| k == 0;
        let label = TermId(7);
        assert_eq!(
            memo.first(&tree, (label, 0, 2), local, &mut work, &mut space),
            63
        );
        assert!(work.live > 0);
        tree.lower(63, 32);
        assert!(tree.admit(32, Plan::Reset, &mut slots, &mut space, |_| false));
        assert_eq!(tree.bit(1), 0);
        assert_eq!(tree.bit(2), 1);
        assert!(memo.invalidate(&mut work, &mut space) > 0);
        assert_eq!(budget.used(), slots.bytes());
        assert_eq!(
            memo.first(&tree, (label, 0, 0), local, &mut work, &mut space),
            1
        );
    }

    #[test]
    fn only_local_suppressions_survive_ownership_and_retirement() {
        // A nonaligned suffix must not install a rule for its prefix.
        // Marking a high-rank leaf must not hide its unmarked sibling.
        let n = 67u32;
        for plan in [Plan::Cache, Plan::Branch, Plan::Fold] {
            for limit in [0, 512, 1 << 20] {
                let budget = MemoryBudget::new(limit);
                {
                    let mut space = Space::new(Some(&budget), 0, None).unwrap();
                    let mut tree = Maxima::new(n as usize, false, true, &space).unwrap();
                    let mut memo = Memo::new(plan);
                    let mut work = Work::default();
                    let mut labels = vec![END; n as usize];
                    let mut local = vec![0u32; n as usize];
                    for step in 0..2 * n {
                        let k = (step * 37) % n;
                        let rank = if step < n { (step % 43) + 1 } else { 0 };
                        labels[k as usize] = rank;
                        tree.lower(k, rank);
                        for f in 1..=3u32 {
                            for r in 0..=f {
                                local[((step * 31 + f * 11 + r * 17) % n) as usize] |= 1 << f;
                            }
                            let marked = |j: u32| local[j as usize] & (1 << f) != 0;
                            for mask in [0u32, 1, 0x7fff_ffff, 0x5555_5555, 0x2aaa_aaaa] {
                                for start in (0..n).rev().step_by(3) {
                                    let want = (start..n)
                                        .find(|&j| {
                                            let label = labels[j as usize];
                                            !marked(j)
                                                && (label > 31
                                                    || (label != 0
                                                        && mask & (1 << (label - 1)) == 0))
                                        })
                                        .unwrap_or(END);
                                    let got = memo.first(
                                        &tree,
                                        (TermId(u64::from(f)), start, mask),
                                        marked,
                                        &mut work,
                                        &mut space,
                                    );
                                    assert_eq!(got, want);
                                }
                            }
                        }
                        assert_eq!(memo.bytes(), budget.used());
                        assert!(space.peak() <= limit);
                    }
                    assert_eq!(work.limited_at.is_some(), limit < 1 << 20);
                    if limit == 512 {
                        assert!(work.fills > 0 && work.records > 0);
                    }
                    if plan == Plan::Fold {
                        assert!(work.high <= 6 * n as usize);
                    }
                }
                assert_eq!(budget.used(), 0);
            }
        }
    }

    #[test]
    fn historical_sentinel_and_current_rank_can_both_need_a_rule() {
        let mut space = Space::new(None, 0, None).unwrap();
        let mut tree = Maxima::new(4, false, true, &space).unwrap();
        for (k, rank) in [(1, 1), (2, 3), (3, 3)] {
            tree.lower(k, rank);
        }
        let mut memo = Memo::new(Plan::Fold);
        let mut work = Work::default();
        let count = 19;
        for label in 1..=count {
            let got = memo.first(
                &tree,
                (TermId(label), 0, 1),
                |j| j == 0,
                &mut work,
                &mut space,
            );
            assert_eq!(got, 2);
        }
        assert_eq!(work.live, count as usize);
        tree.lower(0, 2);
        for label in 1..=count {
            let got = memo.first(
                &tree,
                (TermId(label), 0, 5),
                |j| j == 0,
                &mut work,
                &mut space,
            );
            assert_eq!(got, END);
        }
        assert_eq!(work.live, 2 * count as usize);
        // The old high bit no longer means anything for the new
        // rank. An unmarked label must still see that position.
        assert_eq!(
            memo.first(
                &tree,
                (TermId(count + 1), 0, 5),
                |_| false,
                &mut work,
                &mut space
            ),
            0
        );
    }

    #[test]
    fn folded_root_replaces_child_masks_without_changing_other_labels() {
        let mut space = Space::new(None, 0, None).unwrap();
        let tree = Maxima::new(128, false, true, &space).unwrap();
        let mut memo = Memo::new(Plan::Fold);
        let mut work = Work::default();
        assert_eq!(
            memo.first(&tree, (TermId(1), 0, 0), |_| true, &mut work, &mut space),
            END
        );
        assert_eq!(work.live, 1);
        assert_eq!(work.bits - work.cleared, 1);
        assert!(work.compactions > 0);
        assert_eq!(
            memo.first(&tree, (TermId(2), 0, 0), |_| false, &mut work, &mut space),
            0
        );
        let before = work.nodes;
        assert_eq!(
            memo.first(
                &tree,
                (TermId(1), 5, 0),
                |_| panic!("root must still cover this suffix"),
                &mut work,
                &mut space
            ),
            END
        );
        assert_eq!(work.nodes, before + 1);
    }
}
