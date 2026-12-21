//! Sorted low bytes indexed by the high 56 bits of each subject ID.
//! Groups share adjacent ordinal boundaries without filling long gaps.
use super::{ABSENT, TermId, filled, reserve};

const OCCUPIED: u16 = 1 << 15;
// 127 pages hold at most 32,512 IDs. Even the exclusive end therefore
// fits below the occupancy bit. The final boundary needs no marker.
const GROUP: usize = 127;

#[derive(Clone, Copy)]
struct Group {
    base: u32,
    boundaries: [u16; GROUP + 1],
}

impl Group {
    const EMPTY: Self = Self {
        base: ABSENT,
        boundaries: [0; GROUP + 1],
    };

    fn append(&mut self, page: usize, rank: u32) -> Option<()> {
        if self.base == ABSENT {
            self.base = rank;
        }
        let offset = u16::try_from(rank.checked_sub(self.base)?).ok()?;
        if offset >= OCCUPIED - 1 {
            return None;
        }
        if self.boundaries[page] & OCCUPIED == 0 {
            self.boundaries[page] = OCCUPIED | offset;
        }
        self.boundaries[page + 1] = offset + 1;
        Some(())
    }

    fn range(&self, page: usize) -> Option<std::ops::Range<usize>> {
        let first = self.boundaries[page];
        if first & OCCUPIED == 0 {
            return None;
        }
        let absolute = |offset| self.base as usize + (offset & !OCCUPIED) as usize;
        Some(absolute(first)..absolute(self.boundaries[page + 1]))
    }
}

/// Same subject ordinal as the label column. A page contains at most
/// 256 strictly increasing bytes. Each group base is an absolute ordinal.
pub(super) struct Low {
    start: u64,
    pages: usize,
    groups: Vec<Group>,
    keys: Vec<u8>,
}

impl Low {
    pub(super) fn groups(span: usize) -> Option<usize> {
        Some(span.checked_mul(2)?.div_ceil(GROUP))
    }

    pub(super) fn bytes(groups: usize, n: usize) -> u64 {
        groups as u64 * size_of::<Group>() as u64 + n as u64
    }

    pub(super) fn allocate(
        base: u64,
        pages: usize,
        n: usize,
        check: &mut impl FnMut(),
    ) -> Option<Self> {
        Some(Self {
            start: base * 2,
            pages: pages.checked_mul(2)?,
            groups: filled(Self::groups(pages)?, Group::EMPTY, check)?,
            keys: reserve(n)?,
        })
    }

    fn page(&self, id: TermId) -> Option<(usize, usize)> {
        let half = usize::try_from((id.0 >> 8).checked_sub(self.start)?).ok()?;
        (half < self.pages).then_some((half / GROUP, half % GROUP))
    }

    pub(super) fn append(&mut self, id: TermId, rank: u32) -> Option<()> {
        let (i, page) = self.page(id)?;
        if self.keys.len() != rank as usize || self.keys.len() == self.keys.capacity() {
            return None;
        }
        self.groups.get_mut(i)?.append(page, rank)?;
        self.keys.push(id.0 as u8);
        Some(())
    }

    pub(super) fn rank(&self, id: TermId) -> Option<usize> {
        let (i, page) = self.page(id)?;
        let range = self.groups.get(i)?.range(page)?;
        let start = range.start;
        self.keys[range]
            .binary_search(&(id.0 as u8))
            .ok()
            .map(|offset| start + offset)
    }
}
