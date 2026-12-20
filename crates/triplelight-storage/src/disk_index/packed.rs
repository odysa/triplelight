//! Opt-in query-side tail projections. Each immutable index lends a
//! bounded part of its existing block-cache share. Retain only a complete
//! single-prefix proof, never a partial scan, an intersection or a result.
//! Wrapped probes can pin a resident projection but cannot trigger scans.
mod words;

use super::DiskIndex;
use crate::{Probe, model::TermId};
use std::{
    io,
    ops::Range,
    sync::{
        Arc, Mutex, MutexGuard, OnceLock,
        atomic::{AtomicU64, AtomicUsize, Ordering},
    },
};
use words::{Layout, Words};

const LISTS: usize = 8;
const SLOTS: usize = 32;
const MIN_ROWS: u64 = 512;
type Key = [TermId; 2];

#[derive(Clone, Copy, PartialEq, Eq)]
enum Mode {
    Decoded,
    Stream,
    Reuse,
    Full,
}

struct Charge {
    available: Arc<AtomicUsize>,
    bytes: usize,
}

impl Drop for Charge {
    fn drop(&mut self) {
        self.available.fetch_add(self.bytes, Ordering::Relaxed);
    }
}

struct Posting {
    prefix: Key,
    words: Words,
    _charge: Charge,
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
    limit: usize,
    available: Arc<AtomicUsize>,
    residents: Mutex<Residents>,
    keys: AtomicU64,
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
        // Sacrifice whole groups of decoded blocks across all shards.
        // Preserve capacity on tiny caches where this would be too coarse.
        let groups = (*capacity / 16).min((32 << 20) / group_size);
        let limit = (groups * group_size).checked_sub(size_of::<Self>() + 64)?;
        *capacity -= groups;
        Some(Box::new(Self::new(mode, limit)))
    }

    fn new(mode: Mode, limit: usize) -> Self {
        Self {
            mode,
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

    fn reserve(&self, bytes: usize) -> io::Result<Option<(Charge, u64)>> {
        if bytes > self.limit / 2 {
            return Ok(None);
        }
        let mut entries = self.resident()?;
        while self.available.load(Ordering::Relaxed) < bytes {
            if entries.retire().is_none() {
                return Ok(None);
            }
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

fn trace(action: &str, count: u64, bytes: usize, direct: usize) {
    static ON: OnceLock<bool> = OnceLock::new();
    if *ON.get_or_init(|| std::env::var_os("TL_PACKED_TRACE").is_some()) {
        eprintln!("packed_tail action={action} rows={count} bytes={bytes} direct_frames={direct}");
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
            Self::Reuse(hit) => hit.words.len(),
            Self::Scan { range, .. } => range.end - range.start,
        }
    }
}

impl DiskIndex<3> {
    fn project(&self, plan: Plan, check: &dyn Fn()) -> io::Result<Option<Arc<Posting>>> {
        let n = plan.rows();
        let (key, range, layout, cost) = match plan {
            Plan::Reuse(hit) => {
                trace("hit", n, hit._charge.bytes, 0);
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
        let Some((charge, generation)) = pool.reserve(cost)? else {
            return Ok(None);
        };
        let mut frames = 0;
        let Some(words) = layout.build(n, check, |add| {
            frames = self.fold_tail(key, range, pool.mode != Mode::Decoded, check, add)?;
            Ok(())
        })?
        else {
            return Ok(None);
        };
        trace("build", n, cost, frames);
        let posting = Arc::new(Posting {
            prefix: key,
            words,
            _charge: charge,
        });
        Ok(Some(pool.publish(posting, generation)?))
    }

    pub(crate) fn has_packed_tails(&self) -> bool {
        self.packed.is_some()
    }

    fn plan(&self, key: Key) -> io::Result<Option<Plan>> {
        let Some(pool) = &self.packed else {
            return Ok(None);
        };
        if let Some(hit) = pool.lookup(key)? {
            return Ok(Some(Plan::Reuse(hit)));
        }
        let range = self.range(&key)?;
        let n = range.end - range.start;
        if n < MIN_ROWS {
            return Ok(None);
        }
        let Some(layout) = Layout::new(self.get(range.start)?[2], self.get(range.end - 1)?[2], n)
        else {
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

    pub(crate) fn intersect_tails<'a>(
        lists: impl ExactSizeIterator<Item = (&'a Self, Key)>,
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
            let Some(plan) = index.plan(key)? else {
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
        let words = pinned.iter().map(|p| &p.words).collect::<Vec<_>>();
        Ok(Some(Words::common(&words, check, emit)))
    }

    pub(crate) fn query_probe(&self) -> Box<dyn Probe + '_> {
        if let Some(pool) = &self.packed
            && pool.mode == Mode::Full
            && pool.keys.load(Ordering::Relaxed) != 0
        {
            return Box::new(ResidentProbe::new(self.cursor(), pool));
        }
        Box::new(self.cursor())
    }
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

    fn cached(&mut self, prefix: Key, repeated: bool) -> io::Result<Option<&Words>> {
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
        Ok(self.pinned.as_ref().map(|p| &p.words))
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
