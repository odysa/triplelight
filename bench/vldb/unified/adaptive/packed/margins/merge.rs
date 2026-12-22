//! Select the smallest head of each maximal nondecreasing stretch.
//! Only one offset per live stretch is cached. No position permutation.
use super::{guard, Work};
use crate::adaptive::packed::axis::{Occurrences, Slot};
use std::io;

const EMPTY: u16 = u16::MAX;

/// A cyclically split peer contributes a prefix at the start
/// of a run and a suffix at the end of the previous run. Every
/// intermediate peer is whole. Only those two joins can jump
/// over other accepted slots. Byte 255 cannot have a successor.
#[derive(Debug, Clone, Copy)]
struct Head {
    value: u64,
    slot: u8,
    literal: u8,
    last: u8,
    owner: u8,
    skips: [[u8; 2]; 2],
}

impl Head {
    fn new(at: usize, owner: usize, value: u64) -> Self {
        Self {
            value,
            slot: at as u8,
            literal: at as u8,
            last: at as u8,
            owner: owner as u8,
            skips: [[u8::MAX, 0]; 2],
        }
    }

    fn from_slot(slot: &Slot) -> Self {
        Self {
            literal: slot.literal,
            ..Self::new(slot.index, slot.owner, slot.value)
        }
    }

    fn append(&mut self, first: u8, last: u8, jump: bool) -> io::Result<()> {
        guard(self.last < first && first <= last)?;
        if jump {
            guard(self.last + 1 < first)?;
            let index = usize::from(self.skips[0][0] != u8::MAX);
            guard(self.skips[index][0] == u8::MAX)?;
            self.skips[index] = [self.last, first];
        }
        self.last = last;
        Ok(())
    }

    fn skip(&self) -> Option<usize> {
        self.skips
            .iter()
            .find_map(|&[a, b]| (a == self.slot).then_some(usize::from(b)))
    }
}

mod native;
pub(super) use native::Native;
mod planner;
pub(super) use planner::Planner;
pub(crate) use planner::RunOrder;

#[derive(PartialEq)]
pub(super) enum Advance {
    Retired,
    Literal,
    Copy,
}

#[derive(Default)]
pub(super) struct Merge {
    heads: Vec<Head>,
    tree: Vec<u16>,
    matches: u64,
    duels: u64,
    linear: usize,
    jumps: bool,
}

impl Merge {
    /// Publish only a completed run. The caller receives its
    /// inclusive physical span and count of explicit jumps.
    fn publish(&mut self, head: Head) -> (u64, u64) {
        let length = u64::from(head.last - head.slot) + 1;
        let jumps = head.skips.iter().filter(|s| s[0] != u8::MAX).count() as u64;
        self.jumps |= jumps > 0;
        self.heads.push(head);
        (length, jumps)
    }

    /// Adjacent ranges are contiguous in native order even across
    /// a fall in the carrier value when the owner has advanced.
    fn native(&mut self, head: Head) {
        if let Some(last) = self.heads.last_mut() {
            if usize::from(last.last) + 1 == usize::from(head.slot) {
                last.last = head.last;
                return;
            }
        }
        self.heads.push(head);
    }

    /// A split changes two adjacent end positions. A closure retires
    /// the head of the closing peer. Walk forward with one pending
    /// head so a shared endpoint can close and start a repair.
    fn rewrite(&mut self, path: &[[u8; 2]]) -> io::Result<(u64, u64, u64)> {
        let (mut count, mut span, mut jumps) = (0usize, 0u64, 0u64);
        guard(!self.heads.is_empty() && path.len() >= self.heads.len())?;
        let mut pending = self.heads[0];
        for (i, &[kind, pivot]) in path.iter().enumerate().take(self.heads.len()).skip(1) {
            let mut head = self.heads[i];
            if kind == 2 {
                pending.append(head.slot, head.last, true)?;
                jumps += 1;
                continue;
            }
            if kind == 1 {
                guard(head.slot < pivot && pivot <= head.last)?;
                pending.append(pivot, head.last, true)?;
                jumps += 1;
                head.last = pivot - 1;
            }
            span += u64::from(pending.last - pending.slot) + 1;
            self.heads[count] = pending;
            count += 1;
            pending = head;
        }
        span += u64::from(pending.last - pending.slot) + 1;
        self.heads[count] = pending;
        self.heads.truncate(count + 1);
        self.jumps = jumps > 0;
        Ok(((count + 1) as u64, span, jumps))
    }

    pub(super) fn start(&mut self, slot: &Slot, n: usize) {
        let at = slot.index;
        if let Some(last) = self.heads.last_mut() {
            last.last = (at - 1) as u8;
        }
        let mut head = Head::from_slot(slot);
        head.last = (n - 1) as u8;
        self.heads.push(head);
    }

