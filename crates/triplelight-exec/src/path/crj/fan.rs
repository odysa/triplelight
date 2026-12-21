//! Ordered factorization of the join (c,p,x), (c,p,y), path(x,y).
//! Each center contributes a square of demands and exactly one tape
//! record. An old trie prefix certifies that its ENTIRE square is
//! already in the global demand table, even when no center ends there.
mod selection;
use super::{Record, Space, Table, TermId, UNBOUND, index::END};
pub(super) use selection::Selection;

#[derive(Copy, Clone, PartialEq, Eq)]
pub(in crate::path) enum Plan {
    Bag,
    Prefix,
    Online,
}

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

    fn size(&self) -> (usize, usize) {
        (self.centers, self.bytes.len())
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

pub(super) struct Fan {
    nodes: Table<Prefix>,
    tape: Tape,
    plan: Plan,
    rows: usize,
    skipped: usize,
    streamed: usize,
}

/// Exactly one center. A square borrows its just-interned prefix path
/// during the visit, so no other center can replace its frontier.
pub(super) struct Square<'a> {
    nodes: &'a mut Table<Prefix>,
    path: [u32; WIDTH],
    prefix: usize,
    values: &'a [TermId],
}

fn emit_mask(
    center: TermId,
    values: &[TermId],
    mut mask: u64,
    emit: &mut impl FnMut(TermId, TermId, TermId),
) {
    while mask != 0 {
        let pos = mask.trailing_zeros() as usize;
        mask &= mask - 1;
        emit(center, values[pos / WIDTH], values[pos % WIDTH]);
    }
}

impl Fan {
    pub(super) fn new(plan: Plan) -> Self {
        Self {
            nodes: Table::new(),
            tape: Tape::default(),
            plan,
            rows: 0,
            skipped: 0,
            streamed: 0,
        }
    }

    /// A second PSO scan supplies every center. No tape was allocated.
    pub(super) fn retire(self, space: &mut Space<'_>) -> (usize, [usize; 4]) {
        let stats = self.summary();
        assert_eq!(self.tape.size(), (0, 0));
        self.nodes.discard(space);
        stats
    }

    pub(super) fn summary(&self) -> (usize, [usize; 4]) {
        let (recorded, bytes) = self.tape.size();
        (
            self.rows,
            [
                self.streamed + recorded,
                self.nodes.len(),
                bytes,
                self.skipped,
            ],
        )
    }

    pub(super) fn insert<'a>(
        &'a mut self,
        center: TermId,
        values: &'a [TermId],
        space: &mut Space<'_>,
    ) -> Option<Square<'a>> {
        let mut path = [END; WIDTH];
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
                space.check()
            }
            let node = Prefix {
                term,
                parent,
                depth: u32::try_from(i + 1).ok()?,
                mask: 0,
            };
            let (id, fresh) = self.nodes.intern(node, space)?;
            if self.plan != Plan::Bag && !fresh {
                prefix = i + 1
            }
            parent = id;
            if let Some(slot) = path.get_mut(i) {
                *slot = id;
            }
        }
        self.skipped += prefix * prefix;
        if self.plan == Plan::Online {
            self.streamed += 1;
        } else {
            self.tape.push(center, parent, space)?;
        }
        Some(Square {
            nodes: &mut self.nodes,
            path,
            prefix,
            values,
        })
    }
}

impl Square<'_> {
    pub(super) fn defer(
        self,
        mut register: impl FnMut(TermId, TermId) -> Option<()>,
    ) -> Option<()> {
        let Self { prefix, values, .. } = self;
        if prefix == values.len() {
            return Some(());
        }
        // Skip only old cells and keep the order of every first occurrence.
        // Extending the trie one row/column at a time would change that order.
        for (i, &x) in values.iter().enumerate() {
            let start = if i < prefix { prefix } else { 0 };
            for &y in &values[start..] {
                register(x, y)?;
            }
        }
        Some(())
    }

    /// A streaming scheduler already knows the verdict on return.
    /// Carry its bit directly to every newly completed leading square.
    /// The caller retains all speculative output until the last center.
    pub(super) fn stream(
        self,
        center: TermId,
        mut decide: impl FnMut(TermId, TermId, bool) -> Option<bool>,
        mut emit: impl FnMut(TermId, TermId, TermId),
    ) -> Option<()> {
        let Self {
            nodes,
            path,
            prefix,
            values,
        } = self;
        let saved = prefix.min(WIDTH);
        let mut bits = if saved == 0 {
            0
        } else {
            nodes.get(path[saved - 1]).mask
        };
        let wide = values.len() > WIDTH;
        if wide || prefix < values.len() {
            for (i, &x) in values.iter().enumerate() {
                let start = if !wide && i < prefix { prefix } else { 0 };
                for (j, &y) in values.iter().enumerate().skip(start) {
                    let old = i < prefix && j < prefix;
                    let yes = if old && i < WIDTH && j < WIDTH {
                        (bits >> (i * WIDTH + j)) & 1 != 0
                    } else {
                        decide(x, y, old)?
                    };
                    if yes {
                        if i < WIDTH && j < WIDTH {
                            bits |= 1 << (i * WIDTH + j)
                        }
                        if wide {
                            emit(center, x, y)
                        }
                    }
                }
            }
            for (i, &id) in path.iter().enumerate().take(values.len()).skip(saved) {
                let columns = 0x0101_0101_0101_0101u64 * ((1 << (i + 1)) - 1);
                let rows = u64::MAX >> ((WIDTH - 1 - i) * WIDTH);
                nodes.edit(id).mask = bits & columns & rows;
            }
        }
        if !wide {
            emit_mask(center, values, bits, &mut emit)
        }
        Some(())
    }
}
impl Fan {
    /// Parents precede children. Extending a width-k square requires
    /// exactly 2k+1 decisions. The fixed stride preserves the old bits.
    fn paint(
        &mut self,
        space: &Space<'_>,
        accepted: &impl Fn(TermId, TermId) -> Option<bool>,
    ) -> Option<()> {
        for id in 0..self.nodes.len() as u32 {
            if id.is_multiple_of(4096) {
                space.check()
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
            bits |= u64::from(accepted(x, x)?) << (i * WIDTH + i);
            for j in (0..i).rev() {
                let p = self.nodes.get(parent);
                bits |= u64::from(accepted(x, p.term)?) << (i * WIDTH + j);
                bits |= u64::from(accepted(p.term, x)?) << (j * WIDTH + i);
                parent = p.parent;
            }
            self.nodes.edit(id).mask = bits;
        }
        Some(())
    }

    /// Reuse the producer's already charged group storage, even when
    /// emitting a long tail. A partial output remains speculative.
    pub(super) fn replay(
        &mut self,
        space: &Space<'_>,
        scratch: &mut Vec<TermId>,
        accepted: impl Fn(TermId, TermId) -> Option<bool>,
        mut emit: impl FnMut(TermId, TermId, TermId),
    ) -> Option<()> {
        self.paint(space, &accepted)?;
        for (i, (center, id)) in self.tape.entries().enumerate() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let node = self.nodes.get(id);
            let mask = node.mask;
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
                emit_mask(center, scratch, mask, &mut emit)
            } else {
                // No variable-size answer matrix is retained for wide fans.
                for &x in scratch.iter() {
                    for (j, &y) in scratch.iter().enumerate() {
                        if j.is_multiple_of(4096) {
                            space.check()
                        }
                        if accepted(x, y)? {
                            emit(center, x, y)
                        }
                    }
                }
            }
        }
        Some(())
    }
}

#[cfg(test)]
mod tests;
