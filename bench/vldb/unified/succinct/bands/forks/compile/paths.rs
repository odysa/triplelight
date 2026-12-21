//! Difference counts on the high-prefix trie replace h stable
//! redistributions of the whole edge array. Cursor segments are
//! ordered by reversed path code, exactly like the wavelet projection.
use super::{finish, planes, Bits, Code, Level, Split, Work};

pub(super) fn requested(h: usize, n: usize) -> bool {
    n <= u32::MAX as usize
        && h <= 22
        && std::env::var("TL_SUCCINCT_BRANCH_BUILD").as_deref() == Ok("paths")
}

fn width(x: usize) -> usize {
    (usize::BITS - x.leading_zeros()) as usize
}

/// Replace counts at a depth by exclusive starts in bit-reversed order.
fn starts(counters: &mut [u32], depth: usize) -> usize {
    let mut at = 0;
    let n = 1usize << depth;
    for i in 0..n {
        let k = if depth == 0 {
            0
        } else {
            i.reverse_bits() >> (usize::BITS as usize - depth)
        };
        let v = counters[k];
        counters[k] = at;
        at += v;
    }
    at as usize
}

struct Cursors {
    rows: Vec<u32>,
    edges: Vec<u32>,
}

impl Cursors {
    fn new<C: Code>(split: &Split<C>, sizes: &[usize], suffix: usize, h: usize) -> Self {
        let bins = 1usize << h;
        let mut rows = vec![0u32; bins];
        let mut edges = vec![0u32; if suffix > 0 { bins } else { 0 }];
        let mut prev = 0;
        for (i, &x) in split.values.iter().enumerate() {
            let leaf = bins + (x.value() >> suffix);
            if suffix > 0 {
                edges[leaf - bins] += 1;
            }
            let first = split.starts.test(i, &mut Work::default());
            if first || leaf != prev {
                // A new packet contributes at all ancestors strictly
                // below its shared ancestor with the previous packet.
                let at = leaf >> 1;
                rows[at] = rows[at].wrapping_add(1);
                if !first {
                    let shared = leaf >> width(leaf ^ prev);
                    rows[shared] = rows[shared].wrapping_sub(1);
                }
            }
            prev = leaf;
        }
        for i in (2..bins).rev() {
            rows[i / 2] = rows[i / 2].wrapping_add(rows[i]);
        }
        for depth in 0..h {
            let offset = 1 << depth;
            let live = starts(&mut rows[offset..2 * offset], depth);
            assert_eq!(live, sizes[suffix + h - depth]);
        }
        if suffix > 0 {
            assert_eq!(starts(&mut edges, h), split.values.len());
        }
        Self { rows, edges }
    }
}

fn set(words: &mut [u64], i: usize) {
    words[i / 64] |= 1 << (i % 64);
}

pub(super) fn build<C: Code>(
    split: &mut Split<C>,
    sizes: &[usize],
    suffix: usize,
    raw: bool,
    nested: bool,
) -> Vec<Level> {
    let h = sizes.len() - 1 - suffix;
    let bins = 1usize << h;
    let mut position = Cursors::new(split, sizes, suffix, h);
    // Index layers from the low end of the prefix. A bit in explicit
    // denotes a level where at least one output plane is stored.
    let mut explicit = 0usize;
    let mut layers = Vec::with_capacity(h);
    for k in 0..h {
        let rem = suffix + k;
        let active = sizes[rem + 1];
        let code = planes(active, sizes[rem], raw);
        let mut bits = [Vec::new(), Vec::new()];
        if code != 0 {
            explicit |= 1 << k;
            bits[1] = vec![0; active.div_ceil(64)];
            if code == 2 {
                bits[0] = vec![0; active.div_ceil(64)];
            }
        }
        layers.push(bits);
    }
    let mass = if suffix > 0 { split.values.len() } else { 0 };
    let mut values = vec![C::default(); mass];
    let mut markers = vec![0u64; mass.div_ceil(64)];
    let low = (1 << suffix) - 1;
    let mut prev = 0;
    for (i, &x) in split.values.iter().enumerate() {
        let code = x.value() >> suffix;
        let leaf = bins + code;
        let first = split.starts.test(i, &mut Work::default());
        if suffix != 0 {
            let target = &mut position.edges[code];
            values[*target as usize] = C::ordinal(x.value() & low);
            if first || leaf != prev {
                set(&mut markers, *target as usize);
            }
            *target += 1;
        }
        if first || leaf != prev {
            let k = if first { h } else { width(leaf ^ prev) - 1 };
            if !first && explicit >> k & 1 != 0 {
                // Strict order guarantees the current side is right.
                let at = position.rows[leaf >> (k + 1)] as usize;
                set(&mut layers[k][1], at - 1);
            }
            let mut path = explicit & ((1usize << k) - 1);
            while path != 0 {
                let shift = path.trailing_zeros() as usize;
                let at = &mut position.rows[leaf >> (shift + 1)];
                let plane = &mut layers[shift][(code >> shift) & 1];
                if !plane.is_empty() {
                    set(plane, *at as usize);
                }
                *at += 1;
                path &= path - 1;
            }
        }
        prev = leaf;
    }
    drop(position);
    split.values = values;
    split.starts = Bits::from_words(mass, markers);
    if suffix > 0 {
        assert_eq!(split.starts.ones(), sizes[suffix]);
    }
    layers
        .into_iter()
        .enumerate()
        .rev()
        .map(|(k, bits)| finish(sizes[suffix + k + 1], bits, nested))
        .collect()
}

#[cfg(test)]
mod tests {
    use super::super::plan;
    use super::*;

    #[test]
    fn lca_differences_equal_stable_projection_for_every_cut() {
        let mut values = vec![];
        let mut positions = vec![];
        for s in 0..159usize {
            positions.push(values.len());
            for o in 0..299 {
                if s < 2 || o == s || (o * 97 + s * 37) % 151 < s % 19 {
                    values.push(o);
                }
            }
        }
        let n = values.len();
        let d = 9;
        let split = || Split {
            values: values.clone(),
            starts: Bits::starts(n, positions.iter().copied()),
        };
        let sizes = plan::sizes(&values, &split().starts, d);
        for (raw, nested) in [(true, false), (false, false), (false, true)] {
            for suffix in 0..d {
                let mut reference = split();
                let mut current = split();
                let levels = build(&mut current, &sizes, suffix, raw, nested);
                let mut tmp = vec![0; n];
                let mut w = Work::default();
                for (i, layer) in levels.iter().enumerate() {
                    let rem = d - 1 - i;
                    let code = planes(sizes[rem + 1], sizes[rem], raw);
                    let expected = reference.partition(rem, code, &mut tmp, nested);
                    for j in 0..=sizes[rem + 1] {
                        for side in [false, true] {
                            assert_eq!(layer.cut(j, side, &mut w), expected.cut(j, side, &mut w));
                        }
                    }
                }
                if suffix > 0 {
                    let mask = (1 << suffix) - 1;
                    assert!(reference
                        .values
                        .iter()
                        .map(|x| x & mask)
                        .eq(current.values.into_iter()));
                    assert!(reference.starts.positions().eq(current.starts.positions()));
                } else {
                    assert!(current.values.is_empty());
                }
            }
        }
    }
}
