//! Share validated frame masks across queries without publishing an incomplete
//! posting. Every live ID has exactly one possible owner frame. Mask bits are
//! meaningful only after that frame's release bit has been acquired.
mod source;
use super::{
    BATCH_WORDS, Charge, DiskIndex, Key, MIN_ROWS, Mode, Reservation, Residents, Shape, TermId,
    scratch, tracing, words,
};
use crate::disk_index::{
    BLOCK_ROWS, invalid,
    reader::{TailFrame, TailRange},
};
pub(super) use source::{Source, SourceWords, spare_enabled};
use std::{
    io,
    ops::Range,
    sync::{
        Arc, OnceLock,
        atomic::{AtomicBool, AtomicU64, Ordering},
    },
};

enum Space {
    Cached(Arc<Coverage>),
    Available,
    Full,
    Wait,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Policy {
    V5,
    Immediate,
    Second,
    Rank,
}

/// Capture uses the endpoints already proved by overlap discovery.
/// It cannot perform an extra read or count as a target demand.
#[derive(Clone, Copy)]
enum Demand<'a> {
    Target(Policy, &'a [Range<usize>]),
    Capture([TermId; 2], Option<u64>),
}

impl Demand<'_> {
    fn spare(self) -> bool {
        matches!(self, Self::Capture(..))
    }

    fn current(self, generation: u64) -> bool {
        !matches!(self, Self::Capture(_, Some(g)) if g != generation)
    }

    fn trace(self, state: &str, bytes: usize) {
        match self {
            Self::Target(policy, _) => policy.trace(state, bytes),
            Self::Capture(..) => source::trace(state, bytes),
        }
    }
}

impl Policy {
    fn configured() -> Self {
        static CHOICE: OnceLock<Policy> = OnceLock::new();
        *CHOICE.get_or_init(|| match std::env::var("TL_PACKED_REUSE").as_deref() {
            Ok("immediate") => Policy::Immediate,
            Ok("second") => Policy::Second,
            Ok("rank") => Policy::Rank,
            _ => Policy::V5,
        })
    }

    fn trace(self, state: &str, bytes: usize) {
        if tracing() {
            let mode = match self {
                Self::V5 => return,
                Self::Immediate => "immediate",
                Self::Second => "second",
                Self::Rank => "rank",
            };
            eprintln!("packed_admission mode={mode} state={state} bytes={bytes}");
        }
    }
}

/// Admission hints never convey data validity. In one immutable index
/// nonempty distinct two-term prefixes have disjoint row intervals, hence
/// distinct positive end ranks. Zero denotes an unused entry. The most
/// recent eight demands are included in the existing pool directory charge.
#[derive(Default)]
pub(super) struct History([(u64, usize); 8]);

impl History {
    fn ready(&mut self, mode: Policy, end: u64, windows: &[Range<usize>]) -> bool {
        if matches!(mode, Policy::V5 | Policy::Immediate) {
            return true;
        }
        let Some(first) = windows.first() else {
            return false;
        };
        let position = self.0.iter().position(|&(row, _)| row == end);
        let promote = position.is_some_and(|i| {
            let rank = self.0[i].1;
            mode == Policy::Second
                || windows
                    .get(windows.partition_point(|r| r.end <= rank))
                    .is_some_and(|r| r.contains(&rank))
        });
        let at = position.unwrap_or(self.0.len() - 1);
        self.0[..=at].rotate_right(1);
        self.0[0] = (end, first.start);
        promote
    }
}

impl Residents {
    fn pin(&self, key: Key, rows: &Range<u64>, spare: bool) -> io::Result<Option<Arc<Coverage>>> {
        let Some(hit) = self.partial.iter().flatten().find(|p| p.key == key) else {
            return Ok(None);
        };
        if hit.rows != *rows {
            return Err(invalid("changed coverage identity"));
        }
        if !spare && hit.spare.load(Ordering::Relaxed) {
            // Promotion and revocation both require this directory lock.
            hit.spare.store(false, Ordering::Relaxed);
            source::trace("promoted", hit.charge.bytes);
        }
        Ok(Some(hit.clone()))
    }

