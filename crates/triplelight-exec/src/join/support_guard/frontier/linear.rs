//! Append-only linear hashing. Every admitted non-anchor ID owns
//! one FIFO word, one chain link and one bucket head. Splits rebuild
//! links in place while the order and location of IDs stay fixed.
use super::{FIRST, TIERS};
use crate::limits::component::{Attempt, Step};
use crate::{ComponentOutcome as Stop, MemoryBudget, Reservation, TermId};
use std::num::NonZeroU32;

type Link = Option<NonZeroU32>;

/// An entry's head belongs to the bucket numbered by this entry's
/// ordinal. Its next link belongs to the bucket selected by its ID.
/// These two roles can coincide, including during a split.
struct Entry {
    id: TermId,
    head: Link,
    next: Link,
}

impl Entry {
    fn new(id: TermId) -> Self {
        Self {
            id,
            head: None,
            next: None,
        }
    }

    fn head(&self) -> Link {
        self.head
    }

    fn entries_from_here(&self) -> (TermId, Link) {
        (self.id, self.next)
    }

    fn replace_head(&mut self, index: Option<usize>) -> Link {
        // The component allowance caps indices below 2^20.
        let head = index.and_then(|i| NonZeroU32::new((i + 1) as u32));
        std::mem::replace(&mut self.head, head)
    }
}

struct Segment<'a> {
    start: usize,
    entries: Vec<Entry>,
    _charge: Reservation<'a>,
}

impl<'a> Segment<'a> {
    fn reserve(
        start: usize,
        wanted: usize,
        meter: &mut Attempt<'_>,
        budget: &'a MemoryBudget,
    ) -> Result<(Self, usize), Stop> {
        let width = size_of::<Entry>() as u64;
        let n = (budget.available() / width).clamp(1, wanted as u64) as usize;
        let bytes = width * n as u64;
        let grant = budget.try_charge(bytes).map_err(|_| Stop::Workspace)?;
        let mut entries = Vec::new();
        entries.try_reserve_exact(n).map_err(|_| Stop::Workspace)?;
        if entries.capacity() != n {
            return Err(Stop::Workspace);
        }
        meter.allocated(bytes);
        Ok((
            Self {
                start,
                entries,
                _charge: grant,
            },
            start + n,
        ))
    }

    fn resident_len(&self) -> usize {
        self.entries.len()
    }

    fn retained_id(&self, offset: usize) -> TermId {
        self.entries[offset].entries_from_here().0
    }

    fn resident(&self, i: usize) -> &Entry {
        &self.entries[i - self.start]
    }

    fn resident_mut(&mut self, i: usize) -> &mut Entry {
        &mut self.entries[i - self.start]
    }

    fn append(&mut self, id: TermId) {
        debug_assert!(self.entries.len() < self.entries.capacity());
        self.entries.push(Entry::new(id));
    }
}

/// For t buckets with B ≤ t < 2B, the first t−B old buckets have
/// already been split on one additional bit. Use high bits of the
/// multiplicative mix first to separate consecutive term IDs.
fn bucket(id: TermId, t: usize) -> usize {
    let hash = id.0.wrapping_mul(0x9e37_79b9_7f4a_7c15).reverse_bits() as usize;
    let width = t.next_power_of_two();
    let candidate = hash & (width - 1);
    if candidate < t {
        candidate
    } else {
        candidate - width / 2
    }
}

pub(super) struct Table<'a> {
    parts: [Option<Segment<'a>>; TIERS],
    used: usize,
    capacity: usize,
    len: usize,
    read: usize,
}

impl<'a> Table<'a> {
    pub(super) fn new() -> Self {
        Self {
            parts: [const { None }; TIERS],
            used: 0,
            capacity: 0,
            len: 0,
            read: 0,
        }
    }

    fn segment(&self, i: usize) -> usize {
        // External grants can clip any growth step. Do not assume
        // powers of two or rely on a mutable relocation directory.
        self.parts[..self.used].partition_point(|p| p.as_ref().expect("installed").start <= i) - 1
    }

    fn entry(&self, i: usize) -> &Entry {
        self.parts[self.segment(i)]
            .as_ref()
            .expect("installed")
            .resident(i)
    }

    fn entry_mut(&mut self, i: usize) -> &mut Entry {
        let part = self.segment(i);
        self.parts[part]
            .as_mut()
            .expect("installed")
            .resident_mut(i)
    }

    fn contains(
        &self,
        id: TermId,
        meter: &mut Attempt<'_>,
        check: &dyn Fn(),
    ) -> Result<bool, Stop> {
        if self.len == 0 {
            return Ok(false);
        }
        check();
        meter.step(Step::Slot)?;
        let mut head = self.entry(bucket(id, self.len)).head();
        while let Some(link) = head {
            check();
            meter.step(Step::Candidate)?;
            let (key, next) = self.entry(link.get() as usize - 1).entries_from_here();
            if key == id {
                return Ok(true);
            }
            head = next;
        }
        Ok(false)
    }

    fn prepend(&mut self, slot: usize, index: usize) {
        let next = self.entry_mut(slot).replace_head(Some(index));
        self.entry_mut(index).next = next;
    }

    fn split(
        &mut self,
        added: usize,
        meter: &mut Attempt<'_>,
        check: &dyn Fn(),
    ) -> Result<(), Stop> {
        check();
        meter.step(Step::Slot)?;
        let old = added - (1usize << added.ilog2());
        let mut head = self.entry_mut(old).replace_head(None);
        while let Some(link) = head {
            check();
            meter.step(Step::Relink)?;
            let index = link.get() as usize - 1;
            let (key, next) = self.entry(index).entries_from_here();
            let target = bucket(key, self.len);
            debug_assert!(target == old || target == added);
            if target == added {
                meter.migrated();
            }
            self.prepend(target, index);
            head = next;
        }
        Ok(())
    }

    pub(super) fn discover(
        &mut self,
        id: TermId,
        meter: &mut Attempt<'_>,
        budget: &'a MemoryBudget,
        check: &dyn Fn(),
    ) -> Result<(), Stop> {
        if self.contains(id, meter, check)? {
            return Ok(());
        }
        let left = meter.vertex_limit() - 1 - self.len;
        if left == 0 {
            return Err(Stop::VertexLimit);
        }
        if self.len == self.capacity {
            if self.used == TIERS {
                return Err(Stop::Workspace);
            }
            let wanted = left.min(if self.len == 0 { FIRST } else { self.len });
            let (segment, end) = Segment::reserve(self.len, wanted, meter, budget)?;
            self.capacity = end;
            self.parts[self.used] = Some(segment);
            self.used += 1;
        }
        check();
        meter.step(Step::Slot)?;
        let added = self.len;
        self.parts[self.used - 1]
            .as_mut()
            .expect("reserved")
            .append(id);
        self.len += 1;
        if added != 0 {
            self.split(added, meter, check)?;
        }
        self.prepend(bucket(id, self.len), added);
        meter.add_vertex()
    }

    pub(super) fn resident_len(&self, part: usize) -> Option<usize> {
        self.parts[..self.used]
            .get(part)?
            .as_ref()
            .map(Segment::resident_len)
    }

    pub(super) fn resident(&self, part: usize, offset: usize) -> TermId {
        self.parts[part]
            .as_ref()
            .expect("retained segment")
            .retained_id(offset)
    }

    pub(super) fn pop(&mut self) -> Option<TermId> {
        if self.read == self.len {
            return None;
        }
        let (id, _) = self.entry(self.read).entries_from_here();
        self.read += 1;
        Some(id)
    }
}

#[cfg(test)]
mod tests;
