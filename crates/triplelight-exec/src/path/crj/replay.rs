//! Map input rows to first-occurrence demand ordinals. Once a proof
//! exists for every ordinal, a single bit per demand drives stable
//! retention. No input row is borrowed across a cursor operation.
use super::{Row, Space, protocol::Layout};

/// Plane k starts at the first occurrence of an ordinal needing byte
/// k. Ordinals are dense, so that row is the first new demand numbered
/// 256^k. All earlier bytes in the plane are implicitly zero. A suffix
/// needs exactly one allocation, including when the next row repeats
/// an earlier demand that fits in fewer bytes.
enum Encoding {
    Plain(Vec<u32>),
    Suffix([Vec<u8>; 4]),
}

pub(super) struct Replay {
    rows: usize,
    encoding: Encoding,
}

impl Replay {
    pub(super) fn new(rows: usize, layout: Layout, space: &mut Space<'_>) -> Option<Self> {
        let encoding = match layout {
            Layout::Suffix => {
                let mut planes: [Vec<u8>; 4] = Default::default();
                space.grow(&mut planes[0], rows)?;
                Encoding::Suffix(planes)
            }
            Layout::Plain => {
                let mut plain = Vec::new();
                space.grow(&mut plain, rows)?;
                Encoding::Plain(plain)
            }
            Layout::Slot { .. } => return None,
        };
        Some(Self { rows, encoding })
    }

    pub(super) fn append(&mut self, ordinal: u32, space: &mut Space<'_>) -> Option<()> {
        match &mut self.encoding {
            Encoding::Plain(v) => v.push(ordinal),
            Encoding::Suffix(planes) => {
                let remaining = self.rows - planes[0].len();
                let mut upper = ordinal;
                for plane in planes {
                    if plane.capacity() == 0 {
                        if upper == 0 {
                            break;
                        }
                        space.grow(plane, remaining)?;
                    }
                    plane.push(upper as u8);
                    upper >>= 8;
                }
            }
        }
        Some(())
    }

    fn lookup(&self, row: usize) -> usize {
        match &self.encoding {
            Encoding::Plain(v) => v[row] as usize,
            Encoding::Suffix([lo, b, c, d]) => {
                let mut id = lo[row] as usize;
                let back = self.rows - row;
                if b.len() >= back {
                    id |= (b[b.len() - back] as usize) << 8
                }
                if c.len() >= back {
                    id |= (c[c.len() - back] as usize) << 16
                }
                if d.len() >= back {
                    id |= (d[d.len() - back] as usize) << 24
                }
                id
            }
        }
    }

    pub(super) fn bytes(&self) -> usize {
        match &self.encoding {
            Encoding::Plain(v) => v.len() * size_of::<u32>(),
            Encoding::Suffix(v) => v.iter().map(Vec::len).sum(),
        }
    }

    pub(super) fn retain(&self, rows: &mut Vec<Row>, accept: &[u64], space: &Space<'_>) {
        let mut row = 0usize;
        debug_assert_eq!(self.rows, rows.len());
        rows.retain(|_| {
            if row.is_multiple_of(4096) {
                space.check()
            }
            let ordinal = self.lookup(row);
            row += 1;
            accept[ordinal / 64] & (1 << (ordinal % 64)) != 0
        });
        space.check();
    }
}

