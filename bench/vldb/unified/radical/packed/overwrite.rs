//! The regular scatter fills zero-initialized fields. Replacing
//! disjoint fields in an existing permutation needs a mask and can
//! skip unchanged fragments. Both modes require one writer per field.
use super::{Column, Scatter, Work};

impl Scatter {
    pub(in super::super) fn replace(
        col: &mut Column,
        index: usize,
        value: usize,
        w: &mut Work,
        mut store: impl FnMut(usize),
    ) {
        assert!(index < col.len && value < col.len && col.base == 0);
        w.read_bytes += 8;
        let at = col.width * index;
        let offset = at % 64;
        let mask = ((1u128 << col.width) - 1) << offset;
        let bits = (value as u128) << offset;
        for part in 0..(offset + col.width).div_ceil(64) {
            let word = at / 64 + part;
            let clear = !((mask >> (64 * part)) as u64);
            let add = (bits >> (64 * part)) as u64;
            w.read_bytes += 8;
            let old = col.words[word];
            let new = (old & clear) | add;
            if new != old {
                col.words[word] = new;
                store(word);
            }
        }
    }
}