    fn request(&mut self, key: Key, rows: &Range<u64>, demand: Demand<'_>) -> io::Result<Space> {
        if !demand.current(self.generation()) {
            return Ok(Space::Full);
        }
        if let Some(hit) = self.pin(key, rows, demand.spare())? {
            return Ok(Space::Cached(hit));
        }
        if self.partial.iter().all(Option::is_some)
            && (demand.spare() || !self.partial.iter().any(Self::idle_source))
        {
            return Ok(Space::Full);
        }
        if let Demand::Target(mode, windows) = demand
            && !self.history.ready(mode, rows.end, windows)
        {
            return Ok(Space::Wait);
        }
        Ok(Space::Available)
    }

    fn admit(
        &mut self,
        fresh: Arc<Coverage>,
        generation: u64,
    ) -> io::Result<Option<Arc<Coverage>>> {
        if self.generation() != generation {
            return Ok(None);
        }
        let spare = fresh.spare.load(Ordering::Relaxed);
        if let Some(hit) = self.pin(fresh.key, &fresh.rows, spare)? {
            return Ok(Some(hit));
        }
        let slot = if let Some(empty) = self.partial.iter().position(Option::is_none) {
            empty
        } else if !spare && let Some((idle, _)) = self.retire_source() {
            idle
        } else {
            return Ok(None);
        };
        self.partial[slot] = Some(fresh.clone());
        Ok(Some(fresh))
    }
}

/// One immutable prefix. A rank bitmap and a dense mask have different
/// origins. Two neighboring frames may contribute to the same mask word.
pub(super) struct Coverage {
    key: Key,
    rows: Range<u64>,
    spare: AtomicBool,
    base: u64,
    covered: Vec<AtomicU64>,
    masks: Vec<AtomicU64>,
    charge: Charge,
}

fn zeros(words: usize) -> Option<Vec<AtomicU64>> {
    let mut values = Vec::new();
    values.try_reserve_exact(words).ok()?;
    if values.capacity() != words {
        return None;
    }
    values.resize_with(words, AtomicU64::default);
    Some(values)
}

impl Coverage {
    /// A clipped read may start or end in the middle of a frame only
    /// at the original prefix boundary. Every read rank then contributes
    /// all of its prefix rows, including bits outside the current request.
    fn validate(full: &Range<u64>, rows: &Range<u64>, windows: &[Range<usize>]) -> io::Result<()> {
        if rows.is_empty()
            || rows.start < full.start
            || rows.end > full.end
            || (rows.start != full.start && !rows.start.is_multiple_of(BLOCK_ROWS))
            || (rows.end != full.end && !rows.end.is_multiple_of(BLOCK_ROWS))
        {
            return Err(invalid("incomplete prefix owner"));
        }
        let mut next = (rows.start / BLOCK_ROWS) as usize;
        let end = rows.end.div_ceil(BLOCK_ROWS) as usize;
        for interval in windows {
            if interval.start < next || interval.is_empty() || interval.end > end {
                return Err(invalid("invalid coverage owner range"));
            }
            next = interval.end;
        }
        Ok(())
    }

    fn flag(&self, rank: usize) -> (&AtomicU64, u64) {
        let id = rank - (self.rows.start / BLOCK_ROWS) as usize;
        (&self.covered[id / 64], 1 << (id % 64))
    }

    fn offset(&self, word: u64) -> Option<usize> {
        word.checked_sub(self.base)
            .and_then(|i| usize::try_from(i).ok())
            .filter(|i| *i < self.masks.len())
    }

    fn publish(
        &self,
        rank: usize,
        frame: TailFrame<'_>,
        staging: &mut Vec<(usize, u64)>,
    ) -> io::Result<()> {
        // The direct decoder can discover an invalid offset *after* yielding
        // some words. Do not let even a single provisional bit escape.
        staging.clear();
        frame.words(|word, bits| {
            let index = self
                .offset(word)
                .ok_or_else(|| invalid("fragment outside dense span"))?;
            if staging.len() >= BLOCK_ROWS as usize {
                return Err(invalid("too many fragment words"));
            }
            staging.push((index, bits));
            Ok(())
        })?;
        for &(index, bits) in staging.iter() {
            self.masks[index].fetch_or(bits, Ordering::Relaxed);
        }
        let (flags, bit) = self.flag(rank);
        flags.fetch_or(bit, Ordering::Release);
        Ok(())
    }
}

