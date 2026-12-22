//! Store two distinct terms per class at most. Retain encounter order
//! without sorting or materializing any subset of the Cartesian product.
use super::super::{axis::Endpoint, guard::Horizon, Guard};
mod suffix;
use super::{Budget, Demand, Factor, Failure, Navigator, Schedule, Searches, Stats};

#[derive(Clone, Copy)]
struct Candidate {
    rank: usize,
    id: u64,
}

struct Group {
    first: usize,
    next: usize,
    both: bool,
}

#[derive(Default)]
pub(super) struct Picks {
    groups: Vec<Group>,
    terms: Vec<Candidate>,
}

impl Picks {
    pub(super) fn offer(
        &mut self,
        rank: usize,
        id: u64,
        star: bool,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<(), Failure> {
        let index = self.terms.len();
        if rank == self.groups.len() {
            budget.add(2, stats)?;
            stats.selection.push(
                &mut self.groups,
                Group {
                    first: index,
                    next: index,
                    both: false,
                },
            );
        } else {
            let group = &mut self.groups[rank];
            if !star || group.next != group.first || self.terms[group.first].id == id {
                return Ok(());
            }
            budget.add(1, stats)?;
            group.next = index;
        }
        stats
            .selection
            .push(&mut self.terms, Candidate { rank, id });
        Ok(())
    }

    fn first(&self, rank: usize) -> u64 {
        self.terms[self.groups[rank].first].id
    }

    fn promote(&mut self, rank: usize) -> bool {
        let group = &mut self.groups[rank];
        group.both = group.first != group.next;
        group.both
    }

    fn choices(&self) -> impl Iterator<Item = Candidate> + '_ {
        self.terms
            .iter()
            .copied()
            .filter(|c| self.groups[c.rank].both || self.first(c.rank) == c.id)
    }

    /// A retiring reverse-only cursor belongs to a class, not to one
    /// representative. Restrict the original row-major product to this
    /// class: for each source visit both selected targets in factor order.
    /// Grouping by target ID instead can move a later nonidentity request
    /// before a skipped identity and change the first pivot of the cursor.
    fn blocks(&self, by_class: bool) -> impl Iterator<Item = (Candidate, Option<Candidate>)> + '_ {
        self.choices().filter_map(move |c| {
            let group = &self.groups[c.rank];
            if by_class && self.first(c.rank) != c.id {
                return None;
            }
            let sibling = (by_class && group.both).then(|| self.terms[group.next]);
            Some((c, sibling))
        })
    }

    fn last(&self, item: Candidate) -> bool {
        let g = &self.groups[item.rank];
        !g.both || item.id == self.terms[g.next].id
    }
}

impl Candidate {
    fn endpoint(self, factor: &Factor) -> Endpoint<'_> {
        let mut result = factor.at(self.rank);
        result.literal = self.id;
        result
    }
}

pub(super) struct Product {
    left: Picks,
    right: Picks,
    star: bool,
}

impl Product {
    pub(super) fn plan(
        demand: &Demand,
        [mut left, mut right]: [Picks; 2],
        star: bool,
        stats: &mut Stats,
    ) -> Result<Self, Failure> {
        // Only sparse diagonal cells can lack an initial non-identity pair.
        for &[s, t] in demand.diagonal.keys() {
            let i = demand.left.rank(s);
            let j = demand.right.rank(t);
            if left.first(i) == right.first(j) && demand.due(s, t)? > 0 {
                stats.selection.collisions += 1;
                // A positive off-diagonal product supplies a second term.
                if !right.promote(j) {
                    assert!(left.promote(i));
                }
            }
        }
        stats.selection.left = left.choices().count();
        stats.selection.right = right.choices().count();
        Ok(Self { left, right, star })
    }

    fn pays(&self, source: Candidate, target: Candidate) -> bool {
        let a = self.left.first(source.rank);
        let b = self.right.first(target.rank);
        // Each first ID belongs to just one class on each shore. At a
        // collision only one side can be promoted and exactly one selected
        // nonidentity pair remains. Else the two first IDs pay together.
        (a, b) == (source.id, target.id) || (self.star && a == b)
    }

    pub(super) fn evaluate<const J: bool, const NARROW: bool>(
        &self,
        demand: &Demand,
        nav: &Navigator<J>,
        predicate: u64,
        schedule: Schedule,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<u128, Failure> {
        let mut total = stats.diagonal;
        let mut searches = Searches::<Horizon<NARROW>>::new(predicate, schedule);
        let fold = suffix::Fold::plan(self, demand, nav.guard, schedule, &mut stats.selection.fold);
        let reverse = nav.retire && schedule == Schedule::Reverse;
        let (outer, inner, axis) = if reverse {
            (&self.right, &self.left, &demand.right)
        } else {
            (&self.left, &self.right, &demand.left)
        };
        for (first, sibling) in outer.blocks(reverse) {
            // A promoted source may resume a closed cursor. Otherwise
            // only an actual forward event can enable suffix aggregation.
            let mut changed = fold.is_some() && self.left.first(first.rank) != first.id;
            for (i, y) in inner.choices().enumerate() {
                if changed {
                    if let Some(rest) = &fold {
                        let n = stats.selection.right - i;
                        if let Some(mass) =
                            rest.remaining(&searches, first, y, n, &mut stats.selection.fold)?
                        {
                            total = total.checked_add(mass).ok_or(Failure::Overflow)?;
                            break;
                        }
                    }
                    changed = false;
                }
                for x in std::iter::once(first).chain(sibling) {
                    let (s, t) = if reverse { (y, x) } else { (x, y) };
                    if self.star && s.id == t.id {
                        continue;
                    }
                    let left = s.endpoint(&demand.left);
                    let right = t.endpoint(&demand.right);
                    let due = if self.pays(s, t) {
                        stats.selection.cells += 1;
                        demand.due(left.key(), right.key())?
                    } else {
                        0
                    };
                    stats.class_pairs += 1;
                    let before = stats.events;
                    // Visits after payment still advance the shared clocks.
                    if searches.positive(nav, [left, right], budget, stats)? {
                        total = total.checked_add(due).ok_or(Failure::Overflow)?;
                    }
                    stats.reused += u64::from(before == stats.events);
                    changed = fold.is_some() && before[0] != stats.events[0];
                }
            }
            if nav.retire && (reverse || outer.last(first)) {
                searches.retire(axis.at(first.rank).key(), budget, stats);
            }
        }
        Ok(total)
    }
}
