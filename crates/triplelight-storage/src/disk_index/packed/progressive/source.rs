//! Opportunistic source projections have lower priority than workspace
//! and ordinary target coverage. They share the same complete-owner proof.
mod commit;
use super::{
    BATCH_WORDS, BLOCK_ROWS, Coverage, Demand, DiskIndex, Key, MIN_ROWS, Policy, Reservation,
    Residents, TailRange, TermId, invalid, tracing,
};
use std::{
    io,
    ops::Range,
    sync::{Arc, OnceLock, atomic::Ordering},
};

#[derive(Clone, Copy, PartialEq)]
enum Capture {
    Off,
    Spare,
    Commit,
}

fn capture() -> Capture {
    static MODE: OnceLock<Capture> = OnceLock::new();
    *MODE.get_or_init(
        || match std::env::var("TL_PACKED_RETAIN_SOURCE").as_deref() {
            Ok("spare") if Policy::configured() == Policy::Immediate => Capture::Spare,
            Ok("commit") if Policy::configured() == Policy::Immediate => Capture::Commit,
            _ => Capture::Off,
        },
    )
}

pub(in crate::disk_index::packed) fn spare_enabled() -> bool {
    capture() != Capture::Off
}

/// The single batch merges adjacent fragments. Include returns the
/// selected subset so a deferred capture can keep its exact complement.
pub(in crate::disk_index::packed) trait SourceWords {
    fn include(&mut self, word: u64, bits: u64) -> io::Result<u64>;
    fn selected(&self) -> &[(u64, u64)];
}

pub(super) fn trace(state: &str, bytes: usize) {
    if tracing() {
        eprintln!("packed_source_cache state={state} bytes={bytes}");
    }
}

impl Residents {
    pub(super) fn idle_source(slot: &Option<Arc<Coverage>>) -> bool {
        slot.as_ref()
            .is_some_and(|v| v.spare.load(Ordering::Relaxed) && Arc::strong_count(v) == 1)
    }

    /// All new pins require this same lock. No weak references exist.
    /// Return the slot only after the last Arc and its debit have dropped.
    pub(super) fn retire_source(&mut self) -> Option<(usize, usize)> {
        let i = self.partial.iter().position(Self::idle_source)?;
        let bytes = self.partial[i].take()?.charge.bytes;
        trace("released", bytes);
        Some((i, bytes))
    }

    /// Never purge for an impossible all-or-nothing scratch or coverage
    /// request. Partial borrowing can use every free byte. Complete posting
    /// construction already evicts, so it should retire spare data first.
    pub(in crate::disk_index::packed) fn reclaim(
        &mut self,
        shortfall: usize,
        purpose: &Reservation,
    ) {
        let available = self
            .partial
            .iter()
            .filter(|p| Self::idle_source(p))
            .flatten()
            .map(|p| p.charge.bytes)
            .sum::<usize>();
        if available < shortfall
            && !matches!(
                purpose,
                Reservation::PartialScratch | Reservation::Posting(_)
            )
        {
            return;
        }
        let mut remaining = shortfall;
        while remaining != 0 {
            let Some((_, bytes)) = self.retire_source() else {
                break;
            };
            remaining = remaining.saturating_sub(bytes);
        }
    }
}

/// Exact prefix geometry established by the original endpoint probes,
/// before taking the intersection-specific subset of physical ranks.
pub(in crate::disk_index::packed) struct Source {
    full: Range<u64>,
    ends: [TermId; 2],
}

/// A single validated, prepaid physical read or its exact replacement.
struct Scan<'a> {
    index: &'a DiskIndex<3>,
    key: Key,
    rows: &'a Range<u64>,
    cap: usize,
    ranks: Range<usize>,
    first: u64,
    last: u64,
}

impl DiskIndex<3> {
    /// Confirm that the omitted ranks on each side cannot own a single
    /// bit inside the closed clipping interval. A word may straddle a seam.
    fn source_owners(
        &self,
        [a, b]: Key,
        full: &Range<u64>,
        rows: &Range<u64>,
        [low, high]: [TermId; 2],
    ) -> io::Result<Range<usize>> {
        let first = (rows.start / BLOCK_ROWS) as usize;
        let end = rows.end.div_ceil(BLOCK_ROWS) as usize;
        if first >= end
            || end > self.last_keys.len()
            || (rows.start > full.start && self.last_keys[first - 1] >= [a, b, low])
            || (rows.end < full.end && self.last_keys[end - 1] < [a, b, high])
        {
            return Err(invalid("uncovered source owner"));
        }
        Ok(first..end)
    }
}

