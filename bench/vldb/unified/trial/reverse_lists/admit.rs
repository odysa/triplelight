//! No workload input. Only exact heavy runs survive the terminal sample.
//! Rank by estimated logical bytes saved per persistent byte, never by
//! query frequency. A long run may still be rejected or lose a budget tie.
use super::posting::{Posting, Price, BLOCK};
use super::FRAME;
use crate::contract::{Index, Triple, Work};
use crate::succinct::Relation;
use std::num::NonZeroUsize;

const CELLS: usize = 128;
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
    const MULTIPLE: u8 = u8::MAX;
    let mut table = [0u8; 4096];
    let slot = |[p, o]: [u64; 2]| {
        ((p.rotate_left(23) ^ o).wrapping_mul(0x9e37_79b9_7f4a_7c15) >> 52) as usize
    };
    for (i, &key) in keys.iter().enumerate() {
        let bucket = &mut table[slot(key)];
        *bucket = if *bucket == 0 {
            (i + 1) as u8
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

pub(super) fn choose<const PACK: bool>(
    base: &Relation,
    input: &[Triple],
    cap: usize,
) -> Vec<Posting<PACK>> {
    let Some(mut available) = cap.checked_sub(FRAME) else {
        return Vec::new();
    };
    let size = base.count(OPS, &[], &mut Work::default()) as usize;
    let step = size.div_ceil(CELLS).max(BLOCK);
    let keys = base.reverse_candidates(NonZeroUsize::new(step).unwrap(), &mut Work::default());
    let mut choices: Vec<_> = keys
        .unwrap_or_default()
        .into_iter()
        .filter_map(|key| Candidate::probe(base, key, step))
        .collect();
    let keys: Vec<_> = choices.iter().map(|c| c.key).collect();
    route(input, &keys, |i, s| choices[i].price.append::<PACK>(s));
    // Compare the unrounded ratios by cross-multiplication. Subtracting
    // the serialized price from both forecasts does not change this order.
    choices.sort_unstable_by(|a, b| {
        let left = u128::from(a.forecast()) * b.price.bytes::<PACK>() as u128;
        let right = u128::from(b.forecast()) * a.price.bytes::<PACK>() as u128;
        right.cmp(&left).then_with(|| a.key.cmp(&b.key))
    });
    choices.retain(|c| {
        let cost = c.price.bytes::<PACK>();
        if cost > available || cost as u64 >= c.forecast() {
            return false;
        }
        available -= cost;
        true
    });
    choices.sort_unstable_by_key(|c| c.key);
    let keys: Vec<_> = choices.iter().map(|c| c.key).collect();
    let mut lists: Vec<_> = choices
        .iter()
        .map(|c| Posting::<PACK>::new(c.key, c.count, c.work, c.price.bytes::<PACK>()))
        .collect();
    let mut pending = vec![Vec::with_capacity(BLOCK); lists.len()];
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
        assert_eq!(list.bytes(), candidate.price.bytes::<PACK>());
    }
    lists
}
