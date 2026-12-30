//! Exact degree lookup when the outer PSO stream scatters its center IDs.
//! The cache and the optional support walk belong to this snapshot and query.
//! Only a complete, lossless support table can certify an unseen key absent.
use super::{Access, Edge};
use crate::bgp::PROBE_ROWS;
use crate::{
    MemoryBudget, Perm, Reservation, Snapshot, StorageError, TermId, UNBOUND, plan_trace,
    storage::Probe, storage_failure,
};

const SAMPLE: u64 = 64;
const MAX_SLOTS: u64 = 1 << 17;
const DEGREE_BITS: u32 = 28;
const MASK: u64 = (1 << DEGREE_BITS) - 1;
const PROBES: usize = 16;
type Relation = (Perm, TermId, u64);

fn invalid() -> ! {
    storage_failure(StorageError::other("inconsistent page degree profile"))
}

// Keep all four tag bits and 32 payload bits. Large inline terms and
// unusually high degrees always have an exact point-read fallback.
fn code(key: TermId) -> Option<u64> {
    let id = key.0.rotate_left(4);
    (id != 0 && id <= u64::MAX >> DEGREE_BITS).then_some(id)
}

#[derive(Default)]
struct Profile<'a> {
    slots: Vec<u64>,
    _charge: Option<Reservation<'a>>,
    hits: u64,
    builds: u64,
    total: Option<u128>,
}

impl<'a> Profile<'a> {
    // Demand estimates affect cost only. Charge one fixed table, leaving
    // room for the maximum possible output, even for mostly empty pages.
    fn open<S: Snapshot + ?Sized>(
        snap: &S,
        budget: Option<&'a MemoryBudget>,
        edges: [Relation; 2],
        max_cells: usize,
        [progress, demand]: [u128; 2],
        check: &impl Fn(),
    ) -> Option<Self> {
        let outer = edges[0].2;
        let remaining = outer.saturating_sub(SAMPLE);
        let expected =
            ((demand * u128::from(SAMPLE)) / progress.max(1)).min(u128::from(remaining)) as u64;
        let output = (max_cells * size_of::<TermId>()) as u64;
        let available = budget.map_or(u64::MAX, |b| b.available().saturating_sub(output));
        let cap = MAX_SLOTS.min(expected).min(available / 8);
        if cap < SAMPLE {
            return None;
        }
        let slots = 1u64 << cap.ilog2();
        let charge = budget.map(|b| b.try_charge(8 * slots)).transpose().ok()?;
        let mut table = Vec::new();
        table.try_reserve_exact(slots as usize).ok()?;
        if table.capacity() != slots as usize {
            return None;
        }
        table.resize(slots as usize, 0);
        let mut profile = Self {
            slots: table,
            _charge: charge,
            ..Self::default()
        };
        check();

        // Speculate on a full support only for deep requests. Spend at
        // most 1/8 of predicted point reads and occupy at most 1/4 of
        // the table. Failure to fit leaves useful, exact memoized keys.
        let groups = (expected / (8 * 3)).min(slots / 4);
        if groups >= SAMPLE {
            let mut held = None;
            let mut admit = |body: usize| {
                let Some(b) = budget else { return true };
                let bytes = (body as u64).saturating_add(size_of::<Box<dyn Probe>>() as u64);
                if bytes > b.available().saturating_sub(output) {
                    return false;
                }
                held = b.try_charge(bytes).ok();
                held.is_some()
            };
            if let Some(mut probe) = snap.try_probe(edges[1].0, &mut admit) {
                profile.fill(snap, edges, groups, &mut *probe, check);
            }
        }
        Some(profile)
    }

    // Enumerate distinct inner centers without decoding long leaf lists.
    // Accumulate the exact product in u128. The checks on both edge
    // masses bound it by outer_rows * inner_rows, even at u64::MAX.
    fn fill<S: Snapshot + ?Sized>(
        &mut self,
        snap: &S,
        [(outer, p, mut left), (inner, q, mut right)]: [Relation; 2],
        groups: u64,
        probe: &mut dyn Probe,
        check: &impl Fn(),
    ) {
        let mut next = UNBOUND;
        let mut total = 0u128;
        for _ in 0..groups {
            if right == 0 {
                break;
            }
            check();
            let key = probe
                .seek(&[q], next)
                .unwrap_or_else(|e| storage_failure(e))
                .unwrap_or_else(|| invalid());
            check();
            self.builds += 1;
            if key == UNBOUND || key < next {
                invalid();
            }
            let Some(id) = code(key) else { return };
            let degree = probe
                .count(&[q, key])
                .unwrap_or_else(|e| storage_failure(e));
            check();
            self.builds += 1;
            if degree == 0 || degree > right {
                invalid();
            }
            let (at, found) = self.find(id);
            if found || self.slots[at] != 0 || degree > MASK {
                return;
            }
            self.slots[at] = (id << DEGREE_BITS) | degree;
            let height = if (outer, p) == (inner, q) {
                degree
            } else {
                let n = snap
                    .count(outer, &[p, key])
                    .unwrap_or_else(|e| storage_failure(e));
                check();
                self.builds += 1;
                n
            };
            if height > left {
                invalid();
            }
            total += u128::from(height) * u128::from(degree);
            left -= height;
            right -= degree;
            next = TermId(key.0 + 1);
        }
        if right == 0 {
            self.total = Some(total);
        }
    }