/// The cache owns data only. A query binds that data to the exact
/// immutable index that can supply missing ranks, until the query ends.
pub(super) struct Target<'a> {
    index: &'a DiskIndex<3>,
    coverage: Arc<Coverage>,
}

impl DiskIndex<3> {
    fn coverage_pool(&self, count: u64, demand: Demand<'_>) -> Option<&super::Pool> {
        let pool = self.packed.as_deref()?;
        let projected =
            !matches!(demand, Demand::Target(Policy::V5, _)) && self.supports_projected_tail();
        (count >= MIN_ROWS
            && (self.supports_lanes() || projected)
            && !matches!(pool.shape, Shape::Sparse)
            && matches!(pool.mode, Mode::Reuse | Mode::Full))
        .then_some(pool)
    }

    /// Never allocate while holding the directory lock or displace a
    /// complete posting to start a speculative partial projection.
    fn admit_coverage(
        &self,
        key: Key,
        rows: &Range<u64>,
        demand: Demand<'_>,
    ) -> io::Result<Option<Arc<Coverage>>> {
        let count = rows.end - rows.start;
        let Some(pool) = self.coverage_pool(count, demand) else {
            return Ok(None);
        };
        let space = pool.resident()?.request(key, rows, demand)?;
        match space {
            Space::Cached(coverage) => {
                demand.trace("hit", 0);
                return Ok(Some(coverage));
            }
            Space::Wait => {
                demand.trace("deferred", 0);
                return Ok(None);
            }
            Space::Full => return Ok(None),
            Space::Available => {}
        }
        let [lo, hi] = match demand {
            Demand::Capture(bounds, _) => bounds,
            Demand::Target(_, _) => [self.get(rows.start)?[2], self.get(rows.end - 1)?[2]],
        };
        let Some((base, words)) = words::dense_span(lo, hi, count) else {
            return Ok(None);
        };
        let first = (rows.start / BLOCK_ROWS) as usize;
        let flags = (rows.end.div_ceil(BLOCK_ROWS) as usize - first).div_ceil(64);
        let Some(bytes) = words
            .checked_add(flags)
            .and_then(|n| n.checked_mul(size_of::<AtomicU64>()))
            .and_then(|n| n.checked_add(size_of::<Coverage>() + 64))
        else {
            return Ok(None);
        };
        let purpose = if demand.spare() {
            Reservation::Spare
        } else {
            Reservation::Coverage
        };
        let Some((charge, generation)) = pool.reserve(bytes, purpose)? else {
            return Ok(None);
        };
        if !demand.current(generation) {
            return Ok(None);
        }
        let (Some(covered), Some(masks)) = (zeros(flags), zeros(words)) else {
            return Ok(None);
        };
        let fresh = Arc::new(Coverage {
            key,
            rows: rows.clone(),
            spare: AtomicBool::new(demand.spare()),
            base,
            covered,
            masks,
            charge,
        });
        let selected = pool.resident()?.admit(fresh.clone(), generation)?;
        if let Some(chosen) = &selected {
            if Arc::ptr_eq(chosen, &fresh) {
                demand.trace("created", bytes);
            } else {
                demand.trace("raced", 0);
            }
        }
        Ok(selected)
    }
}

impl<'a> Target<'a> {
    #[cfg(test)]
    pub(super) fn open(
        index: &'a DiskIndex<3>,
        key: Key,
        rows: &Range<u64>,
    ) -> io::Result<Option<Self>> {
        Ok(index
            .admit_coverage(key, rows, Demand::Target(Policy::Immediate, &[]))?
            .map(|coverage| Self { index, coverage }))
    }

