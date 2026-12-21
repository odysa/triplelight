//! Price removing up to 256 empty intervals, without a bitmap over the
//! original universe. Each candidate is a prefix of descending gap length.
//! Compare encoded word counts, including all undo information.
use super::{malformed, Alphabet, Decoder, Encoder, Work};
use std::{cmp::Reverse, collections::BinaryHeap, io};

const BUDGET: usize = 256;
type Gap = (u64, Reverse<usize>);

pub(crate) struct Map {
    // (first dense code on right, cumulative shift on right).
    boundaries: Vec<[u64; 2]>,
}

fn words(n: usize, span: u64) -> usize {
    if n < 16 {
        return n + 2;
    }
    let missing = span - (n - 1) as u64;
    if missing <= n as u64 / 64 {
        return 4 + missing as usize;
    }
    let bits = |n: usize| n.div_ceil(64) + n.div_ceil(512);
    if span < 4 * n as u64 {
        return 4 + bits(span as usize + 1);
    }
    let width = (span / n as u64).ilog2() as usize + 1;
    (5 + (n * width).div_ceil(64) + bits(n + (span >> width) as usize)).min(n + 2)
}

fn choose(ids: &[u64]) -> Vec<Gap> {
    let n = ids.len();
    if n < 16 {
        return Vec::new();
    }
    let mut span = ids[n - 1] - ids[0];
    let mut price = words(n, span);
    if price <= 8 {
        return Vec::new();
    }
    let mut heap: BinaryHeap<Reverse<Gap>> = BinaryHeap::new();
    for (i, p) in ids.windows(2).enumerate() {
        let k = p[1] - p[0] - 1;
        if k == 0 {
            continue;
        }
        let g = (k, Reverse(i + 1));
        if heap.len() < BUDGET {
            heap.push(Reverse(g));
        } else if g > heap.peek().unwrap().0 {
            *heap.peek_mut().unwrap() = Reverse(g);
        }
    }
    let mut candidates: Vec<_> = heap.into_sorted_vec().into_iter().map(|r| r.0).collect();
    let mut keep = 0;
    for (index, (k, _)) in candidates.iter().enumerate() {
        span -= k;
        let count = index + 1;
        let cost = 3 + 2 * count + words(n, span);
        if cost < price {
            keep = count;
            price = cost;
        }
    }
    candidates.truncate(keep);
    candidates.sort_unstable_by_key(|p| (p.1).0);
    candidates
}

impl Map {
    pub(super) fn collapse(mut ids: Vec<u64>, recycle: bool) -> Alphabet {
        let cuts = choose(&ids);
        if cuts.is_empty() {
            return Alphabet::List(ids).compress(recycle);
        }
        let mut boundaries = Vec::with_capacity(cuts.len());
        let mut offset = 0;
        let mut cuts = cuts.into_iter().peekable();
        for (i, id) in ids.iter_mut().enumerate() {
            if cuts.peek().is_some_and(|p| (p.1).0 == i) {
                offset += cuts.next().unwrap().0;
                boundaries.push([*id - offset, offset]);
            }
            *id -= offset;
        }
        let base = Alphabet::List(ids).compress(recycle);
        Alphabet::Reduced(Box::new(base), Self { boundaries })
    }

    pub(super) fn original(&self, code: u64, w: &mut Work) -> u64 {
        let i = self.boundaries.partition_point(|p| {
            w.read_bytes += 8;
            p[0] <= code
        });
        if i == 0 {
            code
        } else {
            w.read_bytes += 8;
            code + self.boundaries[i - 1][1]
        }
    }

    pub(super) fn lower(&self, id: u64, w: &mut Work) -> u64 {
        let i = self.boundaries.partition_point(|p| {
            w.read_bytes += 16;
            p[0] + p[1] <= id
        });
        let v = if i == 0 {
            id
        } else {
            w.read_bytes += 8;
            id - self.boundaries[i - 1][1]
        };
        if let Some(next) = self.boundaries.get(i) {
            w.read_bytes += 8;
            v.min(next[0])
        } else {
            v
        }
    }

    pub(super) fn write(&self, w: &mut Encoder) -> io::Result<()> {
        w.header(&[self.boundaries.len() as u64])?;
        w.directory(self.boundaries.as_flattened())
    }

