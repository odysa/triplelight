//! The hdt-pso feed accepts three RDF tags and dense 29-bit ordinals.
//! Rank object IDs in place without sorting PSO positions into a POS array.
use crate::{ensure, fill, reserve};
use std::io;

const MASK: u64 = (1 << 29) - 1;

pub fn compact(id: u64, max: u64) -> io::Result<u32> {
    let tag = id >> 60;
    let code = ((tag << 29) | (id & MASK)) as u32;
    ensure(
        (1..=max).contains(&tag) && expand(code) == id,
        "unsupported TermId",
    )?;
    Ok(code)
}

#[inline]
pub fn expand(code: u32) -> u64 {
    (u64::from(code >> 29) << 60) | (u64::from(code) & MASK)
}

pub fn rank(objects: &mut [u32], distinct: usize) -> io::Result<Vec<u32>> {
    let (lo, hi) = objects
        .iter()
        .fold((u32::MAX, 0), |(lo, hi), &v| (lo.min(v), hi.max(v)));
    let words = (hi as usize - lo as usize) / 64 + 1;
    // One occupied bit and one count per 64 IDs may cost at most as
    // much as a sorted copy. A gap across RDF tags is still bounded.
    if 3 * words > objects.len() {
        let mut keys = reserve(objects.len())?;
        keys.extend_from_slice(objects);
        keys.sort_unstable();
        keys.dedup();
        for v in objects {
            *v = keys.binary_search(v).expect("known object") as u32;
        }
        return Ok(keys);
    }
    let mut bits = fill(words, 0u64)?;
    for &x in objects.iter() {
        let i = (x - lo) as usize;
        bits[i / 64] |= 1 << (i % 64);
    }
    let mut prefix = reserve(words)?;
    let mut count = 0u32;
    for &word in &bits {
        prefix.push(count);
        count += word.count_ones();
    }
    ensure(
        count as usize == distinct,
        "dense key count exceeds plan or short",
    )?;
    let mut keys = reserve(count as usize)?;
    for (i, &word) in bits.iter().enumerate() {
        let mut live = word;
        while live != 0 {
            keys.push(lo + (i as u32) * 64 + live.trailing_zeros());
            live &= live - 1;
        }
    }
    for v in objects {
        let i = (*v - lo) as usize;
        *v = prefix[i / 64] + (bits[i / 64] & ((1u64 << (i % 64)) - 1)).count_ones();
    }
    Ok(keys)
}