    // Bounded linear probing. A saturated window replaces its home slot
    // only in memo mode. A complete support never changes.
    #[inline]
    fn find(&self, id: u64) -> (usize, bool) {
        let mask = self.slots.len() - 1;
        let home = (id.wrapping_mul(0x9e37_79b9_7f4a_7c15) >> 32) as usize & mask;
        for i in 0..PROBES {
            let at = (home + i) & mask;
            let stored = self.slots[at] >> DEGREE_BITS;
            if stored == 0 || stored == id {
                return (at, stored == id);
            }
        }
        (home, false)
    }

    // A concurrent budget user can consume headroom after admission.
    // A dispensable memo must never force a mandatory page refusal.
    fn make_room(&mut self, cells: usize, budget: Option<&MemoryBudget>) {
        let extra = (cells * size_of::<TermId>()) as u64;
        if budget.is_some_and(|b| b.available() < extra) {
            self.slots = Vec::new();
            self._charge = None;
        }
    }

    #[inline]
    fn degree(&mut self, key: TermId, point: impl FnOnce() -> u64) -> u64 {
        if self.slots.is_empty() {
            return point();
        }
        if let Some(id) = code(key) {
            let (at, found) = self.find(id);
            if found {
                self.hits += 1;
                return self.slots[at] & MASK;
            }
            if self.total.is_none() {
                let degree = point();
                if degree <= MASK {
                    self.slots[at] = (id << DEGREE_BITS) | degree;
                }
                return degree;
            }
        }
        if self.total.is_some() {
            self.hits += 1;
            0
        } else {
            point()
        }
    }

    // Only complete support can prove the cardinality of the interval.
    // Check it against the rows already consumed before letting the scan
    // use that fact, even if the memo is later reclaimed for output.
    fn certify(&self, progress: u128, offset: usize, limit: usize) -> Option<(u128, usize)> {
        let total = self.total?;
        if progress > total {
            super::invalid_degree();
        }
        let rows = total.saturating_sub(offset as u128).min(limit as u128);
        Some((total, rows as usize))
    }

    // Read-only certification does not count as an avoided outer probe.
    fn known(&self, key: TermId) -> Option<u64> {
        self.total?;
        if self.slots.is_empty() {
            return None;
        }
        let Some(id) = code(key) else { return Some(0) };
        let (at, found) = self.find(id);
        Some(if found { self.slots[at] & MASK } else { 0 })
    }

    fn trace(&self, trace: &mut plan_trace::Trace, lookups: u64) {
        trace.note("page_profile_bytes", 8 * self.slots.len());
        trace.note("page_profile_hits", self.hits);
        trace.note("page_profile_points", lookups - self.hits);
        trace.note("page_profile_build_reads", self.builds);
        trace.note("page_profile_complete", u8::from(self.total.is_some()));
        if let Some(total) = self.total {
            trace.note("page_profile_total", total);
        }
    }
}

const BATCH: u64 = 4096;
const BATCH_BYTES: u64 = BATCH * size_of::<[TermId; 3]>() as u64;

fn invalid_suffix() -> ! {
    storage_failure(StorageError::other("inconsistent page suffix"))
}

#[derive(Default)]
struct Trial {
    seeks: u64,
    // A cap or capacity check may reject an already fetched batch.
    // A missing degree can also end a trial inside an admitted batch.
    fetched: u64,
    rows: u64,
    examined: u64,
    accepted: Option<u128>,
}

impl Trial {
    // A seek yields a witness >= target, or certifies all later values
    // absent. Each step removes at least half the remaining ID interval.
    fn last<S: Snapshot + ?Sized>(
        &mut self,
        snap: &S,
        [p, mut lo]: [TermId; 2],
        check: &impl Fn(),
    ) -> TermId {
        let mut hi = u64::MAX;
        while lo.0 < hi {
            let mid = lo.0 + (hi - lo.0).div_ceil(2);
            check();
            let next = snap
                .seek(Perm::Pso, &[p], TermId(mid))
                .unwrap_or_else(|e| storage_failure(e));
            check();
            self.seeks += 1;
            match next {
                Some(id) if (mid..=hi).contains(&id.0) => lo = id,
                Some(_) => invalid_suffix(),
                None => hi = mid - 1,
            }
        }
        lo
    }

