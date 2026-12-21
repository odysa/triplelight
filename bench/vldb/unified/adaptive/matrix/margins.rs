//! Each directional slot stores only a neighboring *pair*. The two
//! streams are the row and column sums of binary 2 by 2 matrices.
//! One opposite existence probe recovers most singleton positions.
//! Five exceptional shapes use one XOR rule shared by both readers.
use super::super::{
    image::{guard, Field, Input, Sink},
    packed::{lower, Packed},
};
use crate::contract::Work;
use std::io;

pub(super) fn cells(edges: &[[u32; 2]], mut visit: impl FnMut(usize, usize, u8)) {
    for band in edges.chunk_by(|a, b| a[0] >> 1 == b[0] >> 1) {
        let row = band[0][0] as usize >> 1;
        let split = band.partition_point(|edge| edge[0] & 1 == 0);
        let mut a = band[..split].iter().peekable();
        let mut b = band[split..].iter().peekable();
        loop {
            let lower = a.peek().map_or(u32::MAX, |r| r[1] >> 1);
            let upper = b.peek().map_or(u32::MAX, |r| r[1] >> 1);
            let col = lower.min(upper);
            if col == u32::MAX {
                break;
            }
            let mut shape = 0;
            for it in [&mut a, &mut b] {
                while let Some(&[i, j]) = it.next_if(|r| r[1] >> 1 == col) {
                    shape |= 1 << ((i & 1) * 2 + (j & 1));
                }
            }
            visit(row, col as usize, shape);
        }
    }
}

pub(super) fn correction(shape: u8) -> Option<u64> {
    match shape {
        6 | 14 => Some(1),
        9 | 11 | 13 => Some(0),
        _ => None,
    }
}

pub(super) struct Corrections {
    columns: usize,
    active: [Vec<u64>; 2],
    keys: Packed,
    flips: Packed,
}

fn mark(active: &mut [u64], pair: usize) {
    active[pair / 64] |= 1 << (pair % 64);
}

impl Corrections {
    pub(super) fn build(dims: [usize; 2], edges: &[[u32; 2]]) -> Self {
        let columns = dims[1].div_ceil(2);
        let mut active = dims.map(|n| vec![0; n.div_ceil(128)]);
        let mut keys = Vec::new();
        let mut flips = Vec::new();
        cells(edges, |row, col, shape| {
            if let Some(flip) = correction(shape) {
                mark(&mut active[0], row);
                mark(&mut active[1], col);
                keys.push((row * columns + col) as u64);
                flips.push(flip);
            }
        });
        if keys.is_empty() {
            active = [vec![], vec![]];
        }
        Self {
            columns,
            active,
            keys: Packed::new(&keys),
            flips: Packed::new(&flips),
        }
    }

    /// Used only when this direction has exactly one incident edge
    /// in the given cell. Return the local rank without its high bits.
    pub(super) fn singleton(
        &self,
        side: usize,
        origin: usize,
        target: usize,
        work: &mut Work,
    ) -> Option<usize> {
        work.read_bytes += 4;
        if self.keys.len() == 0 {
            return None;
        }
        let mut coords = [0; 2];
        coords[side] = origin >> 1;
        coords[1 - side] = target;
        for k in [side, 1 - side] {
            work.read_bytes += 8;
            if self.active[k][coords[k] / 64] >> (coords[k] % 64) & 1 == 0 {
                return None;
            }
        }
        let key = (coords[0] * self.columns + coords[1]) as u64;
        let i = lower(0, self.keys.len(), |i| self.keys.get(i, work) < key);
        if i == self.keys.len() || self.keys.get(i, work) != key {
            return None;
        }
        Some((origin & 1) ^ (self.flips.get(i, work) as usize))
    }

    pub(super) fn save(&self, sink: &mut Sink) -> io::Result<()> {
        self.keys.save(sink, Field::Index)?;
        if self.keys.len() != 0 {
            self.flips.save(sink, Field::Data)?;
            for side in &self.active {
                for w in side {
                    sink.put(&w.to_le_bytes(), Field::Index)?;
                }
            }
        }
        Ok(())
    }

    pub(super) fn open(src: &mut Input, dims: [usize; 2]) -> io::Result<Self> {
        let columns = dims[1].div_ceil(2);
        let keys = Packed::open(src)?;
        let mut active = [vec![], vec![]];
        let flips = if keys.len() != 0 {
            let flips = Packed::open(src)?;
            guard(flips.len() == keys.len())?;
            for side in 0..2 {
                for _ in 0..dims[side].div_ceil(128) {
                    active[side].push(src.u64()?);
                }
            }
            let mut prior = None;
            let mut work = Work::default();
            for i in 0..keys.len() {
                let key = keys.get(i, &mut work);
                guard(
                    key < (dims[0].div_ceil(2) * columns) as u64
                        && prior.is_none_or(|n| n < key)
                        && flips.get(i, &mut work) <= 1,
                )?;
                prior = Some(key);
            }
            flips
        } else {
            Packed::new(&[])
        };
        Ok(Self {
            columns,
            active,
            keys,
            flips,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_opposite_probe_and_shared_flip_correct_exactly_five_shapes() {
        let mut exceptions = 0;
        let mut variants = std::collections::BTreeMap::new();
        for shape in 0..16u8 {
            let row = [shape & 3, shape >> 2];
            let col = [
                (shape & 1) | ((shape >> 1) & 2),
                ((shape >> 1) & 1) | ((shape >> 2) & 2),
            ];
            let signature = (row.map(u8::count_ones), col.map(u8::count_ones));
            variants
                .entry(signature)
                .or_insert_with(Vec::new)
                .push(shape);
            let mut needs_override = false;
            for (a, b) in [(row, col), (col, row)] {
                for (i, set) in a.into_iter().enumerate() {
                    if set.count_ones() != 1 {
                        continue;
                    }
                    let expected = set.trailing_zeros() as u64;
                    let predicted = u64::from(b[0] == 0);
                    needs_override |= predicted != expected;
                    let answer = correction(shape).map_or(predicted, |flip| flip ^ (i as u64));
                    assert_eq!(answer, expected, "shape {shape}");
                }
            }
            assert_eq!(correction(shape).is_some(), needs_override);
            exceptions += usize::from(needs_override);
        }
        assert_eq!(exceptions, 5);
        assert_eq!(variants.len(), 15);
        assert_eq!(variants.get(&([1, 1], [1, 1])), Some(&vec![6, 9]));
    }
}
