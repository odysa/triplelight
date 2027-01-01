//! No workload input. Only exact heavy runs survive the terminal sample.
//! The coarse tier ranks by savings density, the fine tier by forecast
//! work. Neither uses query frequency. A run may still lose a budget tie.
use super::posting::{Posting, Price, BLOCK};
use super::FRAME;
use crate::contract::{Index, Triple, Work};
use crate::succinct::Relation;
use std::num::NonZeroUsize;

const CELLS: usize = 128;
// Each qualifying run crosses at least one of the equally spaced
// terminal samples. Bound discovery, not the number of graph rows.
// The coarse tier has absolute priority, including its original ties.
const FINE_CELLS: usize = 1 << 16;
pub(super) const PROBE: usize = 64;
const MIN_WORK: u64 = 128 * PROBE as u64;
const OPS: [usize; 3] = [2, 1, 0];

struct Candidate {
    key: [u64; 2],
    count: usize,
    work: u64,
    price: Price,
}

impl Candidate {
    fn probe(base: &Relation, key: [u64; 2], minimum: usize) -> Option<Self> {
        let [p, o] = key;
        let count = base.count(OPS, &[o, p], &mut Work::default()) as usize;
        if count < minimum {
            return None;
        }
        let mut work = Work::default();
        let mut seen = 0;
        base.visit(OPS, &[o, p], 0, None, &mut work, &mut |_| {
            seen += 1;
            seen < PROBE
        });
        (seen == PROBE && work.read_bytes >= MIN_WORK).then_some(Self {
            key,
            count,
            work: work.read_bytes,
            price: Price::default(),
        })
    }

    fn forecast(&self) -> u64 {
        self.work.saturating_mul(self.count as u64) / PROBE as u64
    }
}

// A small negative filter limits the cost of the two streaming passes.
// A bucket is never evidence of a match. Even a singleton checks both IDs.
fn route(input: &[Triple], keys: &[[u64; 2]], mut hit: impl FnMut(usize, u64)) {
    if keys.is_empty() {
        return;
    }
    // Retain the 4 KiB stack filter for the coarse control. Fine
    // keys beyond the byte index capacity take the same exact search
    // as collisions. Saturation never turns an occupied slot into zero.
    const MULTIPLE: u8 = u8::MAX;
    let mut small = [0u8; 4096];
    let mut large;
    let table = if keys.len() <= CELLS {
        &mut small[..]
    } else {
        large = vec![0; (keys.len() * 16).next_power_of_two()];
        &mut large[..]
    };
    let shift = 64 - table.len().ilog2();
    let slot = |[p, o]: [u64; 2]| {
        ((p.rotate_left(23) ^ o).wrapping_mul(0x9e37_79b9_7f4a_7c15) >> shift) as usize
    };
    for (i, &key) in keys.iter().enumerate() {
        let bucket = &mut table[slot(key)];
        *bucket = if *bucket == 0 {
            u8::try_from(i + 1).unwrap_or(MULTIPLE)
        } else {
            MULTIPLE
        };
    }
    for (i, &[s, p, o]) in input.iter().enumerate() {
        let key = [p, o];
        let j = match table[slot(key)] {
            0 => continue,
            MULTIPLE => match keys.binary_search(&key) {
                Ok(j) => j,
                Err(_) => continue,
            },
            v => v as usize - 1,
        };
        if keys[j] == key && (i == 0 || input[i - 1] != input[i]) {
            hit(j, s);
        }
    }
}

pub(super) fn choose<const MODE: u8>(
    base: &Relation,
    input: &[Triple],
    cap: usize,
) -> Vec<Posting<MODE>> {
    select(base, input, cap, CELLS, false)
}

pub(super) fn refine<const MODE: u8>(
    base: &Relation,
    input: &[Triple],
    cap: usize,
) -> Vec<Posting<MODE>> {
    select(base, input, cap, FINE_CELLS, false)
}

// Limit lookup overhead to one exact key comparison. Pick the largest
// qualifying run that fits after charging all framing and payload bytes.
pub(super) fn single<const MODE: u8>(
    base: &Relation,
    input: &[Triple],
    cap: usize,
) -> Vec<Posting<MODE>> {
    select(base, input, cap, CELLS, true)
}

