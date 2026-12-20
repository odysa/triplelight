//! Ordered factorization of the join (c,p,x), (c,p,y), path(x,y).
//! Each center contributes a square of demands and exactly one tape
//! record. An old trie prefix certifies that its ENTIRE square is
//! already in the global demand table, even when no center ends there.
use super::{Crj, Pair, Record, Space, Table, TermId, UNBOUND, Verdict, index::END};
use std::time::Instant;

const WIDTH: usize = 8;

struct Prefix {
    term: TermId,
    parent: u32,
    depth: u32,
    mask: u64,
}

impl Record for Prefix {
    type Key = (u32, TermId);
    fn key(&self) -> Self::Key {
        (self.parent, self.term)
    }
}

/// A center delta and an ordinal are unsigned varints. Wrapping makes
/// even a nonmonotone input lossless. The bytes never leave the batch.
#[derive(Default)]
struct Tape {
    bytes: Vec<u8>,
    last: u64,
    centers: usize,
}

impl Tape {
    fn push(&mut self, center: TermId, ordinal: u32, space: &mut Space<'_>) -> Option<()> {
        // At most ten bytes for the center and five for the ordinal.
        let needed = self.bytes.len().checked_add(15)?;
        if needed > self.bytes.capacity() {
            space.grow(&mut self.bytes, needed.checked_next_power_of_two()?)?;
        }
        for mut value in [center.0.wrapping_sub(self.last), u64::from(ordinal)] {
            while value >= 128 {
                self.bytes.push((value as u8) | 128);
                value >>= 7;
            }
            self.bytes.push(value as u8);
        }
        self.last = center.0;
        self.centers += 1;
        Some(())
    }

    fn entries(&self) -> impl Iterator<Item = (TermId, u32)> + '_ {
        let mut bytes = self.bytes.iter().copied();
        let mut center = 0u64;
        (0..self.centers).map(move |_| {
            let mut read = || {
                let mut value = 0;
                let mut shift = 0;
                loop {
                    let b = bytes.next().expect("complete center record");
                    value |= u64::from(b & 127) << shift;
                    if b < 128 {
                        return value;
                    }
                    shift += 7;
                }
            };
            center = center.wrapping_add(read());
            (TermId(center), read() as u32)
        })
    }
}

pub(in crate::path) struct Fan<'a, 'g> {
    join: &'a mut Crj<'g>,
    nodes: Table<Prefix>,
    tape: Tape,
    start: Option<Instant>,
    normal: bool,
    share: bool,
    rows: usize,
    skipped: usize,
}

impl<'g> Crj<'g> {
    pub(in crate::path) fn factor_fan(&mut self, normal: bool, share: bool) -> Fan<'_, 'g> {
        let start = self.meter.begin();
        Fan {
            join: self,
            nodes: Table::new(),
            tape: Tape::default(),
            start,
            normal,
            share,
            rows: 0,
            skipped: 0,
        }
    }
}

fn oriented(normal: bool, x: TermId, y: TermId) -> Pair {
    if normal { (x, y) } else { (y, x) }
}

impl Fan<'_, '_> {
    pub(in crate::path) fn append(&mut self, center: TermId, values: &[TermId]) -> Option<()> {
        if values.is_empty() || values.contains(&UNBOUND) {
            return None;
        }
        self.rows = self
            .rows
            .checked_add(values.len().checked_mul(values.len())?)?;
        let mut prefix = 0;
        let mut parent = END;
        for (i, &term) in values.iter().enumerate() {
            if i.is_multiple_of(4096) {
                self.join.check()
            }
            let node = Prefix {
                term,
                parent,
                depth: u32::try_from(i + 1).ok()?,
                mask: 0,
            };
            let (id, fresh) = self.nodes.intern(node, &mut self.join.space)?;
            if self.share && !fresh {
                prefix = i + 1
            }
            parent = id;
        }
        self.tape.push(center, parent, &mut self.join.space)?;
        self.skipped += prefix * prefix;
        if prefix == values.len() {
            return Some(());
        }
        // Skip only old cells and keep the order of every first occurrence.
        // Extending the trie one row/column at a time would change that order.
        for (i, &x) in values.iter().enumerate() {
            let start = if i < prefix { prefix } else { 0 };
            for (j, &y) in values[start..].iter().enumerate() {
                if j.is_multiple_of(4096) {
                    self.join.check()
                }
                let pair = oriented(self.normal, x, y);
                if self.join.mode.staged() {
                    self.join
                        .verdicts
                        .intern(Verdict { pair, yes: None }, &mut self.join.space)?;
                } else {
                    self.join.test(pair.0, pair.1)?;
                }
            }
        }
        Some(())
    }

