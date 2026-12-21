//! Reverse discovery incidence. A posting occurs at most once per
//! reverse arrival and is consumed once by a promotion. At least half
//! the columns must reach a label before it can fund a complement.
use super::{END, Layer, Maxima, Plan, Progress, Searches, Slot, Space, TermId, Work};
use crate::path::crj::index::{Record, Table};

struct Label {
    vertex: TermId,
    rank: u32,
    head: u32,
    count: u32,
    layer: u32,
}

impl Record for Label {
    type Key = TermId;
    fn key(&self) -> TermId {
        self.vertex
    }
}

struct Posting {
    k: u32,
    next: u32,
}

pub(super) struct Directory {
    labels: Table<Label>,
    waiting: Vec<Posting>,
    layers: Vec<Layer>,
    plan: Plan,
    n: usize,
    initial: usize,
}

fn reserve<T>(buf: &mut Vec<T>, space: &mut Space<'_>) -> Option<u32> {
    let index = u32::try_from(buf.len()).ok()?;
    if index == END {
        return None;
    }
    if buf.len() == buf.capacity() {
        let capacity = buf.len().checked_mul(2)?.max(4);
        space.grow(buf, capacity)?;
    }
    Some(index)
}

impl Directory {
    pub(super) fn new(plan: Plan, n: usize, initial: usize) -> Self {
        Self {
            labels: Table::new(),
            waiting: vec![],
            layers: vec![],
            plan,
            n,
            initial,
        }
    }

    pub(super) fn measure(&self, stats: &mut Work) {
        stats.labels = self.labels.len() as u64;
        stats.postings = self.waiting.len() as u64;
        stats.layers = self.layers.len() as u64;
        stats.bytes = self.labels.bytes()
            + (self.waiting.capacity() * size_of::<Posting>()
                + self.layers.capacity() * size_of::<Layer>()
                + self.layers.len() * Layer::charge(self.n)) as u64;
    }

    pub(super) fn rank(&self, vertex: TermId) -> Option<u32> {
        let rank = self.labels.get(self.labels.find(vertex)?).rank;
        (rank != 0).then_some(rank)
    }

    fn label(&mut self, vertex: TermId, space: &mut Space<'_>) -> Option<u32> {
        let (id, _) = self.labels.intern(
            Label {
                vertex,
                rank: 0,
                head: END,
                count: 0,
                layer: END,
            },
            space,
        )?;
        Some(id)
    }

    pub(super) fn seed(&mut self, vertex: TermId, rank: u32, space: &mut Space<'_>) -> Option<()> {
        let id = self.label(vertex, space)?;
        debug_assert_eq!(self.labels.get(id).rank, 0);
        self.labels.edit(id).rank = rank;
        Some(())
    }

    /// The scheduler supplies distinct discoveries, including after a
    /// column has a witness. Counts include all initially live columns,
    /// even ones retired later, so dropping a column never creates a
    /// false claim of universal coverage.
    pub(super) fn add(
        &mut self,
        (slot, vertex): (Option<u32>, TermId),
        unowned: bool,
        slots: &[Slot],
        walks: &Searches<'_>,
        space: &mut Space<'_>,
    ) -> Option<u32> {
        let id = self.label(vertex, space)?;
        let label = self.labels.edit(id);
        if unowned
            && label.rank == 0
            && let Some(k) = slot
        {
            let pointer = reserve(&mut self.waiting, space)?;
            self.waiting.push(Posting {
                k,
                next: label.head,
            });
            label.head = pointer;
        }
        label.count += 1;
        debug_assert!(label.count as usize <= self.initial);
        if label.layer != END {
            if let Some(k) = slot {
                self.layers[label.layer as usize].erase(k, space);
            }
        } else if (self.plan.packed() || matches!(self.plan, Plan::Dense | Plan::Runs))
            && label.count as usize == self.initial.div_ceil(2)
            && self.initial > 1
        {
            let index = reserve(&mut self.layers, space)?;
            space.input(Layer::charge(self.n) as u64)?;
            let mut layer = Layer::default();
            layer.prepare(self.n, space)?;
            for (i, slot) in slots.iter().enumerate() {
                if i.is_multiple_of(4096) {
                    space.check()
                }
                if walks.arrived(slot.cursor, vertex).is_some() {
                    layer.erase(i as u32, space);
                }
            }
            self.layers.push(layer);
            label.layer = index;
        }
        Some(label.rank)
    }

    pub(super) fn cover(&self, vertex: TermId, row: &mut Progress, stats: &mut Work) {
        if self.plan == Plan::Prefix || row.full {
            return;
        }
        let Some(id) = self.labels.find(vertex) else {
            return;
        };
        let label = self.labels.get(id);
        if label.count as usize == self.initial {
            row.full = true;
            stats.full += 1;
        } else if row.lock.is_none() && label.layer != END {
            row.lock = Some(label.layer as usize);
            stats.locks += 1;
        }
    }

    pub(super) fn missing(&self, index: usize, k: u32) -> Option<u32> {
        let offset = self.layers[index].advance(k);
        (offset != k).then_some(offset)
    }

    pub(super) fn assign(
        &mut self,
        vertex: TermId,
        rank: u32,
        tree: &mut Maxima,
        stats: &mut Work,
        space: &Space<'_>,
    ) -> Option<()> {
        let label = self.labels.edit(self.labels.find(vertex)?);
        if label.rank != 0 {
            return None;
        }
        label.rank = rank;
        let mut node = std::mem::replace(&mut label.head, END);
        let mut count = 0usize;
        while node != END {
            if count.is_multiple_of(4096) {
                space.check()
            }
            count += 1;
            let post = &self.waiting[node as usize];
            if tree.at(post.k) == END {
                tree.lower(post.k, rank);
                stats.assignments += 1;
            }
            node = post.next;
        }
        Some(())
    }
}
