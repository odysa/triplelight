//! Opt-in query-side tail projections. Each immutable index lends a
//! bounded part of its existing block-cache share. Only complete postings
//! serve ordinary probes. Selective filters may reuse validated frame masks.
//! Wrapped probes can pin a resident projection but cannot trigger scans.
mod certificates;
mod filter;
mod progressive;
mod runs;
mod scratch;
mod words;

use super::DiskIndex;
use crate::{Probe, model::TermId};
use runs::Runs;
use std::{
    io,
    ops::Range,
    sync::{
        Arc, Mutex, MutexGuard, OnceLock,
        atomic::{AtomicU64, AtomicUsize, Ordering},
    },
};
use words::Words;

const LISTS: usize = 8;
const BATCH_WORDS: usize = 1024;
const SLOTS: usize = 32;
// The selective filter and progressive coverage retain their own
// 512-row threshold. Only full posting construction is tunable.
const MIN_ROWS: u64 = 512;
type Key = [TermId; 2];

#[derive(Clone, Copy, PartialEq, Eq)]
enum Mode {
    Decoded,
    Stream,
    Reuse,
    Full,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Shape {
    Dense,
    Sparse,
    Adaptive,
}

enum Layout {
    Dense(words::Layout),
    Sparse(runs::Layout),
}

impl Layout {
    fn bytes(&self) -> Option<usize> {
        match self {
            Self::Dense(l) => l.bytes(),
            Self::Sparse(l) => l.bytes(),
        }
    }
}

enum Tail {
    Dense(Words),
    Sparse(Runs),
}

impl Tail {
    fn len(&self) -> u64 {
        match self {
            Self::Dense(v) => v.len(),
            Self::Sparse(v) => v.len(),
        }
    }

    fn seek(&self, x: TermId) -> Option<TermId> {
        match self {
            Self::Dense(v) => v.seek(x),
            Self::Sparse(v) => v.seek(x),
        }
    }

    fn contains(&self, x: TermId) -> bool {
        match self {
            Self::Dense(v) => v.contains(x),
            Self::Sparse(v) => v.seek(x) == Some(x),
        }
    }

    fn visit(&self, emit: &mut dyn FnMut(TermId)) {
        match self {
            Self::Dense(v) => v.visit(emit),
            Self::Sparse(v) => v.visit(emit),
        }
    }

    fn common<'a>(
        lists: impl Iterator<Item = &'a Self>,
        check: &dyn Fn(),
        emit: Option<&mut dyn FnMut(TermId)>,
    ) -> u64 {
        let (mut masks, mut runs) = (Vec::new(), Vec::new());
        for list in lists {
            match list {
                Self::Dense(v) => masks.push(v),
                Self::Sparse(v) => runs.push(v),
            }
        }
        if runs.is_empty() {
            Words::common(&masks, check, emit)
        } else {
            Runs::common(&mut runs, &masks, check, emit)
        }
    }
}

#[derive(PartialEq, Eq)]
enum Reservation {
    Posting(usize),
    Coverage,
    Spare,
    Scratch,
    SourceScratch(usize),
    PartialScratch,
}

struct Charge {
    available: Arc<AtomicUsize>,
    bytes: usize,
}

impl Charge {
    /// Once the reader and builders have returned, only the posting's
    /// retained payload remains. Earlier exits drop the whole charge.
    fn keep(&mut self, retained: usize) {
        let transient = self.bytes - retained;
        self.bytes = retained;
        self.available.fetch_add(transient, Ordering::Relaxed);
    }
}

impl Drop for Charge {
    fn drop(&mut self) {
        self.available.fetch_add(self.bytes, Ordering::Relaxed);
    }
}

struct Posting {
    prefix: Key,
    tail: Tail,
    _charge: Charge,
}

impl Posting {
    fn trace_hit(&self) {
        trace("hit", &self.tail, self._charge.bytes, 0);
    }
}

// A one-bit negative filter keeps probes on unrelated keys away from
// the lock. Stale positives after eviction are harmless and cleared
// at each publish. A stale negative uses the ordinary cursor.
fn flag([x, y]: Key) -> u64 {
    1u64 << ((x.0.wrapping_mul(0x9e3779b97f4a7c15) ^ y.0.wrapping_mul(0xc2b2ae3d27d4eb4f)) >> 58)
}