    // Only a complete support can certify a contiguous suffix. A seek
    // proposes a subject, never an ordinal. We verify the residual mass
    // before replacing the physical scan, even across gaps in the IDs.
    fn select<S: Snapshot + ?Sized>(
        &mut self,
        snap: &S,
        budget: Option<&MemoryBudget>,
        [p, current]: [TermId; 2],
        (outer, total, offset): (u64, u128, usize),
        table: &Profile<'_>,
        check: &impl Fn(),
    ) -> Option<(TermId, u128)> {
        let residual = total.checked_sub(offset as u128)?;
        if !(1..=u128::from(BATCH)).contains(&residual) || outer < BATCH {
            return None;
        }
        // Unknown views may implement scan_from by reading the whole
        // relation. Treat metadata solely as an admission hint.
        snap.prefix_profile(Perm::Pso, &[p])?;
        let _charge = if let Some(b) = budget {
            if b.available() < BATCH_BYTES {
                return None;
            }
            Some(b.try_charge(BATCH_BYTES).ok()?)
        } else {
            None
        };
        let end = self.last(snap, [p, current], check);
        let span = u128::from(end.0 - current.0);
        if span == 0 {
            return None;
        }
        let cap = (8 * BATCH).min(outer.saturating_sub(64 * PROBE_ROWS) / 4);
        if cap < 8 {
            return None;
        }
        // At most two attempts, charging repeated visits against the same
        // cap. A short or unusually dense suffix cannot change page order.
        let mut previous = None;
        for goal in [cap / 8, cap / 2] {
            let width = (span * u128::from(goal)).div_ceil(u128::from(outer));
            let from = TermId(end.0 - (width as u64 - 1));
            if previous == Some(from) {
                break;
            }
            previous = Some(from);
            let mut weight = 0u128;
            let mut last = None;
            check();
            for batch in snap.scan_from(Perm::Pso, &[p], from) {
                let batch = batch.unwrap_or_else(|e| storage_failure(e));
                check();
                if batch.cols.iter().any(|col| col.len() != batch.len()) {
                    invalid_suffix();
                }
                let n = batch.len() as u64;
                self.fetched += n;
                if batch.cols.iter().any(|col| col.capacity() as u64 > BATCH) || n > cap - self.rows
                {
                    return None;
                }
                self.rows += n;
                for i in 0..batch.len() {
                    self.examined += 1;
                    let s = batch.cols[1][i];
                    let key = batch.cols[2][i];
                    if batch.cols[0][i] != p
                        || s < from
                        || s > end
                        || last.is_some_and(|prior| prior >= (s, key))
                    {
                        invalid_suffix();
                    }
                    last = Some((s, key));
                    weight += u128::from(table.known(key)?);
                }
            }
            check();
            if last.map(|(s, _)| s) != Some(end) || weight > total {
                invalid_suffix();
            }
            if weight >= residual {
                // Prefix weight = total - weight. The offset inside this
                // suffix is offset - (total - weight) = weight - residual.
                self.accepted = Some(weight);
                return Some((from, weight - residual));
            }
        }
        None
    }

    fn used(&self) -> bool {
        self.accepted.is_some()
    }

    fn trace(&self, trace: &mut plan_trace::Trace) {
        trace.note("page_suffix_seeks", self.seeks);
        trace.note("page_suffix_rows", self.rows);
        trace.note("page_suffix_used", u8::from(self.used()));
        if let Some(weight) = self.accepted {
            trace.note("page_suffix_weight", weight);
        }
        trace.note("page_suffix_fetched", self.fetched);
        trace.note("page_suffix_examined", self.examined);
    }
}

// The scan controls physical order. The degree oracle controls the transition
// from point reads to a memo and, only with complete support, to a certified
// shortcut. No caller can restart a scan using a partial memo.
pub(super) struct Demand<'a> {
    edges: [Edge; 2],
    mode: Access,
    start: usize,
    limit: usize,
    max_cells: usize,
    lookups: u64,
    certified_len: Option<usize>,
    table: Profile<'a>,
    suffix: Trial,
}

pub(super) enum Decision {
    Degree(u64),
    Restart(TermId, u128),
    Exhausted(u128),
}

