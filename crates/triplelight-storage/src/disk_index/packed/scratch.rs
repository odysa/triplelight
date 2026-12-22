//! Temporary workspace for compressed filters. Each debit owns its
//! original pool's refund counter, even when a scan spans multiple pools.
mod window;

use super::{BATCH_WORDS, Charge, DiskIndex, Pool, Reservation, tracing};
use crate::{
    disk_index::{BLOCK_ROWS, reader::TailRange},
    model::Perm,
};
use std::{io, iter, ops::Range, sync::OnceLock};

// Includes two nested 256 KiB coalescing buffers, both optional source
// windows, candidate and survivor masks, target ranges and frame scratch.
// Seven optional final frames add at most 7 × 256 × 16 payload bytes.
// Progressive restrict instead stages one frame and at most 1,024 runs
// of uncovered ranks. Each candidate word touches at most two neighbors.
// The optional read planner uses at most 2,048 states, each at most
// 72 bytes, with the frontier dropped before the target read buffer.
const BYTES: usize = 1 << 20;

#[derive(Clone, Copy, Eq, PartialEq)]
enum Sizing {
    Fixed,
    Roles,
    Single,
}

fn sizing() -> Sizing {
    static CHOICE: OnceLock<Sizing> = OnceLock::new();
    *CHOICE.get_or_init(|| match std::env::var("TL_PACKED_SCRATCH").as_deref() {
        Ok("roles") => Sizing::Roles,
        Ok("single") => Sizing::Single,
        _ => Sizing::Fixed,
    })
}

pub(super) fn by_role() -> bool {
    sizing() != Sizing::Fixed
}

/// Exact positive source cardinality bounds the number of nonempty words.
/// A single batch never invokes its targets until the source reader returns.
#[derive(Clone, Copy)]
pub(super) enum Batching {
    Rolling,
    Single(usize),
}

impl Batching {
    fn for_source(words: u64, targets: usize) -> Self {
        if sizing() == Sizing::Single && targets != 0 && (1..=BATCH_WORDS as u64).contains(&words) {
            Self::Single(words as usize)
        } else {
            Self::Rolling
        }
    }

    pub(super) fn slots(self) -> usize {
        match self {
            Self::Rolling => BATCH_WORDS,
            Self::Single(n) => n,
        }
    }
}

/// A batch keeps one mask, survivor and target range per candidate
/// word. Targets execute sequentially, so only their largest read is
/// simultaneous with the source. Carry keeps up to one frame per
/// target. Progressive instead stages one frame and the missing runs.
fn filter_bytes(
    batching: Batching,
    source: usize,
    reads: impl ExactSizeIterator<Item = usize>,
) -> usize {
    let count = reads.len();
    let Some(target) = reads.max() else {
        return source;
    };
    let runs = batching.slots() * size_of::<Range<usize>>();
    let masks = batching.slots() * (size_of::<(u64, u64)>() + size_of::<u64>());
    let frame = BLOCK_ROWS as usize * size_of::<(u64, u64)>();
    match batching {
        Batching::Rolling => source + target + runs + masks + (count * frame).max(runs + frame),
        Batching::Single(words) => {
            // A final batch has no seam to carry. Progressive coverage may
            // still hold a checked frame and one missing run per word.
            let fixed = runs + masks + runs + frame;
            if tracing() {
                eprintln!(
                    "packed_batch words={words} source={source} target={target} fixed={fixed}"
                );
            }
            source.max(target) + fixed
        }
    }
}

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
    pub(super) fn filter_workspace<'a>(
        &self,
        rows: Range<u64>,
        word_limit: u64,
        owner: &Pool,
        indexes: &[Option<Self>],
        targets: impl ExactSizeIterator<Item = (&'a Self, &'a Range<u64>)>,
    ) -> io::Result<Option<(Workspace, TailRange<'static>, Batching)>> {
        // Both row count and a certified closed interval limit the number
        // of nonempty source words. The batch enforces this bound on push.
        let batching = Batching::for_source((rows.end - rows.start).min(word_limit), targets.len());
        let (span, bytes) = if by_role() {
            let (span, source) = self.posting_span(rows, usize::MAX)?;
            let bytes = filter_bytes(
                batching,
                source,
                targets.map(|(index, rows)| index.filtered_workspace(rows)),
            );
            if matches!(batching, Batching::Rolling)
                && indexes.is_empty()
                && policy() == Policy::Local
                && self.supports_lanes()
                && !self.projected
                && let Some(floor) = window::floor()
            {
                return Ok(window::grant(owner, span, bytes, floor)?
                    .map(|(hold, funded)| (hold, funded, batching)));
            }
            if tracing() && matches!(batching, Batching::Rolling) {
                let other = bytes - source;
                eprintln!("packed_roles source={source} targets={other}");
            }
            (span, bytes)
        } else {
            (rows.into(), BYTES)
        };
        let peers = indexes
            .iter()
            .flatten()
            .filter_map(|index| index.packed.as_deref());
        let granted = acquire(
            owner,
            peers,
            !indexes.is_empty() && policy() == Policy::Split,
            bytes,
        )?;
        Ok(granted.map(|guard| (guard, span, batching)))
    }
}

fn acquire<'a>(
    owner: &'a Pool,
    peers: impl Iterator<Item = &'a Pool> + Clone,
    allow_split: bool,
    bytes: usize,
) -> io::Result<Option<Workspace>> {
    // The owner is normally one of the supplied orders. Skip its second
    // occurrence, and always exhaust whole-pool choices before splitting.
    let pools = iter::once(owner).chain(peers.filter(|p| !std::ptr::eq(*p, owner)));
    for (i, pool) in pools.clone().enumerate() {
        if let Some((charge, _)) = pool.reserve(bytes, Reservation::Scratch)? {
            let mut held = Workspace::default();
            held.0[0] = Some(charge);
            if tracing() {
                let source = if i == 0 { "local" } else { "borrowed" };
                eprintln!("packed_scratch source={source} requested={bytes}");
            }
            return Ok(Some(held));
        }
    }
    let held = if allow_split {
        split(pools, bytes)?
    } else {
        None
    };
    if tracing() {
        let source = if held.is_some() { "split" } else { "declined" };
        eprintln!("packed_scratch source={source} requested={bytes}");
    }
    Ok(held)
}

fn split<'a>(pools: impl Iterator<Item = &'a Pool>, bytes: usize) -> io::Result<Option<Workspace>> {
    let mut held = Workspace::default();
    let (mut parts, mut owner, mut charged) = (0, 0, 0);
    // No pool lock survives reserve(). Retain only independent charges
    // and abort before opening any filter if their sum falls short.
    for (i, pool) in pools.take(held.0.len()).enumerate() {
        if let Some((charge, _)) = pool.reserve(bytes - charged, Reservation::PartialScratch)? {
            if i == 0 {
                owner = charge.bytes;
            }
            charged += charge.bytes;
            held.0[parts] = Some(charge);
            parts += 1;
            if charged == bytes {
                break;
            }
        }
    }
    let complete = charged == bytes;
    if tracing() {
        let borrowed = charged - owner;
        let rollback = if complete { 0 } else { charged };
        eprintln!(
            "packed_split requested={bytes} charged={charged} parts={parts} owner={owner} borrowed={borrowed} rollback={rollback}"
        );
    }
    Ok(complete.then_some(held))
}

#[cfg(test)]
mod tests;