#[derive(Default)]
struct Residents {
    slots: [Option<Arc<Posting>>; SLOTS],
    partial: [Option<Arc<progressive::Coverage>>; SLOTS],
    history: progressive::History,
    checked: Option<Arc<certificates::Checked>>,
    hand: usize,
    generation: u64,
}

impl Residents {
    fn get(&self, key: Key) -> Option<Arc<Posting>> {
        self.slots
            .iter()
            .flatten()
            .find(|p| p.prefix == key)
            .cloned()
    }

    fn clear(&mut self) {
        self.slots.fill(None);
        self.partial.fill(None);
        self.history = progressive::History::default();
        self.checked = None;
        self.generation = self.generation.wrapping_add(1);
    }

    fn generation(&self) -> u64 {
        self.generation
    }

    fn publish(&mut self, posting: Arc<Posting>, generation: u64) -> Arc<Posting> {
        if generation == self.generation {
            if let Some(winner) = self.get(posting.prefix) {
                return winner;
            }
            if let Some(i) = self
                .slots
                .iter()
                .position(Option::is_none)
                .or_else(|| self.retire())
            {
                self.slots[i] = Some(posting.clone());
            }
        }
        posting
    }

    fn filter(&self) -> u64 {
        self.slots
            .iter()
            .flatten()
            .fold(0, |m, p| m | flag(p.prefix))
    }

    // Prefer idle coverage over complete postings. Neither can be
    // evicted while a query holds an Arc.
    fn evict(&mut self) -> bool {
        if let Some(slot) = self
            .partial
            .iter_mut()
            .find(|p| p.as_ref().is_some_and(|v| Arc::strong_count(v) == 1))
        {
            *slot = None;
            true
        } else if self.checked.as_ref().is_some_and(|p| Arc::strong_count(p) == 1) {
            self.checked = None;
            true
        } else {
            self.retire().is_some()
        }
    }

    // Evict only an unpinned projection. Its reservation lives with
    // the allocation even across a concurrent clear or cancelled pass.
    fn retire(&mut self) -> Option<usize> {
        let i = (0..SLOTS).map(|d| (self.hand + d) % SLOTS).find(|&i| {
            self.slots[i]
                .as_ref()
                .is_some_and(|p| Arc::strong_count(p) == 1)
        })?;
        self.slots[i] = None;
        self.hand = (i + 1) % SLOTS;
        Some(i)
    }
}

pub(super) struct Pool {
    mode: Mode,
    shape: Shape,
    posting_floor: u16,
    limit: usize,
    available: Arc<AtomicUsize>,
    residents: Mutex<Residents>,
    keys: AtomicU64,
}

fn posting_floor(value: Option<&str>) -> u16 {
    value
        .and_then(|text| text.parse().ok())
        .filter(|rows| (32..=MIN_ROWS as u16).contains(rows))
        .unwrap_or(MIN_ROWS as u16)
}

impl Pool {
    pub(super) fn open(capacity: &mut usize, group_size: usize) -> Option<Box<Self>> {
        let mode = match std::env::var("TL_PACKED_TAIL").as_deref() {
            Ok("decoded") => Mode::Decoded,
            Ok("stream") => Mode::Stream,
            Ok("reuse") => Mode::Reuse,
            Ok("full") => Mode::Full,
            _ => return None,
        };
        let shape = match std::env::var("TL_PACKED_LAYOUT").as_deref() {
            Ok("sparse") => Shape::Sparse,
            Ok("adaptive") => Shape::Adaptive,
            _ => Shape::Dense,
        };
        // Sacrifice whole groups of decoded blocks across all shards.
        // Preserve capacity on tiny caches where this would be too coarse.
        let groups = (*capacity / 16).min((32 << 20) / group_size);
        let limit = (groups * group_size).checked_sub(size_of::<Self>() + 64)?;
        *capacity -= groups;
        if tracing() {
            eprintln!(
                "packed_pool bytes={} directory={} posting_header={} slots={SLOTS}",
                groups * group_size,
                size_of::<Self>() + 64,
                size_of::<Posting>() + 64
            );
        }
        let mut pool = Self::new(mode, shape, limit);
        pool.posting_floor = posting_floor(std::env::var("TL_PACKED_MIN_ROWS").ok().as_deref());
        Some(Box::new(pool))
    }