/// Independently measure when the first 256, 65536 and 16777216
/// distinct pairs have been passed and how far the same multiplicities
/// could delay each crossing. Input is the observer's pair-sorted row
/// permutation. No ordinal directory or extra per-row allocation is used.
pub(super) fn forecast(
    order: &mut [u32],
    key: impl Fn(u32) -> super::Pair,
    mut poll: impl FnMut(),
) -> ([u32; 3], [u32; 3]) {
    const BOUNDARIES: [usize; 3] = [256, 65536, 16777216];
    let n = order.len();
    // Each group becomes a run of its minimum original row index.
    let mut start = 0;
    while start < n {
        let mut first = order[start];
        let pair = key(first);
        let mut end = start + 1;
        while end < n && key(order[end]) == pair {
            poll();
            first = first.min(order[end]);
            end += 1;
        }
        for row in &mut order[start..end] {
            poll();
            *row = first;
        }
        start = end;
    }
    // Sorting restores the order of first occurrences. Compact lengths
    // over consumed input so their decreasing prefix sums can be reused.
    order.sort_unstable_by_key(|&v| {
        poll();
        v
    });
    let mut positions = [n as u32; 3];
    let mut distinct = 0;
    start = 0;
    while start < n {
        poll();
        let first = order[start];
        let mut end = start + 1;
        while end < n && order[end] == first {
            poll();
            end += 1;
        }
        if let Some(level) = BOUNDARIES.iter().position(|&b| b == distinct) {
            positions[level] = first;
        }
        order[distinct] = (end - start) as u32;
        distinct += 1;
        start = end;
    }
    let multiplicity = &mut order[..distinct];
    multiplicity.sort_unstable_by_key(|&v| {
        poll();
        std::cmp::Reverse(v)
    });
    let mut latest = [n as u32; 3];
    let mut sum = 0;
    for (i, &count) in multiplicity.iter().enumerate() {
        poll();
        if let Some(level) = BOUNDARIES.iter().position(|&b| b == i) {
            latest[level] = sum;
        }
        sum += count;
    }
    (positions, latest)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::MemoryBudget;

    #[test]
    fn sorting_recovers_boundaries_and_exact_multiplicity_limits() {
        use super::super::TermId;
        let mut keys: Vec<u64> = (0..65537).rev().collect();
        keys.splice(128..128, [65536; 8]);
        keys.splice(4100..4100, [65119; 100]);
        keys.extend([0; 700]);
        let key = |i: u32| (TermId(keys[i as usize] + 1), TermId(1));
        let mut order: Vec<_> = (0..keys.len() as u32).rev().collect();
        order.sort_unstable_by_key(|&i| key(i));
        let n = keys.len() as u32;
        assert_eq!(
            forecast(&mut order, key, || {}),
            (
                [256 + 8, 65536 + 8 + 100, n],
                [256 + 8 + 100 + 700, 65536 + 8 + 100 + 700, n]
            )
        );
        assert_eq!(forecast(&mut [], key, || {}), ([0; 3], [0; 3]));
    }

    #[test]
    fn suffix_planes_survive_jumps_and_returns_to_narrow_values() {
        let ids = [
            0,
            255,
            256,
            1,
            65535,
            65536,
            2,
            16777215,
            16777216,
            u32::MAX - 1,
            0,
        ];
        for layout in [Layout::Suffix, Layout::Plain] {
            let mut space = Space::new(None, 0, None).unwrap();
            let mut r = Replay::new(ids.len(), layout, &mut space).unwrap();
            for id in ids {
                r.append(id, &mut space).unwrap()
            }
            for (i, id) in ids.iter().enumerate() {
                assert_eq!(r.lookup(i), *id as usize);
            }
            assert_eq!(
                r.bytes(),
                if layout == Layout::Suffix {
                    11 + 9 + 6 + 3
                } else {
                    44
                }
            );
            assert_eq!(space.peak(), r.bytes() as u64);
        }
    }

    #[test]
    fn refuse_an_upper_plane_before_writing_past_the_budget() {
        let budget = MemoryBudget::new(3);
        {
            let mut space = Space::new(Some(&budget), 0, None).unwrap();
            let mut r = Replay::new(3, Layout::Suffix, &mut space).unwrap();
            r.append(0, &mut space).unwrap();
            assert_eq!(r.append(256, &mut space), None);
            assert_eq!(space.peak(), 3);
        }
        assert_eq!(budget.used(), 0);
    }
}
