//! Opt-in compatible-mapping joins over a pair of partitioned runs.
//! Retain the smaller side as flat IDs or packed file bytes. Sequence
//! tags restore the original order even when the build side changes.
mod ordered;
mod retained;
#[cfg(test)]
mod tests;

use super::merge_compatible;
use crate::id_hash::IdState;
use crate::limits::{
    over_budget,
    spill::{self, Spill},
};
use crate::model::TermId;
use crate::{MemoryBudget, Reservation, Row, storage_failure};
use ordered::Ordered;
use std::hash::{BuildHasher, Hasher};

fn checked_bytes(budget: &MemoryBudget, bytes: u128) -> u64 {
    if bytes > isize::MAX as u128 {
        budget.oversized_workspace()
    }
    bytes as u64
}

fn charge(budget: &MemoryBudget, bytes: u128) -> Reservation<'_> {
    budget
        .try_charge(checked_bytes(budget, bytes))
        .unwrap_or_else(|e| over_budget(e))
}

const END: usize = usize::MAX;

/// Both representations use the same ring order. A flat entry names
/// its input ordinal, a packed entry its offset in the retained file.
struct Ring<'a> {
    keys: &'a [usize],
    seed: IdState,
    tails: Vec<usize>,
    links: Vec<(u64, usize)>,
    _held: Reservation<'a>,
}

fn ring_shape(n: usize) -> Option<(usize, u128)> {
    let buckets = n.checked_next_power_of_two()?;
    let headers = buckets as u128 * size_of::<usize>() as u128
        + n as u128 * size_of::<(u64, usize)>() as u128;
    Some((buckets, headers))
}

impl<'a> Ring<'a> {
    fn new(budget: &'a MemoryBudget, keys: &'a [usize], n: usize, payload: u128) -> Self {
        let (buckets, headers) = ring_shape(n).unwrap_or_else(|| budget.oversized_workspace());
        let held = charge(budget, headers + payload);
        Self {
            keys,
            seed: IdState::default(),
            tails: vec![END; buckets],
            links: Vec::with_capacity(n),
            _held: held,
        }
    }

    fn bucket(&self, mut at: impl FnMut(usize) -> u64) -> usize {
        let mut h = self.seed.build_hasher();
        for &i in self.keys {
            h.write_u64(at(i));
        }
        h.finish() as usize & (self.tails.len() - 1)
    }

    fn insert(&mut self, slot: usize, token: u64) {
        // Inserting after the old tail and advancing it preserves
        // the file order even for keys that share a bucket.
        let i = self.links.len();
        let tail = std::mem::replace(&mut self.tails[slot], i);
        let first = if tail == END {
            i
        } else {
            std::mem::replace(&mut self.links[tail].1, i)
        };
        self.links.push((token, first));
    }

    /// Return collisions too so long chains cannot block cancellation.
    fn chain(&self, slot: usize) -> impl Iterator<Item = (usize, u64)> {
        let last = self.tails[slot];
        let mut i = if last == END { END } else { self.links[last].1 };
        std::iter::from_fn(move || {
            if i == END {
                return None;
            }
            let index = i;
            let (token, next) = self.links[i];
            i = if i == last { END } else { next };
            Some((index, token))
        })
    }
}

struct Index<'a> {
    ids: Vec<TermId>,
    ring: Ring<'a>,
}

impl<'a> Index<'a> {
    fn new(budget: &'a MemoryBudget, keys: &'a [usize], n: u64, width: usize) -> Self {
        let n = usize::try_from(n).unwrap_or_else(|_| budget.oversized_workspace());
        let cells = n
            .checked_mul(width)
            .unwrap_or_else(|| budget.oversized_workspace());
        let ring = Ring::new(budget, keys, n, cells as u128 * size_of::<TermId>() as u128);
        Self {
            ids: Vec::with_capacity(cells),
            ring,
        }
    }

    fn insert(&mut self, seq: u64, row: &[TermId]) {
        let slot = self.ring.bucket(|i| row[i].0);
        self.ring.insert(slot, seq);
        self.ids.extend_from_slice(row);
    }

    fn chain(&self, row: &[TermId]) -> impl Iterator<Item = (u64, &[TermId])> {
        let width = row.len();
        let slot = self.ring.bucket(|i| row[i].0);
        self.ring.chain(slot).map(move |(index, seq)| {
            let start = index * width;
            (seq, &self.ids[start..start + width])
        })
    }
}

// Both representations keep the same conservative reader charge.
// This isolates the payload choice from changes to admission policy.
fn reader_buffer(bytes: u128) -> u128 {
    bytes.clamp(4096, 65536)
}
fn reader_window(free: u64) -> u64 {
    reader_buffer(free as u128 / 8) as u64
}

fn reader_fixed(width: usize) -> u128 {
    let row = 24 + width as u128 * size_of::<TermId>() as u128;
    8 * (width as u128 + 1) + 2 * row
}

/// Smallest remaining budget F with F ≥ fixed + clamp(⌊F/8⌋).
/// On the linear segment solve ⌈7F/8⌉ ≥ fixed and clamp the buffer.
fn minimum_reader(width: usize) -> u128 {
    let fixed = reader_fixed(width);
    fixed + reader_buffer((fixed - 1) / 7)
}

fn reader(budget: &MemoryBudget, width: usize) -> (usize, Reservation<'_>) {
    let read = reader_window(budget.available()) as usize;
    let held = charge(budget, read as u128 + reader_fixed(width));
    (read, held)
}

/// A failed candidate remains private scratch. Success transfers that
/// exact allocation to Ordered and leaves no extra output-sized copy.
struct Candidate {
    scratch: Option<Row>,
}