    fn new(mode: Mode, shape: Shape, limit: usize) -> Self {
        Self {
            mode,
            shape,
            posting_floor: MIN_ROWS as u16,
            limit,
            available: Arc::new(AtomicUsize::new(limit)),
            residents: Mutex::default(),
            keys: AtomicU64::default(),
        }
    }

    fn resident(&self) -> io::Result<MutexGuard<'_, Residents>> {
        self.residents
            .lock()
            .map_err(|_| io::Error::other("packed tail lock poisoned"))
    }

    pub(super) fn clear(&self) -> io::Result<()> {
        let mut entries = self.resident()?;
        entries.clear();
        self.keys.store(0, Ordering::Relaxed);
        Ok(())
    }

    fn lookup(&self, key: Key) -> io::Result<Option<Arc<Posting>>> {
        if self.keys.load(Ordering::Relaxed) & flag(key) == 0 {
            return Ok(None);
        }
        Ok(self.resident()?.get(key))
    }

    /// Source-only masks are revocable. Only a complete posting may
    /// displace ordinary retained data.
    /// Retained data must leave room for at least one peer request.
    fn reserve(&self, bytes: usize, purpose: Reservation) -> io::Result<Option<(Charge, u64)>> {
        if matches!(
            purpose,
            Reservation::Posting(_) | Reservation::Coverage | Reservation::Spare
        ) && bytes > self.limit / 2
        {
            return Ok(None);
        }
        let bytes = if let Reservation::Posting(scratch) = purpose {
            // Admit both parts under one lock. The peer limit applies to
            // the retained part. Never evict for an impossible request.
            if scratch > self.limit - bytes {
                return Ok(None);
            }
            bytes + scratch
        } else {
            bytes
        };
        // A rolling source can trade grouped read length for admission.
        // The caller supplies a minimum which already pays for every
        // non-source buffer and a full legal frame.
        let minimum = match purpose {
            Reservation::SourceScratch(n) if (1..=bytes).contains(&n) => n,
            Reservation::SourceScratch(_) => return Ok(None),
            _ => bytes,
        };
        let mut entries = self.resident()?;
        // All admissions take this lock. Concurrent charge drops can only
        // increase the balance between this snapshot and our debit.
        let mut free = self.available.load(Ordering::Relaxed);
        if minimum > free && purpose != Reservation::Spare && progressive::spare_enabled() {
            entries.reclaim(minimum - free, &purpose);
            free = self.available.load(Ordering::Relaxed);
        }
        let bytes = if matches!(purpose, Reservation::SourceScratch(_)) {
            if free < minimum {
                return Ok(None);
            }
            bytes.min(free)
        } else if purpose == Reservation::PartialScratch {
            let part = bytes.min(free);
            if part == 0 {
                return Ok(None);
            }
            part
        } else {
            bytes
        };
        while free < bytes {
            if !matches!(purpose, Reservation::Posting(_)) || !entries.evict() {
                return Ok(None);
            }
            free = self.available.load(Ordering::Relaxed);
        }
        self.available.fetch_sub(bytes, Ordering::Relaxed);
        Ok(Some((
            Charge {
                available: self.available.clone(),
                bytes,
            },
            entries.generation(),
        )))
    }

    fn publish(&self, posting: Arc<Posting>, generation: u64) -> io::Result<Arc<Posting>> {
        if matches!(self.mode, Mode::Reuse | Mode::Full) {
            let mut entries = self.resident()?;
            let result = entries.publish(posting, generation);
            self.keys.store(entries.filter(), Ordering::Relaxed);
            return Ok(result);
        }
        Ok(posting)
    }
}

fn tracing() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| std::env::var_os("TL_PACKED_TRACE").is_some())
}