    /// Internal nodes cache only a winning run number. A retired
    /// leaf has no key, even when an actual endpoint is u64::MAX.
    fn settle(&mut self, i: usize) {
        self.matches += 1;
        let left = self.tree[2 * i];
        let right = self.tree[2 * i + 1];
        self.tree[i] = if left == EMPTY {
            right
        } else if right == EMPTY {
            left
        } else {
            self.duels += 1;
            // Consecutive stretches preserve peer order, so a run index
            // also breaks equal keys in ascending peer order.
            let key = |j: u16| (self.heads[j as usize].value, j);
            if key(left) <= key(right) {
                left
            } else {
                right
            }
        };
    }

    /// The intersection with one nondecreasing stretch is contiguous.
    /// During validation extend its last slot or start a new head.
    pub(super) fn accept(&mut self, slot: &Slot, continuing: bool) -> io::Result<()> {
        let at = slot.index;
        if continuing {
            let last = self.heads.last_mut().unwrap();
            guard(usize::from(last.last) + 1 == at)?;
            last.last = at as u8;
        } else {
            self.heads.push(Head::from_slot(slot));
        }
        Ok(())
    }

    pub(super) fn prepare(&mut self, transpose: bool) -> usize {
        let r = self.heads.len();
        if !transpose || r == 0 {
            return r;
        }
        self.tree = vec![EMPTY; 2 * r];
        for i in 0..r {
            self.tree[r + i] = i as u16;
        }
        for i in (1..r).rev() {
            self.settle(i);
        }
        r
    }

    pub(super) fn memory(&self) -> usize {
        self.heads.capacity() * size_of::<Head>() + self.tree.capacity() * size_of::<u16>()
    }

    pub(super) fn counters(&self) -> (u64, u64) {
        (self.matches, self.duels)
    }

    /// In peer order concatenate. In opposite order take the winner.
    /// The callback counts owner ends up to the next selected slot.
    pub(super) fn next(
        &mut self,
        column: &Occurrences,
        advance: impl FnOnce(usize, Option<usize>, bool) -> (usize, usize),
        w: &mut Work,
    ) -> Option<(u64, usize, Advance)> {
        let transposed = !self.tree.is_empty();
        let r = self.heads.len();
        let j = if transposed {
            usize::from(self.tree[1])
        } else {
            self.linear
        };
        let head = self.heads.get_mut(j)?;
        let item = (head.value, usize::from(head.owner));
        let mut outcome = Advance::Retired;
        if head.slot < head.last {
            let skip = if self.jumps { head.skip() } else { None };
            let (next, ends) = advance(usize::from(head.slot), skip, self.jumps);
            debug_assert!(next > usize::from(head.slot) && next <= usize::from(head.last));
            head.owner += ends as u8;
            head.slot = next as u8;
            let Some(value) = column.refill(next, &mut head.literal, w) else {
                // The winner key (offset,run) did not change. Every
                // other head is untouched, so all cached winners stand.
                return Some((item.0, item.1, Advance::Copy));
            };
            head.value = value;
            outcome = Advance::Literal;
        } else if transposed {
            self.tree[r + j] = EMPTY;
        } else {
            self.linear += 1;
        }
        if transposed {
            let mut i = (r + j) / 2;
            while i > 0 {
                self.settle(i);
                i /= 2;
            }
        }
        Some((item.0, item.1, outcome))
    }

    pub(super) fn finish(
        mut self,
        column: &Occurrences,
        base: u64,
        out: &mut Vec<(u64, u64)>,
        w: &mut Work,
        usage: &mut super::Natural,
    ) -> io::Result<()> {
        let r = self.prepare(true);
        guard(r > 0)?;
        let mut emitted = 0u64;
        let mut copies = 0;
        while let Some((value, _, step)) = self.next(column, |i, _, _| (i + 1, 0), w) {
            copies += u64::from(step == Advance::Copy);
            let id = base + value;
            if let Some((_, mass)) = out.last_mut().filter(|p| p.0 == id) {
                *mass += 1;
            } else {
                out.push((id, 1));
            }
            emitted += 1;
        }
        let peak = self.memory() + column.link_bytes();
        usage.peak_bytes = usage.peak_bytes.max(peak as u64);
        usage.active_runs += r as u64;
        let refills = emitted - r as u64;
        usage.refills += refills;
        usage.copies += copies;
        if column.link_bytes() > 0 {
            usage.literal_reads += refills - copies;
            usage.cache_reads += refills - copies;
        }
        usage.keys += out.len() as u64;
        usage.matches += self.matches;
        usage.duels += self.duels;
        // One winner ID and one root index per output occurrence.
        // Charge both child indices per match and two keys per duel.
        usage.cache_reads += 10 * emitted + 4 * self.matches + 16 * self.duels;
        w.sorted += (emitted - copies) * u64::from(r > 1);
        w.buffered += emitted + 2 * r as u64 - 1;
        Ok(())
    }
}

#[test]
fn one_byte_literal_cursor_fits_the_existing_head() {
    assert_eq!(size_of::<Head>(), 16);
}
