//! Keep the rarer sign for the second traversal of the same immutable
//! groups. Absence carries no information on any other stream.
use super::{Record, Space, Table, TermId};

type Pair = (TermId, TermId);

struct Exception(Pair);

impl Record for Exception {
    type Key = Pair;
    fn key(&self) -> Pair {
        self.0
    }
}

pub(in crate::path::crj) struct Selection {
    rare: Table<Exception>,
    default: bool,
}

impl Selection {
    /// A pending decision aborts the entire speculation. The caller's
    /// demand table has already collapsed duplicate pairs.
    pub(in crate::path::crj) fn compile(
        n: usize,
        read: impl Fn(u32) -> Option<(Pair, bool)>,
        space: &mut Space<'_>,
    ) -> Option<Self> {
        let mut hits = 0;
        for i in 0..n as u32 {
            if i.is_multiple_of(4096) {
                space.check()
            }
            hits += usize::from(read(i)?.1);
        }
        let default = hits > n - hits;
        let mut rare = Table::new();
        if hits != 0 && hits != n {
            for i in 0..n as u32 {
                if i.is_multiple_of(4096) {
                    space.check()
                }
                let (pair, sign) = read(i)?;
                if sign != default {
                    rare.intern(Exception(pair), space)?;
                }
            }
        }
        Some(Self { rare, default })
    }

    /// The traversal state has been dropped. Private traces keep the
    /// original conservative charge until their last event is written.
    pub(in crate::path::crj) fn admit(
        &self,
        space: &mut Space<'_>,
        traced: bool,
    ) -> (bool, usize, u64) {
        let retained = self.rare.bytes();
        if !traced {
            space.keep(retained);
        }
        (self.default, self.rare.len(), retained)
    }

    pub(in crate::path::crj) fn visit(
        &self,
        group: &[TermId],
        space: &Space<'_>,
        mut emit: impl FnMut(TermId, TermId),
    ) {
        if !self.default && self.rare.len() == 0 {
            return;
        }
        for &x in group {
            for (j, &y) in group.iter().enumerate() {
                if j.is_multiple_of(4096) {
                    space.check()
                }
                if self.default != self.rare.find((x, y)).is_some() {
                    emit(x, y)
                }
            }
        }
    }
}