    pub(super) fn decode(r: &mut Decoder, len: usize) -> io::Result<Alphabet> {
        let count = r.number()?;
        if !(1..=BUDGET).contains(&count) || count >= len {
            return Err(malformed());
        }
        let mut boundaries = Vec::with_capacity(count);
        let mut last = [0, 0];
        for _ in 0..count {
            let p = [r.word()?, r.word()?];
            if p[0] <= last[0] || p[1] <= last[1] || p[0].checked_add(p[1]).is_none() {
                return Err(malformed());
            }
            boundaries.push(p);
            last = p;
        }
        let base = Alphabet::read(r, len, false)?;
        let mut w = Work::default();
        if base.len() != len || base.get(len - 1, &mut w).checked_add(last[1]).is_none() {
            return Err(malformed());
        }
        for &[cut, _] in &boundaries {
            if base.lookup(cut, &mut w).is_none() || base.lookup(cut - 1, &mut w).is_none() {
                return Err(malformed());
            }
        }
        Ok(Alphabet::Reduced(Box::new(base), Self { boundaries }))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn verify(ids: Vec<u64>) {
        let map = Map::collapse(ids.clone(), false);
        let mut wire = Vec::new();
        let mut dst = Encoder::begin(Some(&mut wire));
        dst.header(&[77; 3]).unwrap();
        map.encode(&mut dst).unwrap();
        let size = dst.finish().unwrap();
        assert_eq!(
            size.navigation + size.payload + size.framing,
            wire.len() as u64
        );
        let mut recycled = Vec::new();
        let mut stream = Encoder::begin(Some(&mut recycled));
        stream.header(&[77; 3]).unwrap();
        Map::collapse(ids.clone(), true)
            .encode(&mut stream)
            .unwrap();
        assert_eq!(stream.finish().unwrap(), size);
        assert_eq!(wire, recycled);
        let mut plain = Encoder::begin(None);
        Alphabet::List(ids.clone())
            .compress(false)
            .encode(&mut plain)
            .unwrap();
        assert_eq!(
            wire.len() as u128 + map.span_savings(),
            32 + u128::from(plain.size.navigation + plain.size.framing)
        );
        let cuts = choose(&ids);
        if ids.len() >= 16 {
            let span = ids[ids.len() - 1] - ids[0];
            let k = cuts.len();
            let predicted = words(ids.len(), span - cuts.iter().map(|g| g.0).sum::<u64>())
                + if k == 0 { 0 } else { 3 + 2 * k };
            assert!(predicted <= words(ids.len(), span));
            assert_eq!(wire.len(), 8 * (4 + predicted));
        }
        let mut input = Decoder::checked(&wire).unwrap();
        for _ in 0..3 {
            assert_eq!(input.word().unwrap(), 77);
        }
        let recovered = Alphabet::decode(&mut input, ids.len()).unwrap();
        assert!(input.exhausted());
        for m in [&map, &recovered] {
            let w = &mut Work::default();
            for (i, &id) in ids.iter().enumerate() {
                assert_eq!(m.get(i, w), id);
                assert_eq!(m.lookup(id, w), Some(i));
                for key in [
                    id.saturating_sub(1),
                    id.saturating_add(1),
                    id / 2,
                    0,
                    u64::MAX,
                ] {
                    assert_eq!(m.lower(key, w), ids.partition_point(|x| *x < key));
                }
            }
        }
    }

    #[test]
    fn coordinates_near_huge_empty_intervals_obey_both_boundaries() {
        for n in [1, 15, 16, 17, 62, 65, 100, 513, 1025, 4097] {
            let ids: Vec<u64> = (0..n).map(|i| i as u64 * 5).collect();
            verify(ids.clone());
            let mut separated = ids.clone();
            for x in &ids {
                separated.push(u64::MAX - (ids[n - 1] - x));
            }
            if n >= 16 {
                assert_eq!(choose(&separated).len(), 1);
            }
            verify(separated);
        }
    }

    #[test]
    fn gap_prices_reproduce_the_writer_for_ragged_id_sets() {
        let mut state = 3u64;
        for run in 0..280 {
            let mut ids = Vec::new();
            let mut x = 2;
            for _ in 0..(16 + run * 3) {
                state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
                x += 1 + if state.is_multiple_of(43) {
                    (state >> 18) & ((1 << 44) - 1)
                } else {
                    (state >> 16) % (1 + (run as u64 % 16))
                };
                ids.push(x);
            }
            verify(ids);
        }
    }

    #[test]
    fn reject_recursive_or_impossible_cuts_with_valid_checksum() {
        // One gap. The reduced body has 32 consecutive labels starting
        // at 0. The first sixteen belong to the original first interval.
        fn accepts(words: &[u64]) -> bool {
            let mut wire = Vec::new();
            let mut encoder = Encoder::begin(Some(&mut wire));
            encoder.header(words).unwrap();
            encoder.finish().unwrap();
            let mut reader = Decoder::checked(&wire).unwrap();
            Alphabet::decode(&mut reader, 32).is_ok() && reader.exhausted()
        }
        let good = [6, 32, 1, 16, 100, 1, 32, 0];
        assert!(accepts(&good));
        for (i, field) in [
            (1, 31),
            (2, 0),
            (2, u64::MAX),
            (3, 0),
            (3, 32),
            (4, 0),
            (4, u64::MAX - 16),
            (5, 6),
            (6, 31),
            (7, 17),
        ] {
            let mut bad = good;
            bad[i] = field;
            assert!(!accepts(&bad), "{bad:?}");
        }
        assert!(!accepts(&good[..7]));
        assert!(!accepts(&[6, 32, 1, 16, 100, 6, 32, 1, 8, 50, 1, 32, 0]));
    }
}
