//! A posting reached by two BFS roots always has the same ordinal in
//! the same oriented list. Index the list once, then each root keeps
//! a dense offset. Offsets survive growth, even when another root
//! extends the list while the first root is suspended.
use super::{END, Record, Space, Table, TermId, UNBOUND};

const COMPLETE: u32 = 1 << 31;

struct Prefix {
    vertex: TermId,
    base: u32,
    count: u32,
}

impl Record for Prefix {
    type Key = TermId;
    fn key(&self) -> TermId { self.vertex }
}

#[derive(Clone, Copy)]
struct Position {
    list: u32,
    next: u32,
}

const FRESH: Position = Position { list: END, next: 0 };

pub(super) struct Directory {
    lists: Table<Prefix>,
    positions: Vec<Position>,
    values: Vec<TermId>,
}

pub(super) enum Front {
    Missing,
    Stored(Option<TermId>),
}

impl Directory {
    pub(super) fn new() -> Self {
        Self { lists: Table::new(), positions: Vec::new(), values: Vec::new() }
    }

    /// First visit to a vertex binds the root to a stable list ordinal.
    /// A blocked visit may repeat without taking any step.
    pub(super) fn front(&mut self, root: u32, vertex: TermId, space: &mut Space<'_>) -> Option<Front> {
        let i = root as usize;
        if i >= self.positions.len() {
            let n = i.checked_add(1)?;
            if self.positions.capacity() < n {
                space.grow(&mut self.positions, n.checked_next_power_of_two()?.max(4))?;
            }
            while self.positions.len() < n {
                space.check();
                self.positions.resize(n.min(self.positions.len()+4096), FRESH);
            }
        }
        let at = &mut self.positions[i];
        if at.list == END {
            let prefix = Prefix { vertex, base: 0, count: 0 };
            at.list = self.lists.intern(prefix, space)?.0;
        }
        let span = self.lists.get(at.list);
        debug_assert_eq!(vertex, span.vertex);
        let length = span.count & !COMPLETE;
        debug_assert!(at.next <= length);
        Some(if at.next < length {
            Front::Stored(Some(self.values[(span.base + at.next) as usize]))
        } else if span.count & COMPLETE != 0 {
            Front::Stored(None)
        } else {
            Front::Missing
        })
    }

    /// Advance one cursor. A new value only extends its prefix when
    /// this cursor is at the high water mark. The terminator is one
    /// bit in the header, including on empty adjacency lists.
    pub(super) fn advance(&mut self, root: u32, value: Option<TermId>, space: &mut Space<'_>) -> Option<()> {
        let at = &mut self.positions[root as usize];
        let span = self.lists.edit(at.list);
        if let Some(y) = value {
            if at.next == span.count {
                span.append(&mut self.values, y, space)?;
            } else {
                debug_assert_eq!(y, self.values[(span.base + at.next) as usize]);
            }
            at.next += 1;
        } else {
            debug_assert_eq!(at.next, span.count & !COMPLETE);
            span.count |= COMPLETE;
            *at = FRESH;
        }
        Some(())
    }
}

impl Prefix {
    /// Capacity is the smallest power of two covering the prefix. At
    /// the arena tail expansion is in place. Otherwise relocate into
    /// the next contiguous region, retaining old space in the charge.
    fn append(&mut self, values: &mut Vec<TermId>, value: TermId, space: &mut Space<'_>) -> Option<()> {
        if self.count >= COMPLETE - 1 { return None }
        let n = self.count as usize;
        if n == 0 || n.is_power_of_two() {
            let start = self.base as usize;
            let tail = n != 0 && start + n == values.len();
            let base = if tail { start } else { values.len() };
            let end = base.checked_add(n.checked_mul(2)?.max(1))?;
            u32::try_from(end).ok()?;
            if end > values.capacity() {
                space.grow(values, end.checked_next_power_of_two()?.max(4))?;
            }
            if !tail {
                for offset in (0..n).step_by(4096) {
                    space.check();
                    values.extend_from_within(start + offset .. start + (offset + 4096).min(n));
                }
                self.base = base as u32;
            }
            while values.len() < end {
                space.check();
                values.resize(end.min(values.len()+4096), UNBOUND);
            }
        }
        values[self.base as usize + n] = value;
        self.count += 1;
        Some(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::MemoryBudget;

    #[test]
    fn suspended_readers_follow_the_list_through_relocation_and_rehash() {
        let budget = MemoryBudget::new(4 << 20);
        {
            let mut space = Space::new(Some(&budget), 0, None).unwrap();
            let mut a = Directory::new();
            let v = TermId(u64::MAX - 1);
            let neighbor = |i: u64| Some(TermId((1 << 46) + i));
            for i in 0..16_390 {
                let writer = u32::from(i >= 9);
                assert!(matches!(a.front(writer, v, &mut space), Some(Front::Missing)));
                // Interleave unrelated list appends across every boundary.
                let u = TermId(i + 1);
                assert!(matches!(a.front(2, u, &mut space), Some(Front::Missing)));
                a.advance(2, neighbor(i), &mut space).unwrap();
                assert!(matches!(a.front(2, u, &mut space), Some(Front::Missing)));
                a.advance(2, None, &mut space).unwrap();
                a.advance(writer, neighbor(i), &mut space).unwrap();
                if i == 8 {
                    for j in 0..9 {
                        assert!(matches!(a.front(1, v, &mut space), Some(Front::Stored(y)) if y==neighbor(j)));
                        a.advance(1, neighbor(j), &mut space).unwrap();
                    }
                }
            }
            assert!(matches!(a.front(1, v, &mut space), Some(Front::Missing)));
            a.advance(1, None, &mut space).unwrap();
            for j in 9..16_390 {
                assert!(matches!(a.front(0, v, &mut space), Some(Front::Stored(y)) if y==neighbor(j)));
                a.advance(0, neighbor(j), &mut space).unwrap();
            }
            assert!(matches!(a.front(0, v, &mut space), Some(Front::Stored(None))));
            a.advance(0, None, &mut space).unwrap();
            assert!(matches!(a.front(0, TermId(1), &mut space), Some(Front::Stored(y)) if y==neighbor(0)));
            assert!(budget.used() > 0 && budget.used() <= space.peak());
        }
        assert_eq!(budget.used(), 0);
    }

    #[test]
    fn empty_prefixes_need_no_values_and_a_late_refusal_releases_every_charge() {
        let budget = MemoryBudget::new(512);
        {
            let mut space = Space::new(Some(&budget), 0, None).unwrap();
            let mut a = Directory::new();
            assert!(matches!(a.front(0, TermId(5), &mut space), Some(Front::Missing)));
            a.advance(0, None, &mut space).unwrap();
            assert!(matches!(a.front(1, TermId(5), &mut space), Some(Front::Stored(None))));
            a.advance(1, None, &mut space).unwrap();
            assert_eq!(a.values.capacity(), 0);
            assert!(a.front(4096, TermId(2), &mut space).is_none());
        }
        assert_eq!(budget.used(), 0);
    }
}