impl Source {
    pub(in crate::disk_index::packed) fn selected(
        rows: &Range<u64>,
        lo: u64,
        hi: u64,
    ) -> Option<Self> {
        (rows.end - rows.start >= MIN_ROWS && spare_enabled()).then(|| Self {
            full: rows.clone(),
            ends: [TermId(lo), TermId(hi)],
        })
    }

    /// Return None only before generating candidates. On any missing rank,
    /// read the entire original granted span, including already known ranks.
    pub(in crate::disk_index::packed) fn fill(
        &self,
        index: &DiskIndex<3>,
        key: Key,
        span: &TailRange<'_>,
        bounds: [TermId; 2],
        check: &dyn Fn(),
        batch: &mut impl SourceWords,
    ) -> io::Result<Option<usize>> {
        let TailRange::All(rows, cap) = span else {
            return Err(invalid("filtered source span"));
        };
        if bounds[0] < self.ends[0] || bounds[1] > self.ends[1] || bounds[0] > bounds[1] {
            return Err(invalid("invalid source extent"));
        }
        let [first, last] = bounds.map(|x| x.0 >> 6);
        if last.saturating_sub(first) >= BATCH_WORDS as u64 {
            return Ok(None);
        }
        Coverage::validate(&self.full, rows, &[])?;
        let ranks = index.source_owners(key, &self.full, rows, bounds)?;
        let scan = Scan {
            index,
            key,
            rows,
            cap: *cap,
            ranks,
            first,
            last,
        };
        if capture() == Capture::Commit {
            return scan.deferred(&self.full, self.ends, bounds != self.ends, check, batch);
        }
        let Some(data) = index.admit_coverage(key, &self.full, Demand::Capture(self.ends, None))?
        else {
            trace("refused", 0);
            return Ok(None);
        };
        scan.immediate(data, check, batch).map(Some)
    }
}

impl Scan<'_> {
    fn complete(&self, data: &Coverage) -> bool {
        self.ranks.clone().all(|rank| {
            let (flags, bit) = data.flag(rank);
            flags.load(Ordering::Acquire) & bit != 0
        })
    }

    fn report(&self, complete: bool) {
        if tracing() {
            let frames = self.ranks.len();
            let state = if complete { "replay" } else { "capture" };
            eprintln!("packed_source_owners state={state} frames={frames}");
        }
    }

    fn replay(
        &self,
        data: &Coverage,
        check: &dyn Fn(),
        batch: &mut impl SourceWords,
    ) -> io::Result<usize> {
        self.report(true);
        for word in self.first..=self.last {
            if (word - self.first).is_multiple_of(64) {
                check();
            }
            let at = data
                .offset(word)
                .ok_or_else(|| invalid("source word outside mask"))?;
            let bits = data.masks[at].load(Ordering::Relaxed);
            if bits != 0 {
                // Adjacent owners may also have contributed to this
                // word. The caller clips to the proved bit interval.
                batch.include(word, bits)?;
            }
        }
        Ok(0)
    }

    fn immediate(
        mut self,
        data: Arc<Coverage>,
        check: &dyn Fn(),
        batch: &mut impl SourceWords,
    ) -> io::Result<usize> {
        if self.complete(&data) {
            return self.replay(&data, check, batch);
        }
        self.report(false);
        // The one-batch workspace already includes this staging frame.
        // It and the pin are gone before any target or output callback.
        let mut staging = Vec::with_capacity(BLOCK_ROWS as usize);
        let direct = self.index.fold_tail(
            self.key,
            TailRange::All(self.rows.clone(), self.cap),
            true,
            check,
            |frame| {
                let rank = self
                    .ranks
                    .next()
                    .ok_or_else(|| invalid("extra source fragment"))?;
                data.publish(rank, frame, &mut staging)?;
                for &(offset, bits) in &staging {
                    batch.include(data.base + offset as u64, bits)?;
                }
                Ok(())
            },
        )?;
        if self.ranks.next().is_some() {
            return Err(invalid("missing source fragment"));
        }
        Ok(direct)
    }
}
