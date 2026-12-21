//! Lookup and compatibility checks on retained packed run bytes.
//! No ID vector is constructed before a compatible pair is established.
use super::{Ordered, Ring, reader};
use crate::limits::spill::{Replay, packed::Plan};
use crate::{MemoryBudget, storage_failure};

/// Free bytes gained relative to a decoded table, net of any extra
/// reader bytes. If the decoded table cannot even be opened, there is
/// no feasible flat continuation to protect.
fn credit(free: u64, payload_saved: u128) -> u64 {
    let Ok(saved) = u64::try_from(payload_saved) else {
        return 0;
    };
    let Some(decoded_free) = free.checked_sub(saved) else {
        return 0;
    };
    saved - (super::reader_window(free) - super::reader_window(decoded_free))
}

pub(super) fn join<const TRIAL: bool>(
    budget: &MemoryBudget,
    key: &[usize],
    width: usize,
    count: u64,
    plan: &Plan<'_>,
    replay: Option<&Replay<'_>>,
    flipped: bool,
    protect_prefix: bool,
    output: &mut Ordered<'_>,
    check: &impl Fn(),
) -> bool {
    let count = usize::try_from(count).unwrap_or_else(|_| budget.oversized_workspace());
    let bytes = plan.bytes();
    let mut ring = Ring::new(budget, key, count, bytes as u128);
    let margin = protect_prefix.then(|| {
        credit(
            budget.available(),
            count as u128 * width as u128 * 8 - bytes as u128,
        )
    });
    let (read, _reader) = reader(budget, width);
    let index = plan
        .load(read, check, replay, |offset, row| {
            let bucket = ring.bucket(|i| row.code(i));
            ring.insert(bucket, offset);
        })
        .unwrap_or_else(|e| storage_failure(e));
    budget.retained_index(bytes);
    let mut visits = 0usize;
    plan.visit(read, check, replay, |a| {
        let bucket = ring.bucket(|i| a.code(i));
        for (_, offset) in ring.chain(bucket) {
            if visits.is_multiple_of(4096) {
                check()
            }
            visits = visits.wrapping_add(1);
            let b = index.get(offset);
            if !key.iter().all(|&i| a.code(i) == b.code(i)) {
                continue;
            }
            if let Some(row) = index.merge(a, b) {
                let (left, right) = if flipped {
                    (b.seq(), a.seq())
                } else {
                    (a.seq(), b.seq())
                };
                if !output.append::<TRIAL>(left, right, row, margin, replay) {
                    return false;
                }
            }
        }
        true
    })
    .unwrap_or_else(|e| storage_failure(e))
}