fn trace(action: &str, tail: &Tail, bytes: usize, direct: usize) {
    if tracing() {
        let shape = match tail {
            Tail::Dense(_) => "dense",
            Tail::Sparse(_) => "sparse",
        };
        let count = tail.len();
        eprintln!(
            "packed_tail action={action} shape={shape} rows={count} bytes={bytes} direct_frames={direct}"
        );
    }
}

enum Plan {
    Reuse(Arc<Posting>),
    Scan {
        key: Key,
        range: Range<u64>,
        layout: Layout,
        cost: usize,
    },
}

impl Plan {
    fn rows(&self) -> u64 {
        match self {
            Self::Reuse(hit) => hit.tail.len(),
            Self::Scan { range, .. } => range.end - range.start,
        }
    }
}

impl DiskIndex<3> {
    fn project(&self, plan: Plan, check: &dyn Fn()) -> io::Result<Option<Arc<Posting>>> {
        let n = plan.rows();
        let (key, range, layout, cost) = match plan {
            Plan::Reuse(hit) => {
                hit.trace_hit();
                return Ok(Some(hit));
            }
            Plan::Scan {
                key,
                range,
                layout,
                cost,
            } => (key, range, layout, cost),
        };
        let Some(pool) = &self.packed else {
            return Ok(None);
        };
        let (range, scratch) = self.posting_span(range, pool.limit)?;
        let admission = pool.reserve(cost, Reservation::Posting(scratch))?;
        if tracing() {
            let state = if admission.is_some() {
                "admitted"
            } else {
                "declined"
            };
            eprintln!("packed_workspace state={state} retained={cost} scratch={scratch}");
        }
        let Some((mut charge, generation)) = admission else {
            return Ok(None);
        };
        let mut frames = 0;
        let direct = pool.mode != Mode::Decoded;
        let built = match layout {
            Layout::Dense(layout) => layout
                .build(n, check, |add| {
                    frames =
                        self.fold_tail(key, range, direct, check, |frame| frame.words(&mut *add))?;
                    Ok(())
                })?
                .map(Tail::Dense),
            Layout::Sparse(layout) => layout
                .build(n, |accept| {
                    frames = self.fold_tail(key, range, direct, check, accept)?;
                    Ok(())
                })?
                .map(Tail::Sparse),
        };
        let Some(tail) = built else { return Ok(None) };
        charge.keep(cost);
        trace("build", &tail, cost, frames);
        let posting = Arc::new(Posting {
            prefix: key,
            tail,
            _charge: charge,
        });
        Ok(Some(pool.publish(posting, generation)?))
    }

    /// Include any whole cache groups reassigned to checked tail projections.
    #[cfg(test)]
    pub(crate) fn budgeted_groups(&self) -> usize {
        let group = 16 * super::BLOCK_ROWS as usize * super::row_bytes(3) as usize;
        let bytes = self
            .packed
            .as_ref()
            .map_or(0, |p| p.limit + size_of::<Pool>() + 64);
        assert_eq!(bytes % group, 0);
        self.shard_capacity() + bytes / group
    }

    #[cfg(test)]
    pub(crate) fn enable_test_tails(&mut self) {
        self.packed = Some(Box::new(Pool::new(Mode::Full, Shape::Adaptive, 1 << 18)));
    }

    #[cfg(test)]
    pub(crate) fn packed_live_bytes(&self) -> Option<usize> {
        self.packed
            .as_ref()
            .map(|pool| pool.limit - pool.available.load(Ordering::Relaxed))
    }

    /// PSO alone has a larger cache divisor. On a tiny cache it can
    /// lack a pool while some other order has one. Check the owners
    /// of all resolved inputs before any prefix lookup or reservation.
    pub(crate) fn allows_packed_tails<'a>(
        &self,
        mut inputs: impl ExactSizeIterator<Item = (&'a Self, Key)>,
    ) -> bool {
        static OWNERS: OnceLock<bool> = OnceLock::new();
        self.packed.is_some()
            || (*OWNERS.get_or_init(|| std::env::var("TL_PACKED_GUARD").as_deref() == Ok("owners"))
                && (1..=LISTS).contains(&inputs.len())
                && inputs.all(|(index, _)| index.packed.is_some()))
    }