    fn accepted(&self, x: TermId, y: TermId) -> Option<bool> {
        let table = &self.join.verdicts;
        table.answer(table.find(oriented(self.normal, x, y))?)
    }

    /// Parents precede children. Extending a width-k square requires
    /// exactly 2k+1 decisions. The fixed stride preserves the old bits.
    fn paint(&mut self) -> Option<()> {
        for id in 0..self.nodes.len() as u32 {
            if id.is_multiple_of(4096) {
                self.join.check()
            }
            let node = self.nodes.get(id);
            let n = node.depth as usize;
            if n > WIDTH {
                continue;
            }
            let (x, mut parent) = (node.term, node.parent);
            let i = n - 1;
            let mut bits = if i == 0 {
                0
            } else {
                self.nodes.get(parent).mask
            };
            bits |= u64::from(self.accepted(x, x)?) << (i * WIDTH + i);
            for j in (0..i).rev() {
                let p = self.nodes.get(parent);
                bits |= u64::from(self.accepted(x, p.term)?) << (i * WIDTH + j);
                bits |= u64::from(self.accepted(p.term, x)?) << (j * WIDTH + i);
                parent = p.parent;
            }
            self.nodes.edit(id).mask = bits;
        }
        Some(())
    }

    /// Reuse the producer's already charged group storage, even when
    /// emitting a long tail. A partial output remains speculative.
    pub(in crate::path) fn finish(
        mut self,
        scratch: &mut Vec<TermId>,
        mut emit: impl FnMut(TermId, TermId, TermId),
    ) -> Option<usize> {
        self.join.meter.grouped(self.start);
        if self.join.mode.staged() {
            self.join.schedule()?;
        }
        let replay = self.join.meter.begin();
        self.paint()?;
        for (i, (center, id)) in self.tape.entries().enumerate() {
            if i.is_multiple_of(4096) {
                self.join.check()
            }
            let node = self.nodes.get(id);
            let mut mask = node.mask;
            let n = node.depth as usize;
            if n <= WIDTH && mask == 0 {
                continue;
            }
            if n > scratch.capacity() {
                return None;
            }
            scratch.clear();
            scratch.resize(n, UNBOUND);
            let mut cursor = id;
            for slot in scratch.iter_mut().rev() {
                let p = self.nodes.get(cursor);
                *slot = p.term;
                cursor = p.parent;
            }
            if n <= WIDTH {
                while mask != 0 {
                    let pos = mask.trailing_zeros() as usize;
                    mask &= mask - 1;
                    emit(center, scratch[pos / WIDTH], scratch[pos % WIDTH]);
                }
            } else {
                // No variable-size answer matrix is retained for wide fans.
                for &x in scratch.iter() {
                    for (j, &y) in scratch.iter().enumerate() {
                        if j.is_multiple_of(4096) {
                            self.join.check()
                        }
                        if self.accepted(x, y)? {
                            emit(center, x, y)
                        }
                    }
                }
            }
        }
        self.join.meter.fan([
            self.tape.centers,
            self.nodes.len(),
            self.tape.bytes.len(),
            self.skipped,
        ]);
        self.join.meter.replayed(replay);
        self.join.meter.filter_elapsed(self.start);
        Some(self.rows)
    }
}

#[cfg(test)]
mod tests;
