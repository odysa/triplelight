//! Temporary workspace for compressed filters. Each debit owns its
//! original pool's refund counter, even when a scan spans multiple pools.
use super::{Charge, DiskIndex, Pool, Reservation, tracing};
use crate::{disk_index::reader::TailRange, model::Perm};
use std::{io, iter, ops::Range, sync::OnceLock};

// Includes two nested 256 KiB coalescing buffers, both optional source
// windows, candidate and survivor masks, target ranges and frame scratch.
// Seven optional final frames add at most 7 × 256 × 16 payload bytes.
// Progressive restrict instead stages one frame and at most 1,024 runs
// of uncovered ranks. Each candidate word touches at most two neighbors.
// The optional read planner uses at most 2,048 states, each at most
// 72 bytes, with the frontier dropped before the target read buffer.
const BYTES: usize = 1 << 20;

#[derive(Clone, Copy, PartialEq, Eq)]
enum Policy {
    Local,
    Whole,
    Split,
}

fn policy() -> Policy {
    static POLICY: OnceLock<Policy> = OnceLock::new();
    *POLICY.get_or_init(|| match std::env::var("TL_PACKED_BORROW").as_deref() {
        Ok("1") => Policy::Whole,
        Ok("split") => Policy::Split,
        _ => Policy::Local,
    })
}

pub(super) fn lenders(indexes: &[Option<DiskIndex<3>>]) -> &[Option<DiskIndex<3>>] {
    if policy() == Policy::Local {
        &[]
    } else {
        indexes
    }
}

#[derive(Default)]
pub(super) struct Workspace([Option<Charge>; Perm::ALL.len()]);

impl DiskIndex<3> {
    /// A resident target pins only its posting. Charge the independent
    /// source read until the last callback has returned. Keep the normal
    /// read cap, clipped only by the total payload of small spans.
    pub(super) fn prepaid_source(
        &self,
        rows: Range<u64>,
    ) -> io::Result<Option<(TailRange<'static>, Charge)>> {
        let Some(pool) = &self.packed else {
            return Ok(None);
        };
        let (span, bytes) = self.posting_span(rows, usize::MAX)?;
        let grant = pool.reserve(bytes, Reservation::Scratch)?;
        if tracing() {
            let state = if grant.is_some() {
                "admitted"
            } else {
                "declined"
            };
            eprintln!("packed_source state={state} scratch={bytes}");
        }
        Ok(grant.map(|(charge, _)| (span, charge)))
    }

    /// Resolve the configured immutable orders to their own admission
    /// pools. The allocator below needs no index, codec or file access.
    pub(super) fn filter_workspace(
        owner: &Pool,
        indexes: &[Option<Self>],
    ) -> io::Result<Option<Workspace>> {
        let peers = indexes
            .iter()
            .flatten()
            .filter_map(|index| index.packed.as_deref());
        acquire(
            owner,
            peers,
            !indexes.is_empty() && policy() == Policy::Split,
        )
    }
}

fn acquire<'a>(
    owner: &'a Pool,
    peers: impl Iterator<Item = &'a Pool> + Clone,
    allow_split: bool,
) -> io::Result<Option<Workspace>> {
    // The owner is normally one of the supplied orders. Skip its second
    // occurrence, and always exhaust whole-pool choices before splitting.
    let pools = iter::once(owner).chain(peers.filter(|p| !std::ptr::eq(*p, owner)));
    for (i, pool) in pools.clone().enumerate() {
        if let Some((charge, _)) = pool.reserve(BYTES, Reservation::Scratch)? {
            let mut held = Workspace::default();
            held.0[0] = Some(charge);
            if tracing() {
                let source = if i == 0 { "local" } else { "borrowed" };
                eprintln!("packed_scratch source={source} requested={BYTES}");
            }
            return Ok(Some(held));
        }
    }
    let held = if allow_split { split(pools)? } else { None };
    if tracing() {
        let source = if held.is_some() { "split" } else { "declined" };
        eprintln!("packed_scratch source={source} requested={BYTES}");
    }
    Ok(held)
}

fn split<'a>(pools: impl Iterator<Item = &'a Pool>) -> io::Result<Option<Workspace>> {
    let mut held = Workspace::default();
    let (mut parts, mut owner, mut charged) = (0, 0, 0);
    // No pool lock survives reserve(). Retain only independent charges
    // and abort before opening any filter if their sum falls short.
    for (i, pool) in pools.take(held.0.len()).enumerate() {
        if let Some((charge, _)) = pool.reserve(BYTES - charged, Reservation::PartialScratch)? {
            if i == 0 {
                owner = charge.bytes;
            }
            charged += charge.bytes;
            held.0[parts] = Some(charge);
            parts += 1;
            if charged == BYTES {
                break;
            }
        }
    }
    let complete = charged == BYTES;
    if tracing() {
        let borrowed = charged - owner;
        let rollback = if complete { 0 } else { charged };
        eprintln!(
            "packed_split requested={BYTES} charged={charged} parts={parts} owner={owner} borrowed={borrowed} rollback={rollback}"
        );
    }
    Ok(complete.then_some(held))
}

#[cfg(test)]
mod tests;