    fn plan(&self, key: Key, check: &dyn Fn()) -> io::Result<Option<Plan>> {
        let Some(pool) = &self.packed else {
            return Ok(None);
        };
        if let Some(hit) = pool.lookup(key)? {
            return Ok(Some(Plan::Reuse(hit)));
        }
        let range = self.range(&key)?;
        let n = range.end - range.start;
        if n < u64::from(pool.posting_floor) {
            return Ok(None);
        }
        let (lo, hi) = (self.get(range.start)?[2], self.get(range.end - 1)?[2]);
        let dense = || words::Layout::new(lo, hi, n).map(Layout::Dense);
        let sparse =
            || runs::Layout::new(lo, hi, &range, &self.last_keys, check).map(Layout::Sparse);
        let layout = match pool.shape {
            Shape::Dense => dense(),
            Shape::Sparse => sparse(),
            Shape::Adaptive => dense().or_else(sparse),
        };
        let Some(layout) = layout else {
            return Ok(None);
        };
        let Some(cost) = layout
            .bytes()
            .and_then(|v| v.checked_add(size_of::<Posting>() + 64))
        else {
            return Ok(None);
        };
        if cost > pool.limit / 2 {
            return Ok(None);
        }
        Ok(Some(Plan::Scan {
            key,
            range,
            layout,
            cost,
        }))
    }

    pub(crate) fn query_probe(&self) -> Box<dyn Probe + '_> {
        self.try_query_probe(|_| true).expect("unconditional probe")
    }

    pub(crate) fn try_query_probe(
        &self,
        reserve: impl FnOnce(usize) -> bool,
    ) -> Option<Box<dyn Probe + '_>> {
        // Both layouts keep the hint and any pin handles inline. Decide
        // the layout once so publication during admission cannot change it.
        fn open<'a, P: Probe + 'a>(
            reserve: impl FnOnce(usize) -> bool,
            make: impl FnOnce() -> P,
        ) -> Option<Box<dyn Probe + 'a>> {
            if !reserve(size_of::<P>()) {
                return None;
            }
            Some(Box::new(make()))
        }

        if let Some(pool) = &self.packed
            && pool.mode == Mode::Full
            && pool.keys.load(Ordering::Relaxed) != 0
        {
            return open(reserve, || ResidentProbe::new(self.cursor(), pool));
        }
        open(reserve, || self.cursor())
    }
}

/// Plan the intersection above the permutation layer. No single index
/// owns the join or controls the other inputs' frame or cache lifetimes.
pub(crate) fn intersect_tails<'a>(
    indexes: &[Option<DiskIndex<3>>],
    mut lists: impl ExactSizeIterator<Item = (&'a DiskIndex<3>, Key)>,
    check: &dyn Fn(),
    mut emit: Option<&mut dyn FnMut(TermId)>,
) -> io::Result<Option<u64>> {
    let lenders = scratch::lenders(indexes);
    if lists.len() == 1 {
        let (index, key) = lists.next().unwrap();
        return filter::one(lenders, index, key, check, emit);
    }
    if (3..=LISTS).contains(&lists.len())
        && let Some(mode) = filter::configured_multi()
    {
        let inputs: Vec<_> = lists.collect();
        if let Some(n) = filter::many(lenders, mode, &inputs, check, &mut emit)? {
            return Ok(Some(n));
        }
        return intersect_postings(inputs.into_iter(), check, emit);
    }
    if lists.len() == 2
        && let Some(mode) = filter::configured()
    {
        let pair = [lists.next().unwrap(), lists.next().unwrap()];
        if let Some(n) = filter::pair(lenders, mode, pair, check, &mut emit)? {
            return Ok(Some(n));
        }
        return intersect_postings(pair.into_iter(), check, emit);
    }
    intersect_postings(lists, check, emit)
}