    pub(super) fn selected(
        index: &'a DiskIndex<3>,
        key: Key,
        rows: &Range<u64>,
        windows: &[Range<usize>],
    ) -> io::Result<Option<Self>> {
        Ok(index
            .admit_coverage(key, rows, Demand::Target(Policy::configured(), windows))?
            .map(|coverage| Self { index, coverage }))
    }

    /// Windows are sorted, disjoint and cover every candidate's owner. A
    /// concurrent reader may duplicate a read, but all writes are idempotent.
    /// Never inspect a mask for an ID whose owner is still unknown.
    pub(super) fn restrict(
        &self,
        candidates: &mut Vec<(u64, u64)>,
        rows: &Range<u64>,
        windows: &[Range<usize>],
        check: &dyn Fn(),
    ) -> io::Result<(usize, usize)> {
        let data = &self.coverage;
        Coverage::validate(&data.rows, rows, windows)?;
        let mut missing: Vec<Range<usize>> = Vec::new();
        let mut reads = 0;
        for interval in windows {
            for rank in interval.clone() {
                let (flags, bit) = data.flag(rank);
                if flags.load(Ordering::Acquire) & bit == 0 {
                    reads += 1;
                    if let Some(last) = missing.last_mut()
                        && last.end == rank
                    {
                        last.end += 1
                    } else {
                        if missing.is_empty() && scratch::by_role() {
                            // A run of k ranks has at most ceil(k/2)
                            // nonadjacent gaps. Each candidate word covers
                            // at most two consecutive ranks before merging.
                            let slots = windows.iter().map(|r| r.len().div_ceil(2)).sum::<usize>();
                            if slots > BATCH_WORDS {
                                return Err(invalid("excess coverage windows"));
                            }
                            missing.reserve_exact(slots);
                        }
                        missing.push(rank..rank + 1);
                    }
                }
            }
        }
        let mut direct = 0;
        if reads != 0 {
            let mut staging = Vec::with_capacity(BLOCK_ROWS as usize);
            let mut ranks = missing.iter().cloned().flatten();
            direct = self.index.fold_tail(
                data.key,
                TailRange::Filtered(rows.clone(), &missing),
                true,
                check,
                |frame| {
                    let rank = ranks.next().ok_or_else(|| invalid("extra fragment"))?;
                    data.publish(rank, frame, &mut staging)
                },
            )?;
            if ranks.next().is_some() {
                return Err(invalid("incomplete fragment read"));
            }
        }
        candidates.retain_mut(|(word, mask)| {
            let Some(i) = data.offset(*word) else {
                return false;
            };
            *mask &= data.masks[i].load(Ordering::Relaxed);
            *mask != 0
        });
        Ok((reads, direct))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn demand_and_repeated_rank_have_different_admission_conditions() {
        let mut history = History::default();
        let a = [2..4, 8..10];
        let b = [0..1, 3..5, 7..10];
        assert!(!history.ready(Policy::Rank, 8192, &a));
        assert!(!history.ready(Policy::Rank, 8192, &b)); // Rank 2 absent.
        assert!(!history.ready(Policy::Rank, 8192, &a)); // Rank 0 absent.
        assert!(history.ready(Policy::Rank, 8192, &[0..1, 2..4]));
        assert!(history.ready(Policy::Second, 8192, &a));
        assert!(!history.ready(Policy::Second, 4096, &[]));
        assert!(!history.ready(Policy::Second, 4096, &a));
        assert!(history.ready(Policy::Second, 4096, &b));
    }

    #[test]
    fn the_ninth_prefix_replaces_only_the_least_recent_hint() {
        let mut residents = Residents::default();
        let high = [usize::MAX - 3..usize::MAX - 2, usize::MAX - 1..usize::MAX];
        for end in 1..=8 {
            assert!(!residents.history.ready(Policy::Rank, end, &high));
        }
        assert!(residents.history.ready(Policy::Rank, 1, &high));
        assert!(!residents.history.ready(Policy::Rank, u64::MAX, &high));
        assert!(!residents.history.ready(Policy::Rank, 2, &high));
        assert!(residents.history.ready(Policy::Rank, 1, &high));
        residents.clear();
        assert!(!residents.history.ready(Policy::Rank, 1, &high));
    }
}
