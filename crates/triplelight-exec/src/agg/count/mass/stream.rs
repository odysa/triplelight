//! A root cursor jumps from one distinct key to the next. Scalar range
//! counts supply complete degrees even across physical frame boundaries.
use super::Work;
use crate::model::{Perm, TermId};
use crate::pattern::Slot;
use crate::storage::{Probe, Snapshot};
use crate::{UNBOUND, storage_failure};

#[derive(Clone, Copy, PartialEq, Eq)]
enum Prefix {
    Missing,
    Unary(Perm, [TermId; 2]),
    Binary(Perm, TermId),
}

#[derive(Clone, Copy)]
pub(super) struct Spoke {
    pub(super) group: u8,
    prefix: Prefix,
}

impl Spoke {
    pub(super) fn new(slots: [Slot; 3], key: usize, group: u8) -> Self {
        use Slot::{Const, Var};
        let prefix = match slots {
            [Var(_), Const(Some(p)), Const(Some(o))] => Prefix::Unary(Perm::Pos, [p, o]),
            [Const(Some(s)), Const(Some(p)), Var(_)] => Prefix::Unary(Perm::Spo, [s, p]),
            [Var(s), Const(Some(p)), Var(_)] => {
                Prefix::Binary(if s == key { Perm::Pso } else { Perm::Pos }, p)
            }
            _ => Prefix::Missing,
        };
        Self { prefix, group }
    }

    pub(super) fn can_repeat(self) -> bool {
        matches!(self.prefix, Prefix::Binary(..))
    }

    pub(super) fn unary(&self) -> Option<super::super::ordered::Tail> {
        match self.prefix {
            Prefix::Unary(perm, keys) => Some((perm, keys)),
            _ => None,
        }
    }

    pub(super) fn same_posting(self, other: Self) -> bool {
        self.can_repeat() && self.prefix == other.prefix
    }

    /// The union retains a single key per posting instead of a backend
    /// cursor for every optional spoke.
    pub(super) fn seek(
        &self,
        graph: &(impl Snapshot + ?Sized),
        target: TermId,
        work: &mut Work,
    ) -> Option<TermId> {
        let (perm, keys) = self.interval().expect("resolved posting");
        work.seeks += 1;
        let key = graph
            .seek(perm, keys, target)
            .unwrap_or_else(|e| storage_failure(e))?;
        Some(checked(key, target))
    }

    fn interval(&self) -> Option<(Perm, &[TermId])> {
        match &self.prefix {
            Prefix::Missing => None,
            Prefix::Unary(perm, keys) => Some((*perm, keys)),
            Prefix::Binary(perm, pred) => Some((*perm, std::slice::from_ref(pred))),
        }
    }

    pub(super) fn total(&self, graph: &(impl Snapshot + ?Sized), work: &mut Work) -> u64 {
        let Some((perm, keys)) = self.interval() else {
            return 0;
        };
        work.counts += 1;
        graph
            .count(perm, keys)
            .unwrap_or_else(|e| storage_failure(e))
    }

    pub(super) fn degree(
        &self,
        graph: &(impl Snapshot + ?Sized),
        key: TermId,
        work: &mut Work,
    ) -> u64 {
        let count = match self.prefix {
            Prefix::Unary(perm, [a, b]) => graph.count(perm, &[a, b, key]),
            Prefix::Binary(perm, p) => graph.count(perm, &[p, key]),
            Prefix::Missing => return 0,
        };
        work.counts += 1;
        count.unwrap_or_else(|e| storage_failure(e))
    }

    /// One neighbor of an already bound endpoint. Both directions
    /// use a fixed predicate and the same active graph.
    pub(super) fn neighbor(
        self,
        graph: &(impl Snapshot + ?Sized),
        key: TermId,
        lower: TermId,
        reverse: bool,
        work: &mut Work,
    ) -> Option<TermId> {
        let Prefix::Binary(order, predicate) = self.prefix else {
            return None;
        };
        let perm = match (reverse, order) {
            (false, p) => p,
            (true, Perm::Pos) => Perm::Pso,
            (true, Perm::Pso) => Perm::Pos,
            _ => unreachable!("binary predicate prefix"),
        };
        work.seeks += 1;
        graph
            .seek(perm, &[predicate, key], lower)
            .unwrap_or_else(|e| storage_failure(e))
            .map(|id| checked(id, lower))
    }

    pub(super) fn roots<'a>(&'a self, graph: &'a (impl Snapshot + ?Sized)) -> Roots<'a> {
        let (perm, keys) = self.interval().expect("positive root source");
        Roots {
            cursor: graph.probe(perm),
            keys,
            target: Some(TermId(1)),
        }
    }
}

fn checked(key: TermId, target: TermId) -> TermId {
    if key < target || key == UNBOUND {
        storage_failure(std::io::Error::other("invalid root seek"))
    }
    key
}

/// A suspended source owns a cursor and a key, never a witness vector.
pub(super) struct Roots<'a> {
    cursor: Box<dyn Probe + 'a>,
    keys: &'a [TermId],
    target: Option<TermId>,
}

impl Roots<'_> {
    pub(super) fn next(&mut self, work: &mut Work, check: &dyn Fn()) -> Option<(TermId, u64)> {
        let root = self.seek(self.target?, work, check)?;
        Some((root, self.degree(root, work)))
    }

    /// Seek distinct increasing roots. A common target lets the two
    /// candidate streams skip intervals already known to be empty.
    pub(super) fn seek(
        &mut self,
        target: TermId,
        work: &mut Work,
        check: &dyn Fn(),
    ) -> Option<TermId> {
        let target = target.max(self.target?);
        check();
        work.seeks += 1;
        let root = self
            .cursor
            .seek(self.keys, target)
            .unwrap_or_else(|e| storage_failure(e))?;
        let root = checked(root, target);
        self.target = root.0.checked_add(1).map(TermId);
        Some(root)
    }

    /// Read a degree only if the selected schedule needs this key.
    pub(super) fn degree(&mut self, root: TermId, work: &mut Work) -> u64 {
        let degree = if let [p] = self.keys {
            work.counts += 1;
            self.cursor
                .count(&[*p, root])
                .unwrap_or_else(|e| storage_failure(e))
        } else {
            1
        };
        if degree == 0 {
            storage_failure(std::io::Error::other("empty source after root seek"))
        }
        degree
    }
}