fn intersect_postings<'a>(
    lists: impl ExactSizeIterator<Item = (&'a DiskIndex<3>, Key)>,
    check: &dyn Fn(),
    emit: Option<&mut dyn FnMut(TermId)>,
) -> io::Result<Option<u64>> {
    if !(2..=LISTS).contains(&lists.len()) {
        return Ok(None);
    }
    // Check all spans before unpacking any frame. Avoid scanning a
    // giant prefix when the shorter arm is cheaper to seek.
    let mut plans = Vec::with_capacity(lists.len());
    for (index, key) in lists {
        check();
        let Some(plan) = index.plan(key, check)? else {
            return Ok(None);
        };
        plans.push((index, plan));
    }
    let shortest = plans.iter().map(|(_, p)| p.rows()).min().unwrap();
    if plans.iter().any(|(_, plan)| {
        matches!(plan, Plan::Scan { .. }) && plan.rows() > shortest.saturating_mul(16)
    }) {
        return Ok(None);
    }
    let mut pinned = Vec::with_capacity(plans.len());
    for (index, plan) in plans {
        let Some(posting) = index.project(plan, check)? else {
            return Ok(None);
        };
        pinned.push(posting);
    }
    let rows = Tail::common(pinned.iter().map(|p| &p.tail), check, emit);
    if tracing() {
        eprintln!("packed_intersection inputs={} rows={rows}", pinned.len());
    }
    Ok(Some(rows))
}

// A resident posting accelerates any cursor. The adapter has no access
// to a file or reader, so a probe miss cannot trigger a prefix scan.
struct ResidentProbe<'a, P> {
    base: P,
    pool: &'a Pool,
    pinned: Option<Arc<Posting>>,
    previous: Option<Key>,
    looked_up: bool,
}

impl<'a, P> ResidentProbe<'a, P> {
    fn new(base: P, pool: &'a Pool) -> Self {
        Self {
            base,
            pool,
            pinned: None,
            previous: None,
            looked_up: false,
        }
    }

    fn cached(&mut self, prefix: Key, repeated: bool) -> io::Result<Option<&Tail>> {
        if self.previous != Some(prefix) {
            self.previous = Some(prefix);
            self.pinned = None;
            self.looked_up = false;
            if repeated {
                return Ok(None);
            }
        }
        if !self.looked_up {
            self.pinned = self.pool.lookup(prefix)?;
            self.looked_up = true;
        }
        Ok(self.pinned.as_ref().map(|p| &p.tail))
    }
}

impl<P: Probe> Probe for ResidentProbe<'_, P> {
    fn seek(&mut self, prefix: &[TermId], target: TermId) -> io::Result<Option<TermId>> {
        if let [a, b] = *prefix
            && let Some(tail) = self.cached([a, b], true)?
        {
            return Ok(tail.seek(target));
        }
        self.base.seek(prefix, target)
    }

    fn count(&mut self, prefix: &[TermId]) -> io::Result<u64> {
        if let [a, b] = *prefix
            && let Some(tail) = self.cached([a, b], true)?
        {
            return Ok(tail.len());
        }
        self.base.count(prefix)
    }

    fn visit(&mut self, prefix: &Key, emit: &mut dyn FnMut(TermId)) -> io::Result<()> {
        if let Some(tail) = self.cached(*prefix, false)? {
            tail.visit(emit);
            return Ok(());
        }
        self.base.visit(prefix, emit)
    }

    fn collect_tail(
        &mut self,
        prefix: &Key,
        limit: usize,
        ids: &mut Vec<TermId>,
    ) -> io::Result<bool> {
        if let Some(tail) = self.cached(*prefix, false)? {
            ids.clear();
            if tail.len() > limit as u64 {
                return Ok(false);
            }
            tail.visit(&mut |v| ids.push(v));
            return Ok(true);
        }
        self.base.collect_tail(prefix, limit, ids)
    }

    fn intersect_tail(
        &mut self,
        prefix: &Key,
        keys: &[TermId],
        emit: &mut dyn FnMut(TermId),
    ) -> io::Result<bool> {
        if let Some(tail) = self.cached(*prefix, false)? {
            for &k in keys {
                if tail.contains(k) {
                    emit(k)
                }
            }
            return Ok(true);
        }
        self.base.intersect_tail(prefix, keys, emit)
    }
}

#[cfg(test)]
mod tests;