fn select<const MODE: u8>(
    base: &Relation,
    input: &[Triple],
    cap: usize,
    cells: usize,
    single: bool,
) -> Vec<Posting<MODE>> {
    let Some(mut available) = cap.checked_sub(FRAME) else {
        return Vec::new();
    };
    let size = base.count(OPS, &[], &mut Work::default()) as usize;
    let coarse = size.div_ceil(CELLS).max(BLOCK);
    let step = size.div_ceil(cells).max(BLOCK);
    let keys = base.reverse_candidates(NonZeroUsize::new(step).unwrap(), &mut Work::default());
    let mut choices: Vec<_> = keys
        .unwrap_or_default()
        .into_iter()
        .filter_map(|key| Candidate::probe(base, key, step))
        .collect();
    let keys: Vec<_> = choices.iter().map(|c| c.key).collect();
    route(input, &keys, |i, s| choices[i].price.append::<MODE>(s));
    // Compare the unrounded ratios by cross-multiplication. Subtracting
    // the serialized price from both forecasts does not change this order.
    choices.sort_unstable_by(|a, b| {
        if single {
            return b
                .count
                .cmp(&a.count)
                .then_with(|| a.price.bytes::<MODE>().cmp(&b.price.bytes::<MODE>()))
                .then_with(|| a.key.cmp(&b.key));
        }
        // Retain every coarse decision, then use remaining space to
        // minimize the largest unserved full-run forecast in the finer
        // tier. Within equal forecasts prefer the cheaper wire image.
        match (a.count >= coarse, b.count >= coarse) {
            (true, false) => return std::cmp::Ordering::Less,
            (false, true) => return std::cmp::Ordering::Greater,
            (false, false) => {
                return b
                    .forecast()
                    .cmp(&a.forecast())
                    .then_with(|| a.price.bytes::<MODE>().cmp(&b.price.bytes::<MODE>()))
                    .then_with(|| a.key.cmp(&b.key))
            }
            (true, true) => {}
        }
        let left = u128::from(a.forecast()) * b.price.bytes::<MODE>() as u128;
        let right = u128::from(b.forecast()) * a.price.bytes::<MODE>() as u128;
        right.cmp(&left).then_with(|| a.key.cmp(&b.key))
    });
    choices.retain(|c| {
        let cost = c.price.bytes::<MODE>();
        if cost > available || cost as u64 >= c.forecast() {
            return false;
        }
        available = if single { 0 } else { available - cost };
        true
    });
    materialize(input, choices)
}

fn materialize<const MODE: u8>(
    input: &[Triple],
    mut choices: Vec<Candidate>,
) -> Vec<Posting<MODE>> {
    choices.sort_unstable_by_key(|c| c.key);
    let keys: Vec<_> = choices.iter().map(|c| c.key).collect();
    let mut lists: Vec<_> = choices
        .iter()
        .map(|c| Posting::<MODE>::new(c.key, c.count, c.work, c.price.bytes::<MODE>()))
        .collect();
    let mut pending: Vec<_> = (0..lists.len())
        .map(|_| Vec::with_capacity(BLOCK))
        .collect();
    route(input, &keys, |i, s| {
        let block = &mut pending[i];
        block.push(s);
        if block.len() == BLOCK {
            lists[i].push_block(block);
            block.clear();
        }
    });
    for ((list, partial), candidate) in lists.iter_mut().zip(pending).zip(choices) {
        if !partial.is_empty() {
            list.push_block(&partial);
        }
        assert_eq!(list.rows(), candidate.count);
        assert_eq!(list.bytes(), candidate.price.bytes::<MODE>());
    }
    lists
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn filter_handles_large_directories_duplicates_and_collisions() {
        // Fold every third pair to a single slot, including entries on
        // both sides of the u8 boundary. Interleave unrelated pairs.
        let keys: Vec<_> = (1u64..=4_097)
            .map(|p| [p, if p % 3 == 0 { p.rotate_left(23) } else { 2 * p }])
            .collect();
        let mut rows = Vec::new();
        let mut want = Vec::new();
        for (i, &[p, o]) in keys.iter().enumerate() {
            let s = i as u64;
            rows.extend([[s, p, o], [s, p, o], [s, p, o + 1]]);
            want.push((i, s));
        }
        let mut got = Vec::new();
        route(&rows, &keys, |i, s| got.push((i, s)));
        assert_eq!(got, want);
    }
}

mod certificate;
pub(super) use certificate::certify;
