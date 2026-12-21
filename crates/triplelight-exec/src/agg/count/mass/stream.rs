//! A root cursor jumps from one distinct key to the next. Scalar range
//! counts supply complete degrees even across physical frame boundaries.
use super::Work;
use crate::model::{Perm, TermId};
use crate::pattern::Slot;
use crate::storage::Snapshot;
use crate::{UNBOUND, storage_failure};

#[derive(Clone, Copy)]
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

    pub(super) fn roots(
        &self,
        graph: &(impl Snapshot + ?Sized),
        work: &mut Work,
        check: &dyn Fn(),
        mut visit: impl FnMut(TermId, u64, &mut Work),
    ) {
        let Some((perm, keys)) = self.interval() else {
            return;
        };
        let mut cursor = graph.probe(perm);
        let mut target = TermId(1);
        loop {
            check();
            work.seeks += 1;
            let Some(root) = cursor
                .seek(keys, target)
                .unwrap_or_else(|e| storage_failure(e))
            else {
                break;
            };
            if root < target || root == UNBOUND {
                storage_failure(std::io::Error::other("invalid root seek"))
            }
            let degree = if let Prefix::Binary(_, p) = self.prefix {
                work.counts += 1;
                cursor
                    .count(&[p, root])
                    .unwrap_or_else(|e| storage_failure(e))
            } else {
                1
            };
            if degree == 0 {
                storage_failure(std::io::Error::other("empty source after root seek"))
            }
            visit(root, degree, work);
            let Some(next) = root.0.checked_add(1) else {
                break;
            };
            target = TermId(next);
        }
    }
}
