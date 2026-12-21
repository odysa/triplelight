//! Merge the next owner with one pending alias per opened interval. Delay
//! opening an alias interval until the caller actually resumes the list.
use super::{heads::Heads, Budget, Failure, Key, Navigator, Order, Projection, Stats};
use std::{
    cmp::Reverse,
    collections::{BinaryHeap, HashSet},
};

enum Pending {
    Head(u64),
    Alias(usize, usize, u64),
}

pub(super) struct Hit {
    pub(super) id: u64,
    pub(super) reached: Key,
    pub(super) continuation: Key,
}

type Tails = BinaryHeap<Reverse<(u64, u64, usize, usize)>>;

pub(super) struct Row {
    heads: Heads,
    next: Key,
    pending: Option<Pending>,
    tails: Tails,
    marked: HashSet<u64>,
}

impl Row {
    pub(super) fn open<const J: bool>(
        nav: &Navigator<J>,
        order: Order,
        root: Key,
        p: u64,
        stats: &mut Stats,
    ) -> Self {
        let prefix = root.map(|id| {
            let owner = if nav.mode == Projection::Raw {
                nav.db
                    .directory(order[0])
                    .unwrap()
                    .representative(id, &mut stats.work)
            } else {
                id
            };
            [owner, p]
        });
        Self {
            heads: Heads::open(nav, order, prefix, stats),
            next: None,
            pending: None,
            tails: Tails::new(),
            marked: HashSet::new(),
        }
    }

    /// An in-progress list inherits the queue record removed on open.
    pub(super) fn records(&self) -> usize {
        1 + self.tails.len() + self.marked.len()
    }

    fn resume<const J: bool>(
        &mut self,
        nav: &Navigator<J>,
        order: Order,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<(), Failure> {
        let db = nav.db;
        let d = db.directory(order[2]).unwrap();
        let mask = &nav.masks[order[2] / 2];
        if let Some(pending) = self.pending.take() {
            let (span, head) = match pending {
                Pending::Head(head) => (d.span(head, 0, None, &mut stats.work), head),
                Pending::Alias(i, end, head) => (i..end, head),
            };
            let end = span.end;
            if let Some(i) = mask.first(span, &mut stats.work) {
                budget.add(1, stats)?;
                let id = d.member(i, &mut stats.work);
                stats.alias_reads += 1;
                self.tails.push(Reverse((id, head, i, end)));
                stats.work.buffered += 1;
            }
        }
        if self.next.is_none() {
            self.next = self.heads.next(nav, order, stats);
        }
        Ok(())
    }

    fn smallest(&mut self, budget: &mut Budget) -> Option<(u64, u64)> {
        if let Some(&Reverse((id, head, i, end))) = self.tails.peek() {
            if self.next.is_none_or(|x| id < x) {
                self.tails.pop();
                budget.used -= 1;
                if i + 1 < end {
                    self.pending = Some(Pending::Alias(i + 1, end, head));
                }
                return Some((id, head));
            }
        }
        let head = self.next.take()?;
        self.pending = Some(Pending::Head(head));
        Some((head, head))
    }

    pub(super) fn step<const J: bool>(
        &mut self,
        nav: &Navigator<J>,
        order: Order,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<Option<Hit>, Failure> {
        loop {
            self.resume(nav, order, budget, stats)?;
            let Some((id, head)) = self.smallest(budget) else {
                budget.used -= self.marked.len();
                return Ok(None);
            };
            let continuation = nav.key(order[0], id, &mut stats.work);
            if matches!(nav.mode, Projection::Marks | Projection::Stream) {
                // A terminal that introduces no incoming class needs no
                // expansion. A new incoming leader always survives.
                if continuation.is_none() && id != head {
                    stats.suppressed += 1;
                    continue;
                }
                if let Some(key) = continuation {
                    if self.marked.contains(&key) {
                        if head != id {
                            stats.suppressed += 1;
                            continue;
                        }
                    } else {
                        budget.add(1, stats)?;
                        self.marked.insert(key);
                    }
                }
            }
            let reached = Some(if nav.mode == Projection::Raw {
                id
            } else {
                head
            });
            return Ok(Some(Hit {
                id,
                reached,
                continuation,
            }));
        }
    }
}