impl Candidate {
    fn new(reuse: bool) -> Self {
        Self {
            scratch: reuse.then(Vec::new),
        }
    }

    fn merge(&mut self, left: &[TermId], right: &[TermId]) -> Option<Row> {
        let Some(row) = &mut self.scratch else {
            return merge_compatible(left, right);
        };
        row.clear();
        row.reserve_exact(left.len());
        row.extend_from_slice(left);
        if crate::join::extend_compatible(row, right) {
            Some(std::mem::take(row))
        } else {
            None
        }
    }
}

fn visit(
    run: &Spill,
    part: usize,
    buffer: usize,
    reuse: bool,
    check: &impl Fn(),
    mut accept: impl FnMut(u64, &[TermId]),
) {
    if reuse {
        return run
            .scan(part, buffer, check, accept)
            .unwrap_or_else(|e| storage_failure(e));
    }
    let records = run
        .read(part, buffer)
        .unwrap_or_else(|e| storage_failure(e));
    for (i, record) in records.enumerate() {
        if i.is_multiple_of(4096) {
            check()
        }
        let (seq, row) = record.unwrap_or_else(|e| storage_failure(e));
        accept(seq, &row);
    }
}

pub(super) fn join(
    budget: &MemoryBudget,
    width: usize,
    key: &[usize],
    left: Vec<Row>,
    right: Vec<Row>,
    check: impl Fn(),
) -> Vec<Row> {
    check();
    let row = checked_bytes(budget, 24 + width as u128 * size_of::<TermId>() as u128) as u128;
    let bytes = checked_bytes(budget, (left.len() as u128 + right.len() as u128) * row);
    let (parts, buffer) = spill::partitions_for(bytes, budget.available());
    // Two retained vectors of per-file counts and the key projection.
    let _metadata = charge(
        budget,
        (2 * parts * size_of::<u64>() + std::mem::size_of_val(key)) as u128,
    );
    let (l, r) = {
        let _writer = charge(budget, Spill::write_workspace(budget, width, parts, buffer));
        let seed = std::hash::RandomState::new();
        let write = |rows: Vec<Row>| {
            let records = rows.iter().enumerate().map(|(seq, row)| {
                (
                    spill::partition(&seed, key, row, parts),
                    seq as u64,
                    row.as_slice(),
                )
            });
            Spill::write_join(budget, width, (parts, buffer), records, &check)
                .unwrap_or_else(|e| storage_failure(e))
        };
        (write(left), write(right))
    };
    probe_pairs(budget, width, key, &l, &r, true, check)
}

fn probe_pairs(
    budget: &MemoryBudget,
    width: usize,
    key: &[usize],
    l: &Spill,
    r: &Spill,
    protect_prefix: bool,
    check: impl Fn(),
) -> Vec<Row> {
    let parts = l.files();
    // If just one pair can contribute and the left side is probed,
    // the ring order already yields lexicographic sequence pairs.
    let mut common = (0..parts).filter(|&p| l.rows(p) != 0 && r.rows(p) != 0);
    let first = common.next();
    let last = common.next_back().or(first);
    let direct = match first {
        Some(p) if Some(p) == last && l.rows(p) >= r.rows(p) => {
            Some(l.rows(p) as u128 * r.rows(p) as u128)
        }
        _ => None,
    };
    let (reuse_reader, reuse_merge) = budget.join_scratch();
    let mut output = Ordered::new(budget, direct);
    for p in 0..parts {
        check();
        let (left, right) = (l.rows(p), r.rows(p));
        let count = left.min(right);
        if count == 0 {
            continue;
        }
        let flipped = left < right;
        let (build, probe) = if flipped { (l, r) } else { (r, l) };
        let protect = protect_prefix && Some(p) != last;
        let packed = if budget.try_packed_index() {
            let plan = spill::packed::Plan::measure(build, probe, p)
                .unwrap_or_else(|e| storage_failure(e));
            budget.index_decision(plan.is_some());
            plan
        } else {
            None
        };
        output.begin_pair(
            width,
            (
                count,
                left.max(right),
                packed.as_ref().map(|plan| plan.bytes()),
            ),
            (p + 1..parts).map(|f| {
                let left = l.extent(f);
                let right = r.extent(f);
                if left.0 < right.0 { left } else { right }
            }),
            &check,
        );
        if let Some(plan) = packed {
            retained::join(
                budget,
                key,
                width,
                count,
                plan,
                flipped,
                protect,
                &mut output,
                &check,
            );
            continue;
        }
        let mut index = Index::new(budget, key, count, width);
        // One buffered reader + record bytes, one decoded row, one
        // transient compatible mapping. Build and probe readers never overlap.
        let (read, _reader) = reader(budget, width);
        visit(build, p, read, reuse_reader, &check, |seq, ids| {
            index.insert(seq, ids)
        });
        let mut candidate = Candidate::new(reuse_merge);
        let mut visits = 0usize;
        visit(probe, p, read, reuse_reader, &check, |seq, a| {
            for (other, b) in index.chain(a) {
                if visits.is_multiple_of(4096) {
                    check()
                }
                visits = visits.wrapping_add(1);
                if !key.iter().all(|&i| a[i] == b[i]) {
                    continue;
                }
                let (left, right) = if flipped {
                    ((other, b), (seq, a))
                } else {
                    ((seq, a), (other, b))
                };
                if let Some(merged) = candidate.merge(left.1, right.1) {
                    output.push(left.0, right.0, merged, protect.then_some(0));
                }
            }
        });
    }
    output.finish(check)
}
