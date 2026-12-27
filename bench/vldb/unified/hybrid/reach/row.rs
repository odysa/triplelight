//! Merge the next owner with one pending alias per opened interval. Delay
//! opening an alias interval until the caller actually resumes the list.
use super::{heads::Heads, Budget, Failure, Key, Navigator, Order, Projection, Stats};
use std::{
    cmp::Reverse,
    collections::{BinaryHeap, HashSet},
};

mod gaps;
mod pause;
mod record;
pub(super) use pause::{Pause, Separate, Shared};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Pending {
    Head(u64),
    Alias(usize, usize, u64),
}

pub(super) struct Hit {
    pub(super) id: u64,
    pub(super) reached: Key,
    pub(super) continuation: Key,
}

type Tails = BinaryHeap<Reverse<(u64, u64, usize, usize)>>;

pub(super) struct Row<P> {
    heads: Heads,
    position: P,
    tails: Tails,
    marked: Marks,
}

// Avoid widening every suspended cursor. Only a row with both kinds
// of marks needs a separate set header. Its allocation is charged below.
enum Marks {
    All(HashSet<u64>),
    Counted(Counted),
}

enum Counted {
    Singles(usize),
    Mixed(Box<Mixed>),
}

struct Mixed {
    singles: usize,
    repeated: HashSet<u64>,
}

impl Marks {
    fn len(&self) -> usize {
        match self {
            Self::All(set) => set.len(),
            Self::Counted(Counted::Singles(n)) => *n,
            Self::Counted(Counted::Mixed(m)) => m.singles + m.repeated.len(),
        }
    }

    fn contains(&self, key: u64) -> bool {
        match self {
            Self::All(set) => set.contains(&key),
            Self::Counted(Counted::Singles(_)) => false,
            Self::Counted(Counted::Mixed(m)) => m.repeated.contains(&key),
        }
    }

    fn mixed(singles: usize, repeated: HashSet<u64>, stats: &mut Stats) -> Self {
        stats.learned.headers += 1;
        stats.learned.header_bytes += std::mem::size_of::<Mixed>() as u64;
        Self::Counted(Counted::Mixed(Box::new(Mixed { singles, repeated })))
    }

    fn insert(&mut self, key: u64, stats: &mut Stats) {
        match self {
            Self::All(set) => {
                set.insert(key);
            }
            Self::Counted(Counted::Singles(n)) => {
                *self = Self::mixed(*n, HashSet::from([key]), stats)
            }
            Self::Counted(Counted::Mixed(m)) => {
                m.repeated.insert(key);
            }
        }
    }

    fn single(&mut self, stats: &mut Stats) {
        stats.learned.unique += 1;
        match self {
            Self::All(set) if set.is_empty() => *self = Self::Counted(Counted::Singles(1)),
            Self::All(set) => *self = Self::mixed(1, std::mem::take(set), stats),
            Self::Counted(Counted::Singles(n)) => *n += 1,
            Self::Counted(Counted::Mixed(m)) => m.singles += 1,
        }
    }
}

impl<P: Pause> Row<P> {
    pub(super) fn cut(&self) -> Key {
        self.position.cut()
    }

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
            position: P::default(),
            tails: Tails::new(),
            marked: Marks::All(HashSet::new()),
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
    ) -> Result<Key, Failure> {
        let db = nav.db;
        let d = db.directory(order[2]).unwrap();
        let mask = &nav.masks[order[2] / 2];
        let (pending, next) = self.position.resume();
        if let Some(pending) = pending {
            let (span, head) = match pending {
                Pending::Head(head) => {
                    let slots = match &mut budget.memo {
                        Some(memo) => memo.span(nav, order[2], head, stats),
                        None => d.span(head, 0, None, &mut stats.work),
                    };
                    (slots, head)
                }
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
        Ok(next.or_else(|| self.heads.next(nav, order, budget, stats)))
    }

    fn smallest(&mut self, next: Key, budget: &mut Budget) -> Option<(u64, u64)> {
        if let Some(&Reverse((id, head, i, end))) = self.tails.peek() {
            if next.is_none_or(|x| id < x) {
                self.tails.pop();
                budget.used -= 1;
                self.position.alias(id, head, i + 1, end, next);
                return Some((id, head));
            }
        }
        let head = next?;
        self.position.head(head);
        Some((head, head))
    }

    pub(super) fn step<const J: bool>(
        &mut self,
        nav: &Navigator<J>,
        order: Order,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<Option<Hit>, Failure> {
        let gaps = nav.mode.gaps() && nav.db.core.terminals.is_none();
        if J && gaps {
            return Ok(self.joint_head(nav, order, budget, stats));
        }
        loop {
            let next = self.resume(nav, order, budget, stats)?;
            let Some((id, head)) = self.smallest(next, budget) else {
                budget.used -= self.marked.len();
                return Ok(None);
            };
            let (continuation, unique) = match &mut budget.memo {
                Some(memo) => memo.resolve(nav, order[0], id, head, stats),
                None => (nav.key(order[0], id, &mut stats.work), false),
            };
            if matches!(
                nav.mode,
                Projection::Marks | Projection::Stream | Projection::Gaps | Projection::Indexed
            ) {
                // A terminal that introduces no incoming class needs no
                // expansion. A new incoming leader always survives.
                if continuation.is_none() && id != head {
                    if gaps {
                        self.skip_dead(nav, order, id, stats);
                    }
                    stats.suppressed += 1;
                    continue;
                }
                if let Some(key) = continuation {
                    if unique {
                        // An active singleton cannot recur in this sorted row.
                        // Preserve its logical charge through release or end.
                        budget.add(1, stats)?;
                        self.marked.single(stats);
                    } else if self.marked.contains(key) {
                        if head != id {
                            stats.suppressed += 1;
                            continue;
                        }
                    } else {
                        budget.add(1, stats)?;
                        self.marked.insert(key, stats);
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