impl<'a> Demand<'a> {
    pub(super) fn new(
        edges: [Edge; 2],
        mode: Access,
        start: usize,
        limit: usize,
        max_cells: usize,
    ) -> Self {
        Self {
            edges,
            mode,
            start,
            limit,
            max_cells,
            lookups: 0,
            certified_len: None,
            table: Profile::default(),
            suffix: Trial::default(),
        }
    }

    // Consult the cardinalities only on the one transition out of sampling.
    // Restarting does not count as consuming this key. A complete table
    // remains valid through the restart, so there can be no second seek.
    pub(super) fn next<S: Snapshot + ?Sized>(
        &mut self,
        snap: &S,
        budget: Option<&'a MemoryBudget>,
        [key, subject]: [TermId; 2],
        (skip, left): (u128, usize),
        sizes: impl FnOnce() -> [u64; 2],
        check: &impl Fn(),
    ) -> Decision {
        let [outer, inner] = self.edges;
        if self.lookups == SAMPLE && !self.suffix.used() {
            let [n, m] = sizes();
            let progress = self.start as u128 - skip + (self.limit - left) as u128;
            self.table = Profile::open(
                snap,
                budget,
                [
                    (outer.by_center, outer.predicate, n),
                    (inner.by_center, inner.predicate, m),
                ],
                self.max_cells,
                [progress, skip + left as u128],
                check,
            )
            .unwrap_or_default();
            if let Some((total, rows)) = self.table.certify(progress, self.start, self.limit) {
                self.certified_len = Some(rows);
                if self.limit - left == rows {
                    return Decision::Exhausted((self.start as u128).saturating_sub(total));
                }
                if matches!(self.mode, Access::Suffix)
                    && left == self.limit
                    && let Some((from, local)) = self.suffix.select(
                        snap,
                        budget,
                        [outer.predicate, subject],
                        (n, total, self.start),
                        &self.table,
                        check,
                    )
                {
                    return Decision::Restart(from, local);
                }
            }
        }
        self.lookups += 1;
        let degree = self.table.degree(key, || {
            check();
            let degree = snap
                .count(inner.by_center, &[inner.predicate, key])
                .unwrap_or_else(|e| storage_failure(e));
            check();
            degree
        });
        Decision::Degree(degree)
    }

    pub(super) fn done(&self, rows: usize) -> bool {
        rows >= self.certified_len.unwrap_or(self.limit)
    }

    pub(super) fn make_room(&mut self, cells: usize, budget: Option<&MemoryBudget>) {
        self.table.make_room(cells, budget);
    }

    pub(super) fn finish(self, rows: usize, trace: Option<&mut plan_trace::Trace>) {
        // Complete support certifies the exact page length even without a restart.
        if rows > self.limit || self.certified_len.is_some_and(|n| rows != n) {
            super::invalid_degree();
        }
        if let Some(t) = trace {
            if matches!(self.mode, Access::Profile | Access::Suffix) {
                self.table.trace(t, self.lookups);
            }
            if matches!(self.mode, Access::Suffix) {
                self.suffix.trace(t);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn profile_keys_width_collisions_and_reclamation() {
        let budget = MemoryBudget::new(1024).with_accounting();
        let mut profile = Profile {
            slots: vec![0; 64],
            _charge: Some(budget.try_charge(512).unwrap()),
            ..Profile::default()
        };
        for (key, d) in [(1, 0), (1 << 60 | 1, 8), (0xf000_0000_ffff_ffff, MASK)] {
            assert_eq!(profile.degree(TermId(key), || d), d);
        }
        assert_eq!(profile.degree(TermId(1), || unreachable!()), 0);
        assert_eq!(profile.degree(TermId(1 << 60 | 1), || unreachable!()), 8);
        assert_eq!(
            profile.degree(TermId(0xf000_0000_ffff_ffff), || unreachable!()),
            MASK
        );
        // Same low 32 bits as a cached key, or overflow of the degree.
        assert_eq!(profile.degree(TermId(1 << 32 | 1), || 77), 77);
        assert_eq!(profile.degree(TermId(2), || MASK + 1), MASK + 1);
        assert_eq!(profile.degree(TermId(2), || MASK + 1), MASK + 1);
        for key in (3..2048).cycle().take(8192) {
            assert_eq!(profile.degree(TermId(key), || 2 * key), 2 * key);
        }
        let _concurrent = budget.try_charge(500).unwrap();
        profile.make_room(2, Some(&budget));
        assert_eq!(budget.used(), 500);
        assert_eq!(profile.degree(TermId(7), || 14), 14);
        assert_eq!(budget.report().unwrap().refusals, 0);
    }
}
