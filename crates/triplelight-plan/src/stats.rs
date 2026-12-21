//! SPO-stream statistics. Characteristic-set predicate presence is exact;
//! multiplicity independence, bounded object frequencies and chain NDVs are estimates.
use super::plan::{Slot, TriplePattern};
use crate::model::{Perm, TermId, TripleBatch, id_tag};
use crate::storage::{Snapshot, StatsShard, StorageError};

/// A fresh SPO scan of the triples statistics are built from.
pub type StatsScan<'a> = Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a>;
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::fmt;
use std::hash::{BuildHasherDefault, Hasher};
use std::sync::Arc;

#[derive(Default)]
struct FastHasher(u64);
impl Hasher for FastHasher {
    #[inline]
    fn write(&mut self, bytes: &[u8]) {
        for &b in bytes {
            self.0 = (self.0.rotate_left(5) ^ u64::from(b)).wrapping_mul(0x517cc1b727220a95);
        }
    }
    #[inline]
    fn write_u32(&mut self, i: u32) {
        self.0 = (self.0.rotate_left(5) ^ u64::from(i)).wrapping_mul(0x517cc1b727220a95);
    }
    #[inline]
    fn write_u64(&mut self, i: u64) {
        self.0 = (self.0.rotate_left(5) ^ i).wrapping_mul(0x517cc1b727220a95);
    }
    #[inline]
    fn write_usize(&mut self, i: usize) {
        self.write_u64(i as u64);
    }
    #[inline]
    fn finish(&self) -> u64 {
        self.0
    }
}
type FastHashMap<K, V> = HashMap<K, V, BuildHasherDefault<FastHasher>>;

const HISTOGRAM_SIZE: usize = 64;
const MAX_CARD: f64 = 1e300;
const MAX_CS_REFINEMENT_ROWS: u64 = 4096;
/// Characteristic pairs kept per predicate (the rest is summed into `PredicatePairs::other`).
pub const PAIRS_PER_PREDICATE: usize = 64;
/// Distinct (predicate, subject CS, object CS) keys counted exactly while building; triples of keys first seen after
/// this many go straight to their predicate's `other` bucket. Bounds the build's memory on CS-rich data.
const MAX_PAIR_KEYS: usize = 1 << 20;

#[derive(Clone, Debug)]
struct Distinct {
    registers: [u8; 128],
}
impl Default for Distinct {
    fn default() -> Self {
        Self {
            registers: [0; 128],
        }
    }
}
impl Distinct {
    fn add(&mut self, id: TermId) {
        // SplitMix64 finalizer: tagged/sequential IDs must not become skewed registers.
        let mut x = id.0.wrapping_add(0x9e3779b97f4a7c15);
        x = (x ^ (x >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
        x = (x ^ (x >> 27)).wrapping_mul(0x94d049bb133111eb);
        x ^= x >> 31;
        let i = (x & 127) as usize;
        let rank = ((x >> 7).leading_zeros() - 7 + 1).min(58) as u8;
        self.registers[i] = self.registers[i].max(rank);
    }
    fn merge(&mut self, other: &Self) {
        for (a, &b) in self.registers.iter_mut().zip(&other.registers) {
            *a = (*a).max(b);
        }
    }
    fn count(&self) -> f64 {
        let m = 128.0;
        let z: f64 = self
            .registers
            .iter()
            .map(|r| 2f64.powi(-i32::from(*r)))
            .sum();
        let raw = (0.7213 / (1.0 + 1.079 / m)) * m * m / z;
        let zeros = self.registers.iter().filter(|r| **r == 0).count();
        if raw <= 2.5 * m && zeros > 0 {
            m * (m / zeros as f64).ln()
        } else {
            raw
        }
    }
}

/// Misra-Gries counters: exact until overflow; absent values after overflow are NOT zero.
#[derive(Clone, Debug, Default)]
struct Frequencies {
    counts: BTreeMap<TermId, u64>,
    rounds: u64,
}
impl Frequencies {
    fn add(&mut self, id: TermId) {
        if let Some(c) = self.counts.get_mut(&id) {
            *c += 1;
        } else if self.counts.len() < HISTOGRAM_SIZE {
            self.counts.insert(id, 1);
        } else {
            self.rounds += 1;
            self.counts.retain(|_, c| {
                *c -= 1;
                *c > 0
            });
        }
    }
    fn merge(&mut self, other: &Self) {
        self.rounds += other.rounds;
        for (&id, &c) in &other.counts {
            *self.counts.entry(id).or_default() += c;
        }
        // Maintain `sum(counts) + (HISTOGRAM_SIZE + 1) * rounds == triples` identically:
        // decrement the `HISTOGRAM_SIZE + 1` smallest entries (tie-break by TermId) by their minimum `d`.
        while self.counts.len() > HISTOGRAM_SIZE {
            let mut entries: Vec<(u64, TermId)> =
                self.counts.iter().map(|(&id, &c)| (c, id)).collect();
            entries.sort_unstable();
            let take = &entries[..HISTOGRAM_SIZE + 1];
            let d = take[0].0;
            for &(_, id) in take {
                if let Some(c) = self.counts.get_mut(&id) {
                    *c -= d;
                    if *c == 0 {
                        self.counts.remove(&id);
                    }
                }
            }
            self.rounds += d;
        }
    }
    fn exact_distinct(&self) -> Option<u64> {
        (self.rounds == 0).then_some(self.counts.len() as u64)
    }
    fn estimate(&self, id: TermId) -> f64 {
        self.counts.get(&id).copied().unwrap_or(0) as f64 + self.rounds as f64 / 2.0
    }
}

#[derive(Clone, Debug, Default)]
struct Property {
    triples: u64,
    subjects: u64,
    objects: Distinct,
    frequencies: Frequencies,
    equality: [u64; 8],
}
impl Property {
    fn add(&mut self, t: [TermId; 3]) {
        self.triples += 1;
        self.objects.add(t[2]);
        self.frequencies.add(t[2]);
        self.equality[equality_mask(t)] += 1;
    }
    fn merge(&mut self, other: &Self) {
        self.triples += other.triples;
        self.subjects += other.subjects;
        self.objects.merge(&other.objects);
        self.frequencies.merge(&other.frequencies);
        for (a, &b) in self.equality.iter_mut().zip(&other.equality) {
            *a += b;
        }
    }
    fn add_subject(&mut self) {
        self.subjects += 1;
    }
    fn subject_count(&self) -> u64 {
        self.subjects
    }
    fn estimate_object(&self, o: TermId) -> f64 {
        self.frequencies.estimate(o)
    }
    fn frequencies_exact(&self) -> bool {
        self.frequencies.rounds == 0
    }
    fn degree(&self, reverse: bool) -> Degree {
        let exact = if reverse {
            self.frequencies.exact_distinct()
        } else {
            Some(self.subject_count())
        };
        // A decrement round proves that more than HISTOGRAM_SIZE distinct
        // objects occurred. A sketch estimate may fall below that floor.
        let roots = exact.unwrap_or_else(|| {
            (self.ndv_objects().round() as u64)
                .max(HISTOGRAM_SIZE as u64 + 1)
                .min(self.triples)
        });
        Degree { roots, rows: self.triples, exact: exact.is_some() }
    }
    fn ndv_objects(&self) -> f64 {
        self.objects
            .count()
            .max(1.0)
            .min(self.triples.max(1) as f64)
    }
}

/// Directional degree statistics for one predicate in the statistics snapshot.
/// This counts participating roots only. It cannot estimate their overlap
/// with a separate endpoint filter or replace a storage membership check.
#[derive(Debug, Clone, Copy, Eq, PartialEq)]
pub struct Degree {
    roots: u64,
    rows: u64,
    exact: bool,
}

impl Degree {
    /// Number of distinct participating subjects or objects.
    pub fn roots(self) -> u64 { self.roots }
    /// Number of distinct triples, exact in either direction.
    pub fn rows(self) -> u64 { self.rows }
    /// Whether the number of roots is exact in this synopsis.
    pub fn exact(self) -> bool { self.exact }
    /// Mean number of neighbors per participating root, rounded up.
    pub fn fanout(self) -> u64 { self.rows.div_ceil(self.roots.max(1)) }
}

/// Subjects with exactly this set of outgoing predicates; no subject-ID table is retained.
#[derive(Clone, Debug)]
pub struct CharacteristicSet {
    pub predicates: Vec<TermId>,
    pub subjects: u64,
    properties: BTreeMap<TermId, Property>,
}

/// Characteristic pairs (Gubichev and Neumann, EDBT 2014) of one predicate `p`: the triples `(s p o)` whose object
/// is itself a subject, counted by (characteristic set of `s`, characteristic set of `o`). Literals and IRIs that are
/// never subjects have no set and are not counted. At most `PAIRS_PER_PREDICATE` pairs are kept (the largest);
/// the triples of the others are summed in `other`.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct PredicatePairs {
    /// (subject set index, object set index, triples), sorted by (subject set, object set); every count is positive.
    pub pairs: Vec<(u32, u32, u64)>,
    /// Linked triples of this predicate whose pair is not in `pairs`.
    pub other: u64,
}

#[derive(Clone, Debug, Default)]
pub struct Stats {
    pub triple_count: u64,
    pub subject_count: u64,
    pub duplicate_triples_ignored: u64,
    characteristic_sets: Arc<Vec<CharacteristicSet>>,
    cs_lookup: Arc<FastHashMap<Vec<TermId>, usize>>,
    predicates: Arc<BTreeMap<TermId, Property>>,
    objects: Distinct,
    equality: [u64; 8],
    exact_counts: HashMap<TriplePattern, u64>,
    exact_object_cs_counts: HashMap<TriplePattern, Vec<u64>>,
    star_estimates: HashMap<Vec<TriplePattern>, f64>,
    planning_domains: HashMap<TriplePattern, Vec<(u32, f64)>>,
    /// Characteristic pairs by predicate (empty for statistics loaded from a `TLSTATS1` payload).
    char_pairs: Arc<BTreeMap<TermId, PredicatePairs>>,
    /// Ablation switch: when set, `estimate_bgp` ignores `char_pairs` (the pre-pairs estimates, bit for bit).
    char_pairs_off: bool,
}

#[derive(Debug)]
pub enum StatsError {
    Storage(crate::storage::StorageError),
    UnsortedSpo,
    UnequalBatchColumns,
}
impl fmt::Display for StatsError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{self:?}")
    }
}
impl std::error::Error for StatsError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::Storage(e) => Some(e),
            _ => None,
        }
    }
}
impl From<crate::storage::StorageError> for StatsError {
    fn from(e: crate::storage::StorageError) -> Self {
        Self::Storage(e)
    }
}

#[derive(Clone, Copy, Debug)]
pub struct Estimate {
    pub rows: f64,
    pub exact: bool,
}

impl Stats {
    /// Input must be lexicographically sorted SPO. Adjacent duplicate triples are ignored.
    /// The input is buffered: characteristic pairs need a second pass (see `from_snapshot`).
    pub fn from_spo(triples: impl IntoIterator<Item = [TermId; 3]>) -> Result<Self, StatsError> {
        let triples: Vec<_> = triples.into_iter().collect();
        let mut builder = Builder::default();
        for t in &triples {
            builder.push(*t)?;
        }
        let (mut stats, subjects, subject_sets) = builder.finish_parts();
        let mut pairs = PairSliceBuilder::new(&subjects, &subject_sets, 0);
        for t in triples {
            pairs.push(t);
        }
        stats.char_pairs = Arc::new(pairs.into_counts().finish());
        Ok(stats)
    }
    /// Two SPO passes. The first builds everything but the characteristic pairs, keeping each subject's set index
    /// (12 bytes per subject, the pairs' only large auxiliary memory); the second counts the pairs, looking the
    /// object's set up by binary search. Auxiliary memory is otherwise bounded object sketches + CS/property
    /// summaries + the largest subject group + at most `MAX_PAIR_KEYS` pair counters.
    pub fn from_snapshot(snapshot: &dyn Snapshot) -> Result<Self, StatsError> {
        Self::from_shard_scans(snapshot.scan_for_stats_shards())
    }
    /// The same two passes over any source that can start a fresh SPO scan each time it is asked (a snapshot's
    /// `scan_for_stats`, or an overlay's base alone, `Overlay::scan_base_for_stats`).
    pub fn from_scans<'a>(scan: impl Fn() -> StatsScan<'a>) -> Result<Self, StatsError> {
        let mut builder = Builder::default();
        for_each_triple(scan(), |t| builder.push(t))?;
        let (mut stats, subjects, subject_sets) = builder.finish_parts();
        let mut pairs = PairSliceBuilder::new(&subjects, &subject_sets, 0);
        for_each_triple(scan(), |t| {
            pairs.push(t);
            Ok(())
        })?;
        stats.char_pairs = Arc::new(pairs.into_counts().finish());
        Ok(stats)
    }
    /// Two SPO passes over disjoint, sorted, subject-aligned shards whose concatenation equals the full SPO order.
    /// With two or more shards, both passes run across a bounded worker pool (up to `available_parallelism`) and merge
    /// in deterministic shard order `0..shards.len()`, so the resulting synopsis and `encode()` depend only on the data
    /// and shard layout.
    pub fn from_shard_scans<'a>(shards: Vec<StatsShard<'a>>) -> Result<Self, StatsError> {
        use std::sync::atomic::{AtomicUsize, Ordering};

        if shards.is_empty() {
            return Ok(Self::default());
        }
        if shards.len() == 1 {
            let shard = &shards[0];
            let mut builder = Builder::default();
            for_each_triple(shard(), |t| builder.push(t))?;
            let (mut stats, subjects, subject_sets) = builder.finish_parts();
            let mut pairs = PairSliceBuilder::new(&subjects, &subject_sets, 0);
            for_each_triple(shard(), |t| {
                pairs.push(t);
                Ok(())
            })?;
            stats.char_pairs = Arc::new(pairs.into_counts().finish());
            return Ok(stats);
        }
        let workers = std::thread::available_parallelism()
            .map_or(1, |n| n.get())
            .min(shards.len());
        let next = AtomicUsize::new(0);
        let built: Vec<Builder> = std::thread::scope(|scope| {
            let next_ref = &next;
            let shards_ref = shards.as_slice();
            let handles: Vec<_> = (0..workers)
                .map(|_| {
                    scope.spawn(move || {
                        let mut out = Vec::new();
                        loop {
                            let idx = next_ref.fetch_add(1, Ordering::Relaxed);
                            if idx >= shards_ref.len() {
                                break;
                            }
                            let mut b = Builder::default();
                            for_each_triple((shards_ref[idx])(), |t| b.push(t))?;
                            b.flush_subject();
                            out.push((idx, b));
                        }
                        Ok::<_, StatsError>(out)
                    })
                })
                .collect();
            let mut slots: Vec<Option<Builder>> = (0..shards.len()).map(|_| None).collect();
            for h in handles {
                let items = match h.join() {
                    Ok(r) => r?,
                    Err(p) => std::panic::resume_unwind(p),
                };
                for (idx, b) in items {
                    slots[idx] = Some(b);
                }
            }
            Ok::<_, StatsError>(slots.into_iter().map(Option::unwrap).collect())
        })?;
        let mut offsets = Vec::with_capacity(built.len());
        let mut cursor = 0usize;
        for b in &built {
            offsets.push(cursor);
            cursor += b.subjects.len();
        }
        let (mut stats, subjects, subject_sets) = merge_builders(built)?;
        let next = AtomicUsize::new(0);
        let pair_parts: Vec<PairCounts> = std::thread::scope(|scope| {
            let next_ref = &next;
            let shards_ref = shards.as_slice();
            let offsets_ref = offsets.as_slice();
            let subjects_ref = subjects.as_slice();
            let sets_ref = subject_sets.as_slice();
            let handles: Vec<_> = (0..workers)
                .map(|_| {
                    scope.spawn(move || {
                        let mut out = Vec::new();
                        loop {
                            let idx = next_ref.fetch_add(1, Ordering::Relaxed);
                            if idx >= shards_ref.len() {
                                break;
                            }
                            let mut pairs =
                                PairSliceBuilder::new(subjects_ref, sets_ref, offsets_ref[idx]);
                            for_each_triple((shards_ref[idx])(), |t| {
                                pairs.push(t);
                                Ok(())
                            })?;
                            out.push((idx, pairs.into_counts()));
                        }
                        Ok::<_, StatsError>(out)
                    })
                })
                .collect();
            let mut slots: Vec<Option<PairCounts>> = (0..shards.len()).map(|_| None).collect();
            for h in handles {
                let items = match h.join() {
                    Ok(r) => r?,
                    Err(p) => std::panic::resume_unwind(p),
                };
                for (idx, counts) in items {
                    slots[idx] = Some(counts);
                }
            }
            Ok::<_, StatsError>(slots.into_iter().map(Option::unwrap).collect())
        })?;
        let merged_pairs = pair_parts
            .into_iter()
            .reduce(merge_pair_counts)
            .unwrap_or_default();
        stats.char_pairs = Arc::new(merged_pairs.finish());
        Ok(stats)
    }
    /// A single lookup in existing predicate statistics, without a data
    /// probe. Forward counts subjects exactly. Reverse counts objects
    /// exactly with a complete histogram, otherwise using the NDV sketch.
    /// An absent predicate returns None. Callers must match the active graph.
    pub fn predicate_degree(&self, predicate: TermId, reverse: bool) -> Option<Degree> {
        self.predicates.get(&predicate).map(|prop| prop.degree(reverse))
    }
    /// Number of characteristic sets (distinct predicate sets of the subjects) in the synopsis.
    pub fn characteristic_set_count(&self) -> usize {
        self.characteristic_sets.len()
    }
    /// Use (`true`, the default) or ignore the characteristic pairs in `estimate_bgp` (an ablation switch; with
    /// `false`, or with no pairs, every estimate is the pre-pairs one).
    pub fn set_char_pairs(&mut self, on: bool) {
        self.char_pairs_off = !on;
    }
    /// Whether `estimate_bgp` uses characteristic pairs: switched on and present.
    pub fn uses_char_pairs(&self) -> bool {
        !self.char_pairs_off && !self.char_pairs.is_empty()
    }
    /// The characteristic pairs of predicate `p`, if any of its objects is a subject.
    pub fn char_pairs(&self, p: TermId) -> Option<&PredicatePairs> {
        self.char_pairs.get(&p)
    }
    /// Fill query-specific exact prefix counts without retaining the snapshot or copying triples.
    /// Repeated-variable patterns need equality filtering; their estimates remain synopsis-based.
    pub fn cache_pattern_counts(
        &mut self,
        patterns: &[TriplePattern],
        snapshot: &dyn Snapshot,
    ) -> Result<(), StatsError> {
        let mut exact_counts = self.exact_counts.clone();
        let mut exact_object_cs_counts = self.exact_object_cs_counts.clone();
        for pattern in patterns {
            if has_repeated_variable(pattern) {
                continue;
            }
            let perm = scan_permutation(pattern, None);
            let slots = slots(pattern);
            let prefix: Vec<_> = perm
                .order()
                .iter()
                .take_while(|i| matches!(slots[**i], Slot::Const(_)))
                .map(|i| match slots[*i] {
                    Slot::Const(id) => id,
                    _ => unreachable!(),
                })
                .collect();
            let count = snapshot.count(perm, &prefix)?;
            exact_counts.insert(*pattern, count);
            // A small POS range can repair a bounded histogram's rare-object error without
            // executing a join. Large ranges retain the synopsis to cap planning overhead.
            if let (Slot::Var(_), Slot::Const(pred), Slot::Const(object)) =
                (pattern.s, pattern.p, pattern.o)
                && count <= MAX_CS_REFINEMENT_ROWS
                && self
                    .predicates
                    .get(&pred)
                    .is_some_and(|p| !p.frequencies_exact())
            {
                let mut counts = vec![0; self.characteristic_sets.len()];
                for batch in snapshot.scan(Perm::Pos, &[pred, object]) {
                    let batch = batch?;
                    if batch.cols.iter().any(|c| c.len() != batch.cols[0].len()) {
                        return Err(StatsError::UnequalBatchColumns);
                    }
                    for subject in &batch.cols[2] {
                        let mut predicates = BTreeSet::new();
                        for b in snapshot.scan(Perm::Spo, &[*subject]) {
                            let b = b?;
                            if b.cols.iter().any(|c| c.len() != b.cols[0].len()) {
                                return Err(StatsError::UnequalBatchColumns);
                            }
                            predicates.extend(b.cols[1].iter().copied());
                        }
                        let key: Vec<_> = predicates.into_iter().collect();
                        if let Some(&index) = self.cs_lookup.get(&key) {
                            counts[index] += 1;
                        }
                    }
                }
                exact_object_cs_counts.insert(*pattern, counts);
            }
        }
        self.exact_counts = exact_counts;
        self.exact_object_cs_counts = exact_object_cs_counts;
        self.star_estimates.clear();
        self.planning_domains.clear();
        Ok(())
    }
    /// Replace the exact row count of `pattern` with `rows`, the rows the executor will actually scan for it (e.g. an
    /// object ID range pushed down from a FILTER). Call after `cache_pattern_counts`; star estimates keep using the
    /// synopsis, so this only changes the pattern's own scan estimate.
    pub fn set_exact_count(&mut self, pattern: TriplePattern, rows: u64) {
        self.exact_counts.insert(pattern, rows);
        self.exact_object_cs_counts.remove(&pattern);
        self.star_estimates.clear();
        self.planning_domains.clear();
    }
    pub fn estimate_pattern(&self, pattern: &TriplePattern) -> Estimate {
        if let Some(n) = self.exact_counts.get(pattern) {
            return Estimate {
                rows: *n as f64,
                exact: true,
            };
        }
        let property = if let Slot::Const(p) = pattern.p {
            match self.predicates.get(&p) {
                Some(x) => Some(x),
                None => {
                    return Estimate {
                        rows: 0.0,
                        exact: true,
                    };
                }
            }
        } else {
            None
        };
        let n = property.map_or(self.triple_count, |p| p.triples);
        if n == 0 {
            return Estimate {
                rows: 0.0,
                exact: true,
            };
        }
        let mut rows = n as f64;
        let mut exact =
            !matches!(pattern.s, Slot::Const(_)) && !matches!(pattern.o, Slot::Const(_));
        if let Slot::Const(o) = pattern.o {
            if let Some(p) = property {
                rows = p.estimate_object(o).min(rows);
                exact = p.frequencies_exact() && !matches!(pattern.s, Slot::Const(_));
            } else {
                rows /= self.objects.count().max(1.0);
                exact = false;
            }
        }
        if matches!(pattern.s, Slot::Const(_)) {
            rows /= property.map_or(self.subject_count, Property::subject_count).max(1) as f64;
            exact = false;
        }
        let mask = variable_equality_mask(pattern);
        if mask != 0 {
            let eq = property.map_or(&self.equality, |p| &p.equality);
            let equal_rows: u64 = eq
                .iter()
                .enumerate()
                .filter(|(i, _)| i & mask == mask)
                .map(|(_, c)| *c)
                .sum();
            rows *= equal_rows as f64 / n as f64;
            // With no S/O constants the mask count itself is exact.
            exact = !matches!(pattern.s, Slot::Const(_)) && !matches!(pattern.o, Slot::Const(_));
        }
        Estimate {
            rows: cardinal(rows),
            exact,
        }
    }
    /// Characteristic-set stars, then uniform NDV selectivity between remaining groups/chains.
    /// Estimates guide plans; approximate zero is never used as a correctness filter.
    pub fn estimate_bgp(&self, patterns: &[TriplePattern]) -> f64 {
        self.estimate_bgp_with_scratch(patterns, &mut BgpScratch::default())
    }
    pub(crate) fn estimate_bgp_with_scratch(
        &self,
        patterns: &[TriplePattern],
        scratch: &mut BgpScratch,
    ) -> f64 {
        if patterns.is_empty() {
            return 1.0;
        }
        scratch.unique.clear();
        for p in patterns {
            if !scratch.unique.contains(p) {
                scratch.unique.push(*p);
            }
        }
        scratch.keyed.clear();
        for (idx, p) in scratch.unique.iter().enumerate() {
            let key = match p.s {
                Slot::Var(v) => (0u8, u64::from(v)),
                Slot::Const(id) => (1u8, id.0),
            };
            scratch.keyed.push((key, idx));
        }
        scratch.keyed.sort_unstable();
        scratch.by_subject_flat.clear();
        scratch.by_subject_ranges.clear();
        let mut group_start = 0usize;
        let mut prev_key = scratch.keyed[0].0;
        for &(key, idx) in &scratch.keyed {
            if key != prev_key {
                scratch
                    .by_subject_ranges
                    .push((group_start, scratch.by_subject_flat.len()));
                group_start = scratch.by_subject_flat.len();
                prev_key = key;
            }
            scratch.by_subject_flat.push(scratch.unique[idx]);
        }
        scratch
            .by_subject_ranges
            .push((group_start, scratch.by_subject_flat.len()));

        let num_groups = scratch.by_subject_ranges.len();
        scratch.group_patterns.clear();
        scratch.groups.clear();
        scratch.merged.clear();
        scratch.merged.resize(num_groups, false);
        if self.uses_char_pairs() && num_groups >= 2 {
            // Stars linked subject-to-object become one group whose rows come from the characteristic pairs; the
            // loop below joins it to the rest exactly as it joins any other group.
            let components = self.pair_components(
                &scratch.by_subject_flat,
                &scratch.by_subject_ranges,
                &mut scratch.pair,
            );
            for (members, rows) in components {
                let start = scratch.group_patterns.len();
                for g in members {
                    scratch.merged[g] = true;
                    let (s, e) = scratch.by_subject_ranges[g];
                    scratch
                        .group_patterns
                        .extend_from_slice(&scratch.by_subject_flat[s..e]);
                }
                scratch
                    .groups
                    .push((start, scratch.group_patterns.len(), rows));
            }
        }
        for i in 0..num_groups {
            if scratch.merged[i] {
                continue;
            }
            let (s, e) = scratch.by_subject_ranges[i];
            let group = &scratch.by_subject_flat[s..e];
            if let Some(rows) = self.estimate_star(group) {
                let start = scratch.group_patterns.len();
                scratch.group_patterns.extend_from_slice(group);
                scratch
                    .groups
                    .push((start, scratch.group_patterns.len(), rows));
            } else {
                for &p in group {
                    let start = scratch.group_patterns.len();
                    scratch.group_patterns.push(p);
                    scratch
                        .groups
                        .push((start, start + 1, self.estimate_pattern(&p).rows));
                }
            }
        }
        scratch.groups.sort_by(|a, b| a.2.total_cmp(&b.2));
        scratch.seen.clear();
        let mut rows = 1.0;
        for &(start, end, count) in &scratch.groups {
            self.fill_variable_domains(&scratch.group_patterns[start..end], &mut scratch.domains);
            rows = cardinal(rows * count);
            for &(var, ndv) in &scratch.domains {
                let ndv = ndv.min(count.max(1.0)).max(1.0);
                if let Some((_, prior)) = scratch.seen.iter_mut().find(|(v, _)| *v == var) {
                    rows /= prior.max(ndv);
                    *prior = prior.min(ndv);
                } else {
                    scratch.seen.push((var, ndv));
                }
            }
            rows = cardinal(rows);
        }
        rows
    }
    fn estimate_star(&self, group: &[TriplePattern]) -> Option<f64> {
        if let Some(rows) = self.star_estimates.get(group) {
            return Some(*rows);
        }
        if group.len() < 2 || group.iter().any(|p| !matches!(p.p, Slot::Const(_))) {
            return None;
        }
        for (i, p) in group.iter().enumerate() {
            if let Slot::Var(v) = p.o
                && (p.s == p.o || group[..i].iter().any(|q| q.o == Slot::Var(v)))
            {
                return None;
            }
        }
        if matches!(group[0].s, Slot::Const(_))
            && group.iter().all(|p| self.exact_counts.contains_key(p))
        {
            return Some(
                group
                    .iter()
                    .fold(1.0, |n, p| cardinal(n * self.exact_counts[p] as f64)),
            );
        }
        let mut total = 0.0;
        for (cs_index, cs) in self.characteristic_sets.iter().enumerate() {
            total = cardinal(total + self.cs_star_rows(cs_index, cs, group));
        }
        if matches!(group[0].s, Slot::Const(_)) {
            total /= self.subject_count.max(1) as f64;
        }
        Some(cardinal(total))
    }
    /// Rows of the star `group` (constant predicates) over the subjects of set `cs`: the set's subjects times each
    /// pattern's matching triples per subject (multiplicity independence within the set); zero if a predicate is
    /// missing from the set. A constant object uses the set's own object frequencies (or the exact per-set counts
    /// `cache_pattern_counts` gathered).
    fn cs_star_rows(&self, cs_index: usize, cs: &CharacteristicSet, group: &[TriplePattern]) -> f64 {
        let mut rows = cs.subjects as f64;
        for p in group {
            let Slot::Const(pred) = p.p else {
                unreachable!()
            };
            if let Some(prop) = cs.properties.get(&pred) {
                let matching = match p.o {
                    Slot::Const(o) => self.exact_object_cs_counts.get(p).map_or_else(
                        || prop.estimate_object(o),
                        |counts| counts[cs_index] as f64,
                    ),
                    Slot::Var(_) => prop.triples as f64,
                };
                rows = cardinal(rows * matching / cs.subjects as f64);
            } else {
                return 0.0;
            }
        }
        rows
    }
    /// Per characteristic set, the rows of star `group` over that set's subjects. A single pattern with an exact
    /// count is scaled to sum to it (the sets then only say where its rows are).
    fn star_vector(&self, group: &[TriplePattern]) -> Vec<f64> {
        let mut w: Vec<f64> = self
            .characteristic_sets
            .iter()
            .enumerate()
            .map(|(i, cs)| self.cs_star_rows(i, cs, group))
            .collect();
        if group.len() == 1
            && let Some(&n) = self.exact_counts.get(&group[0])
        {
            let sum: f64 = w.iter().sum();
            if sum > 0.0 {
                let scale = n as f64 / sum;
                for x in &mut w {
                    *x = cardinal(*x * scale);
                }
            }
        }
        w
    }
    /// Characteristic-pair estimates (Gubichev and Neumann, EDBT 2014) for the parts of a BGP where stars are joined
    /// subject-to-object. `groups` are the BGP's patterns grouped by subject. A star is a group with a variable
    /// subject and constant predicates, no pattern `?x p ?x` and no object variable repeated inside it. A link is a
    /// pattern `?a p ?b` of star A whose object `?b` is the subject of another star B and occurs nowhere else in the
    /// BGP. Linked stars form components; each component that is a tree, and whose other variables each occur once
    /// in it, is estimated as
    ///
    ///   sum over an assignment of a characteristic set to every star of
    ///     prod over stars S of rows_S(cs_S) * prod over links (A -p-> B) of pairs_p(cs_A, cs_B) / (triples_p(cs_A) * subjects(cs_B))
    ///
    /// where `rows_S(cs)` is `cs_star_rows` (so constant objects are filtered with the per-set object statistics,
    /// which is what tells producers' `country` from reviewers'), `pairs_p` the pair counts, `triples_p(cs)` the
    /// set's `p` triples (the link's own multiplicity in `rows_A`, replaced by the pair count) and `subjects(cs)` the
    /// set's subjects. A sum-product over the tree computes it in one pass per link. The `other` bucket is spread
    /// independently: in proportion to the subject set's `p` triples and the object set's subjects. Sets incompatible
    /// with a star's predicates have `rows_S = 0`, so only compatible pairs count. A component whose estimate is zero
    /// (or not finite), or with a link predicate without pairs, is not returned: its stars keep the independence
    /// estimate.
    fn pair_components(
        &self,
        flat: &[TriplePattern],
        ranges: &[(usize, usize)],
        scratch: &mut PairScratch,
    ) -> Vec<(Vec<usize>, f64)> {
        let group_slice = |i: usize| &flat[ranges[i].0..ranges[i].1];
        let star_ok = |g: &[TriplePattern]| {
            matches!(g[0].s, Slot::Var(_))
                && g.iter().enumerate().all(|(i, p)| {
                    matches!(p.p, Slot::Const(_))
                        && p.s != p.o
                        && match p.o {
                            Slot::Var(v) => !g[..i].iter().any(|q| q.o == Slot::Var(v)),
                            Slot::Const(_) => true,
                        }
                })
        };
        scratch.eligible.clear();
        scratch.star_of.clear();
        for (i, &(s, e)) in ranges.iter().enumerate() {
            let ok = star_ok(&flat[s..e]);
            scratch.eligible.push(ok);
            if let (true, Slot::Var(v)) = (ok, flat[s].s) {
                scratch.star_of.push((v, i));
            }
        }
        if scratch.star_of.len() < 2 {
            return Vec::new();
        }
        scratch.occurrences.clear();
        for p in flat {
            for s in slots(p) {
                if let Slot::Var(v) = s {
                    if let Some((_, c)) = scratch.occurrences.iter_mut().find(|(k, _)| *k == v) {
                        *c += 1;
                    } else {
                        scratch.occurrences.push((v, 1));
                    }
                }
            }
        }
        scratch.links.clear();
        for a in 0..ranges.len() {
            if !scratch.eligible[a] {
                continue;
            }
            for (k, p) in group_slice(a).iter().enumerate() {
                if let Slot::Var(v) = p.o
                    && let Ok(pos) = scratch.star_of.binary_search_by_key(&v, |&(k, _)| k)
                {
                    let b = scratch.star_of[pos].1;
                    if b != a
                        && scratch
                            .occurrences
                            .iter()
                            .find(|(k, _)| *k == v)
                            .is_some_and(|&(_, count)| count == group_slice(b).len() + 1)
                    {
                        scratch.links.push(Link { from: a, pattern: k, to: b });
                    }
                }
            }
        }
        if scratch.links.is_empty() {
            return Vec::new();
        }
        // Components of the link graph (union-find over group indices).
        let mut parent: Vec<usize> = (0..ranges.len()).collect();
        fn find(parent: &mut [usize], mut i: usize) -> usize {
            while parent[i] != i {
                parent[i] = parent[parent[i]];
                i = parent[i];
            }
            i
        }
        for l in &scratch.links {
            let (x, y) = (find(&mut parent, l.from), find(&mut parent, l.to));
            if x != y {
                parent[x] = y;
            }
        }
        let mut components: BTreeMap<usize, (Vec<usize>, Vec<Link>)> = BTreeMap::new();
        for l in &scratch.links {
            let r = find(&mut parent, l.from);
            components.entry(r).or_default().1.push(*l);
        }
        for g in 0..ranges.len() {
            let r = find(&mut parent, g);
            if let Some(c) = components.get_mut(&r) {
                c.0.push(g);
            }
        }
        let mut out = Vec::new();
        for (members, links) in components.into_values() {
            if links.len() + 1 != members.len() {
                continue; // a cycle of links: keep the independence estimate
            }
            // Every variable of the component: a star subject occurs in its star (plus once if linked into);
            // any other variable occurs once. Otherwise a join inside the component would be ignored.
            let mut inside: BTreeMap<u32, usize> = BTreeMap::new();
            for &g in &members {
                for p in group_slice(g) {
                    for v in slots(p).into_iter().filter_map(|s| if let Slot::Var(v) = s { Some(v) } else { None }) {
                        *inside.entry(v).or_default() += 1;
                    }
                }
            }
            let consistent = inside.iter().all(|(&v, n)| {
                match scratch.star_of.binary_search_by_key(&v, |&(k, _)| k) {
                    Ok(pos) if members.contains(&scratch.star_of[pos].1) => {
                        let b = scratch.star_of[pos].1;
                        *n == group_slice(b).len() + usize::from(links.iter().any(|l| l.to == b))
                    }
                    _ => *n == 1,
                }
            });
            if !consistent {
                continue;
            }
            let vectors: BTreeMap<usize, Vec<f64>> =
                members.iter().map(|&g| (g, self.star_vector(group_slice(g)))).collect();
            let Some(w) = self.absorb(members[0], None, flat, ranges, &links, &vectors) else {
                continue;
            };
            let rows = cardinal(w.iter().sum());
            if rows > 0.0 && rows.is_finite() {
                out.push((members, rows));
            }
        }
        out
    }
    /// The sum-product step of `pair_components`: star `node`'s per-set rows with every subtree hanging off it
    /// (except through `parent_link`) folded in. `None` if a link predicate has no pairs.
    fn absorb(
        &self,
        node: usize,
        parent_link: Option<usize>,
        flat: &[TriplePattern],
        ranges: &[(usize, usize)],
        links: &[Link],
        vectors: &BTreeMap<usize, Vec<f64>>,
    ) -> Option<Vec<f64>> {
        let sets = &self.characteristic_sets;
        let mut w = vectors[&node].clone();
        for (li, l) in links.iter().enumerate() {
            if Some(li) == parent_link || (l.from != node && l.to != node) {
                continue;
            }
            let Slot::Const(pred) = flat[ranges[l.from].0 + l.pattern].p else {
                unreachable!()
            };
            let table = self.char_pairs.get(&pred)?;
            let total_triples = self.predicates.get(&pred)?.triples.max(1) as f64;
            let subject_count = self.subject_count.max(1) as f64;
            let triples_in = |cs: usize| sets[cs].properties.get(&pred).map_or(0.0, |p| p.triples as f64);
            let subjects_in = |cs: usize| sets[cs].subjects.max(1) as f64;
            let mut msg = vec![0.0; sets.len()];
            if l.from == node {
                // Node is the subject side: per subject set, the object-side rows each `p` triple reaches.
                let child = self.absorb(l.to, Some(li), flat, ranges, links, vectors)?;
                for &(cs, co, n) in &table.pairs {
                    let (cs, co) = (cs as usize, co as usize);
                    msg[cs] += n as f64 * child[co] / subjects_in(co);
                }
                if table.other > 0 {
                    let per = table.other as f64 * child.iter().sum::<f64>() / subject_count / total_triples;
                    for (cs, m) in msg.iter_mut().enumerate() {
                        *m += per * triples_in(cs);
                    }
                }
                for (cs, x) in w.iter_mut().enumerate() {
                    let t = triples_in(cs);
                    *x = if *x > 0.0 && t > 0.0 { cardinal(*x * msg[cs] / t) } else { 0.0 };
                }
            } else {
                // Node is the object side: per object set, the subject-side rows whose `p` triples reach it.
                let child = self.absorb(l.from, Some(li), flat, ranges, links, vectors)?;
                for &(cs, co, n) in &table.pairs {
                    let (cs, co) = (cs as usize, co as usize);
                    let t = triples_in(cs);
                    if t > 0.0 {
                        msg[co] += n as f64 * child[cs] / t;
                    }
                }
                if table.other > 0 {
                    let per = table.other as f64 * child.iter().sum::<f64>() / total_triples / subject_count;
                    for (co, m) in msg.iter_mut().enumerate() {
                        *m += per * sets[co].subjects as f64;
                    }
                }
                for (co, x) in w.iter_mut().enumerate() {
                    *x = if *x > 0.0 { cardinal(*x * msg[co] / subjects_in(co)) } else { 0.0 };
                }
            }
        }
        Some(w)
    }
    /// Compile star-subset estimates once for a bounded DP query. Each CS property
    /// is looked up once per pattern; subset products reuse the same ascending
    /// multiplication/division order as estimate_star, preserving its rounding.
    pub(crate) fn for_planning(&self, patterns: &[TriplePattern]) -> Self {
        let mut prepared = self.clone();
        prepared.star_estimates.clear();
        prepared.planning_domains.clear();
        for p in patterns {
            let mut domains = Vec::new();
            self.fill_variable_domains(&[*p], &mut domains);
            prepared.planning_domains.insert(*p, domains);
        }
        let mut groups: BTreeMap<(u8, u64), Vec<TriplePattern>> = BTreeMap::new();
        for p in patterns {
            let key = match p.s {
                Slot::Var(v) => (0, u64::from(v)),
                Slot::Const(id) => (1, id.0),
            };
            let group = groups.entry(key).or_default();
            if !group.contains(p) {
                group.push(*p);
            }
        }
        for group in groups.into_values() {
            let n = group.len();
            if !(2..=10).contains(&n) || group.iter().any(|p| !matches!(p.p, Slot::Const(_))) {
                continue;
            }
            let mut objects = BTreeSet::new();
            if group
                .iter()
                .any(|p| matches!(p.o, Slot::Var(v) if p.s == p.o || !objects.insert(v)))
            {
                continue;
            }
            if matches!(group[0].s, Slot::Const(_))
                && group.iter().all(|p| self.exact_counts.contains_key(p))
            {
                continue;
            }
            let full = 1usize << n;
            let mut totals = vec![0.0; full];
            let mut products = vec![0.0; full];
            let mut matching = vec![0.0; n];
            for (cs_index, cs) in self.characteristic_sets.iter().enumerate() {
                let mut present = 0usize;
                for (i, p) in group.iter().enumerate() {
                    let Slot::Const(pred) = p.p else {
                        unreachable!()
                    };
                    matching[i] = cs.properties.get(&pred).map_or(0.0, |prop| match p.o {
                        Slot::Const(o) => self.exact_object_cs_counts.get(p).map_or_else(
                            || prop.estimate_object(o),
                            |counts| counts[cs_index] as f64,
                        ),
                        Slot::Var(_) => prop.triples as f64,
                    });
                    if matching[i] > 0.0 {
                        present |= 1 << i;
                    }
                }
                if present.count_ones() < 2 {
                    continue;
                }
                products[0] = cs.subjects as f64;
                for mask in 1usize..full {
                    if mask & !present != 0 {
                        continue;
                    }
                    let i = (usize::BITS - 1 - mask.leading_zeros()) as usize;
                    let prior = mask ^ (1 << i);
                    products[mask] = cardinal(products[prior] * matching[i] / cs.subjects as f64);
                    if mask.count_ones() >= 2 {
                        totals[mask] = cardinal(totals[mask] + products[mask]);
                    }
                }
            }
            for (mask, total) in totals.into_iter().enumerate().skip(1) {
                if mask.count_ones() < 2 {
                    continue;
                }
                let key = group
                    .iter()
                    .enumerate()
                    .filter(|(i, _)| mask & (1 << i) != 0)
                    .map(|(_, p)| *p)
                    .collect();
                let rows = if matches!(group[0].s, Slot::Const(_)) {
                    total / self.subject_count.max(1) as f64
                } else {
                    total
                };
                prepared.star_estimates.insert(key, cardinal(rows));
            }
        }
        prepared
    }
    pub(crate) fn variable_domains(&self, patterns: &[TriplePattern]) -> BTreeMap<u32, f64> {
        let mut buf = Vec::new();
        self.fill_variable_domains(patterns, &mut buf);
        buf.into_iter().collect()
    }
    fn fill_variable_domains(&self, patterns: &[TriplePattern], out: &mut Vec<(u32, f64)>) {
        out.clear();
        let mut insert = |var: u32, domain: f64| {
            if let Some((_, old)) = out.iter_mut().find(|(v, _)| *v == var) {
                *old = old.min(domain);
            } else {
                out.push((var, domain));
            }
        };
        for p in patterns {
            if let Some(domains) = self.planning_domains.get(p) {
                for &(var, domain) in domains {
                    insert(var, domain);
                }
                continue;
            }
            let property = if let Slot::Const(id) = p.p {
                self.predicates.get(&id)
            } else {
                None
            };
            for (i, slot) in slots(p).into_iter().enumerate() {
                if let Slot::Var(v) = slot {
                    let domain = match i {
                        0 => property.map_or(self.subject_count, Property::subject_count) as f64,
                        1 => self.predicates.len() as f64,
                        _ => property.map_or_else(|| self.objects.count(), Property::ndv_objects),
                    }
                    .max(1.0);
                    insert(v, domain);
                }
            }
        }
        out.sort_unstable_by_key(|&(v, _)| v);
    }
}

/// Reusable scratch buffers for `Stats::estimate_bgp_with_scratch`.
#[derive(Default)]
pub(crate) struct BgpScratch {
    unique: Vec<TriplePattern>,
    keyed: Vec<((u8, u64), usize)>,
    by_subject_flat: Vec<TriplePattern>,
    by_subject_ranges: Vec<(usize, usize)>,
    merged: Vec<bool>,
    group_patterns: Vec<TriplePattern>,
    groups: Vec<(usize, usize, f64)>,
    seen: Vec<(u32, f64)>,
    domains: Vec<(u32, f64)>,
    pair: PairScratch,
}

#[derive(Default)]
struct PairScratch {
    eligible: Vec<bool>,
    star_of: Vec<(u32, usize)>,
    occurrences: Vec<(u32, usize)>,
    links: Vec<Link>,
}

/// A subject-to-object join between two stars of a BGP: pattern `pattern` of group `from` has as object the
/// subject of group `to`.
#[derive(Clone, Copy, Debug)]
struct Link {
    from: usize,
    pattern: usize,
    to: usize,
}

#[derive(Default)]
struct Builder {
    stats: Stats,
    last: Option<[TermId; 3]>,
    current: Vec<[TermId; 3]>,
    pred_buf: Vec<TermId>,
    predicates: FastHashMap<TermId, Property>,
    characteristic_sets: Vec<CharacteristicSet>,
    cs_index: FastHashMap<Vec<TermId>, usize>,
    /// Every subject in SPO order, and its characteristic set (for the characteristic-pair pass).
    subjects: Vec<TermId>,
    subject_sets: Vec<u32>,
}
impl Builder {
    fn push(&mut self, t: [TermId; 3]) -> Result<(), StatsError> {
        if let Some(last) = self.last {
            if t < last {
                return Err(StatsError::UnsortedSpo);
            }
            if t == last {
                self.stats.duplicate_triples_ignored += 1;
                return Ok(());
            }
            if t[0] != last[0] {
                self.flush_subject();
            }
        }
        self.stats.triple_count += 1;
        self.stats.objects.add(t[2]);
        self.stats.equality[equality_mask(t)] += 1;
        self.current.push(t);
        self.last = Some(t);
        Ok(())
    }
    fn flush_subject(&mut self) {
        if self.current.is_empty() {
            return;
        }
        self.stats.subject_count += 1;
        // `self.current` is in SPO order for one subject, so `t[1]` is non-decreasing.
        self.pred_buf.clear();
        let mut prev_p = None;
        for t in &self.current {
            if prev_p != Some(t[1]) {
                self.pred_buf.push(t[1]);
                prev_p = Some(t[1]);
            }
        }
        let index = if let Some(&idx) = self.cs_index.get(self.pred_buf.as_slice()) {
            idx
        } else {
            let key = self.pred_buf.clone();
            let idx = self.characteristic_sets.len();
            self.characteristic_sets.push(CharacteristicSet {
                predicates: key.clone(),
                subjects: 0,
                properties: BTreeMap::new(),
            });
            self.cs_index.insert(key, idx);
            idx
        };
        self.subjects.push(self.current[0][0]);
        self.subject_sets.push(index as u32);
        let cs = &mut self.characteristic_sets[index];
        cs.subjects += 1;
        // Coalesce contiguous runs of identical (s, p) so each predicate map is probed once per run.
        let mut i = 0;
        while i < self.current.len() {
            let p = self.current[i][1];
            let mut end = i + 1;
            while end < self.current.len() && self.current[end][1] == p {
                end += 1;
            }
            let global_prop = self.predicates.entry(p).or_default();
            global_prop.add_subject();
            let cs_prop = cs.properties.entry(p).or_default();
            for &t in &self.current[i..end] {
                global_prop.add(t);
                cs_prop.add(t);
            }
            i = end;
        }
        self.current.clear();
    }
}

fn for_each_triple(
    scan: StatsScan<'_>,
    mut f: impl FnMut([TermId; 3]) -> Result<(), StatsError>,
) -> Result<(), StatsError> {
    for batch in scan {
        let batch = batch?;
        let n = batch.cols[0].len();
        if batch.cols[1].len() != n || batch.cols[2].len() != n {
            return Err(StatsError::UnequalBatchColumns);
        }
        for i in 0..n {
            f([batch.cols[0][i], batch.cols[1][i], batch.cols[2][i]])?;
        }
    }
    Ok(())
}

/// Merge subject-disjoint, sorted shard builders in deterministic shard order `0..W`.
fn merge_builders(shards: Vec<Builder>) -> Result<(Stats, Vec<TermId>, Vec<u32>), StatsError> {
    let total_subjects: usize = shards.iter().map(|b| b.subjects.len()).sum();
    let mut iter = shards.into_iter();
    let Some(mut merged) = iter.next() else {
        return Ok((Stats::default(), Vec::new(), Vec::new()));
    };
    merged.subjects.reserve(total_subjects.saturating_sub(merged.subjects.len()));
    merged
        .subject_sets
        .reserve(total_subjects.saturating_sub(merged.subject_sets.len()));
    for other in iter {
        if other.subjects.is_empty() {
            merged.stats.duplicate_triples_ignored += other.stats.duplicate_triples_ignored;
            continue;
        }
        if merged.subjects.last().is_some_and(|&last| last >= other.subjects[0]) {
            return Err(StatsError::UnsortedSpo);
        }
        merged.stats.triple_count += other.stats.triple_count;
        merged.stats.subject_count += other.stats.subject_count;
        merged.stats.duplicate_triples_ignored += other.stats.duplicate_triples_ignored;
        merged.stats.objects.merge(&other.stats.objects);
        for (a, &b) in merged.stats.equality.iter_mut().zip(&other.stats.equality) {
            *a += b;
        }
        let mut other_preds: Vec<_> = other.predicates.into_iter().collect();
        other_preds.sort_unstable_by_key(|(p, _)| *p);
        for (p, prop) in other_preds {
            merged.predicates.entry(p).or_default().merge(&prop);
        }
        let mut remap = Vec::with_capacity(other.characteristic_sets.len());
        for other_cs in other.characteristic_sets {
            let idx = if let Some(&existing) = merged.cs_index.get(other_cs.predicates.as_slice()) {
                let target = &mut merged.characteristic_sets[existing];
                target.subjects += other_cs.subjects;
                for (p, prop) in other_cs.properties {
                    target.properties.entry(p).or_default().merge(&prop);
                }
                existing
            } else {
                let idx = merged.characteristic_sets.len();
                merged.cs_index.insert(other_cs.predicates.clone(), idx);
                merged.characteristic_sets.push(other_cs);
                idx
            };
            remap.push(idx as u32);
        }
        merged.subjects.extend(other.subjects);
        merged
            .subject_sets
            .extend(other.subject_sets.into_iter().map(|s| remap[s as usize]));
    }
    Ok(merged.finish_parts())
}

#[derive(Default)]
struct PairCounts {
    counts: FastHashMap<(TermId, u32, u32), u64>,
    other: BTreeMap<TermId, u64>,
}
impl PairCounts {
    /// Keep the `PAIRS_PER_PREDICATE` largest pairs of each predicate (ties by set indices), the rest into `other`.
    fn finish(self) -> BTreeMap<TermId, PredicatePairs> {
        let mut by_predicate: BTreeMap<TermId, Vec<(u32, u32, u64)>> = BTreeMap::new();
        for ((p, cs, co), n) in self.counts {
            by_predicate.entry(p).or_default().push((cs, co, n));
        }
        let mut out: BTreeMap<TermId, PredicatePairs> = self
            .other
            .into_iter()
            .map(|(p, other)| (p, PredicatePairs { pairs: Vec::new(), other }))
            .collect();
        for (p, mut pairs) in by_predicate {
            pairs.sort_by(|a, b| b.2.cmp(&a.2).then((a.0, a.1).cmp(&(b.0, b.1))));
            let rest: u64 = pairs.iter().skip(PAIRS_PER_PREDICATE).map(|x| x.2).sum();
            pairs.truncate(PAIRS_PER_PREDICATE);
            pairs.sort_by_key(|x| (x.0, x.1));
            let entry = out.entry(p).or_default();
            entry.pairs = pairs;
            entry.other += rest;
        }
        out
    }
}

fn merge_pair_counts(mut acc: PairCounts, other: PairCounts) -> PairCounts {
    for (p, n) in other.other {
        *acc.other.entry(p).or_default() += n;
    }
    if acc.counts.len() + other.counts.len() <= MAX_PAIR_KEYS {
        for (key, n) in other.counts {
            *acc.counts.entry(key).or_default() += n;
        }
    } else {
        let mut entries: Vec<_> = other.counts.into_iter().collect();
        entries.sort_unstable_by_key(|&(k, _)| k);
        for (key, n) in entries {
            if let Some(v) = acc.counts.get_mut(&key) {
                *v += n;
            } else if acc.counts.len() < MAX_PAIR_KEYS {
                acc.counts.insert(key, n);
            } else {
                *acc.other.entry(key.0).or_default() += n;
            }
        }
    }
    acc
}

impl Builder {
    fn finish_parts(mut self) -> (Stats, Vec<TermId>, Vec<u32>) {
        self.flush_subject();
        self.stats.predicates = Arc::new(self.predicates.into_iter().collect());
        self.stats.characteristic_sets = Arc::new(self.characteristic_sets);
        self.stats.cs_lookup = Arc::new(self.cs_index);
        (self.stats, self.subjects, self.subject_sets)
    }
}

/// Second pass over the same sorted SPO input (or one subject-aligned shard of it): counts characteristic pairs.
struct PairSliceBuilder<'a> {
    subjects: &'a [TermId],
    subject_sets: &'a [u32],
    min_subject: TermId,
    max_subject: TermId,
    /// Position of the current subject in `subjects` (starts at this shard's offset).
    at: usize,
    last: Option<[TermId; 3]>,
    counts: PairCounts,
}
impl<'a> PairSliceBuilder<'a> {
    fn new(subjects: &'a [TermId], subject_sets: &'a [u32], start_at: usize) -> Self {
        let min_subject = subjects.first().copied().unwrap_or(TermId(u64::MAX));
        let max_subject = subjects.last().copied().unwrap_or(TermId(0));
        Self {
            subjects,
            subject_sets,
            min_subject,
            max_subject,
            at: start_at,
            last: None,
            counts: PairCounts::default(),
        }
    }
    fn push(&mut self, t: [TermId; 3]) {
        if self.last == Some(t) {
            return;
        }
        self.last = Some(t);
        if matches!(id_tag::of(t[2]), id_tag::LITERAL | id_tag::INLINE)
            || t[2] < self.min_subject
            || t[2] > self.max_subject
        {
            return;
        }
        while self.at < self.subjects.len() && self.subjects[self.at] < t[0] {
            self.at += 1;
        }
        // The first pass saw the same input, so the subject is always found; skip rather than panic if not.
        if self.subjects.get(self.at) != Some(&t[0]) {
            return;
        }
        let Ok(o) = self.subjects.binary_search(&t[2]) else {
            return;
        };
        let key = (t[1], self.subject_sets[self.at], self.subject_sets[o]);
        if let Some(n) = self.counts.counts.get_mut(&key) {
            *n += 1;
        } else if self.counts.counts.len() < MAX_PAIR_KEYS {
            self.counts.counts.insert(key, 1);
        } else {
            *self.counts.other.entry(t[1]).or_default() += 1;
        }
    }
    fn into_counts(self) -> PairCounts {
        self.counts
    }
}

pub(crate) fn slots(p: &TriplePattern) -> [Slot; 3] {
    [p.s, p.p, p.o]
}
pub(crate) fn variables(p: &TriplePattern) -> BTreeSet<u32> {
    slots(p)
        .into_iter()
        .filter_map(|s| if let Slot::Var(v) = s { Some(v) } else { None })
        .collect()
}
pub(crate) fn cardinal(n: f64) -> f64 {
    if n.is_nan() || n < 0.0 {
        0.0
    } else {
        n.min(MAX_CARD)
    }
}
fn equality_mask(t: [TermId; 3]) -> usize {
    usize::from(t[0] == t[1]) | (usize::from(t[0] == t[2]) << 1) | (usize::from(t[1] == t[2]) << 2)
}
fn variable_equality_mask(p: &TriplePattern) -> usize {
    let s = slots(p);
    let eq = |a, b| matches!((s[a],s[b]),(Slot::Var(x),Slot::Var(y)) if x==y);
    usize::from(eq(0, 1)) | (usize::from(eq(0, 2)) << 1) | (usize::from(eq(1, 2)) << 2)
}
pub(crate) fn has_repeated_variable(p: &TriplePattern) -> bool {
    variable_equality_mask(p) != 0
}

/// Constants first, then preferred sort variable (for an index-ordered merge input).
pub fn scan_permutation(pattern: &TriplePattern, preferred: Option<u32>) -> Perm {
    Perm::ALL
        .into_iter()
        .max_by_key(|perm| {
            let s = slots(pattern);
            let order = perm.order();
            let constants = order
                .iter()
                .take_while(|i| matches!(s[**i], Slot::Const(_)))
                .count();
            let sorted = order.iter().skip(constants).find_map(|i| {
                if let Slot::Var(v) = s[*i] {
                    Some(v)
                } else {
                    None
                }
            });
            (
                constants,
                u8::from(preferred.is_some() && preferred == sorted),
            )
        })
        .unwrap()
}

/// Zero-aware q-error. A false zero (either direction) is infinite, never hidden by a +1 floor.
pub fn q_error(estimate: f64, actual: u64) -> f64 {
    if !estimate.is_finite() || estimate < 0.0 {
        return f64::INFINITY;
    }
    if estimate == 0.0 && actual == 0 {
        1.0
    } else if estimate == 0.0 || actual == 0 {
        f64::INFINITY
    } else {
        (estimate / actual as f64).max(actual as f64 / estimate)
    }
}

#[cfg(test)]
mod sketch_tests {
    use super::*;
    #[test]
    fn compiled_star_subsets_preserve_estimate_bits() {
        for seed in 0..12u64 {
            let mut triples = Vec::new();
            for subject in 1..=80u64 {
                for pred in 10..=15u64 {
                    if (subject * 3 + pred + seed) % 5 == 0 {
                        continue;
                    }
                    for degree in 0..1 + (subject + pred + seed) % 3 {
                        triples.push([
                            TermId(subject),
                            TermId(pred),
                            TermId(100 + (subject + degree + seed) % 7),
                        ]);
                    }
                }
            }
            triples.sort();
            triples.dedup();
            let stats = Stats::from_spo(triples).unwrap();
            let patterns: Vec<_> = (0..6u32)
                .map(|i| TriplePattern {
                    s: Slot::Var(0),
                    p: Slot::Const(TermId(10 + u64::from(i))),
                    o: if i == 3 {
                        Slot::Const(TermId(100 + seed % 7))
                    } else {
                        Slot::Var(i + 1)
                    },
                })
                .collect();
            let compiled = stats.for_planning(&patterns);
            for mask in 1usize..1 << patterns.len() {
                let subset: Vec<_> = patterns
                    .iter()
                    .enumerate()
                    .filter(|(i, _)| mask & (1 << i) != 0)
                    .map(|(_, p)| *p)
                    .collect();
                assert_eq!(
                    stats.estimate_bgp(&subset).to_bits(),
                    compiled.estimate_bgp(&subset).to_bits(),
                    "seed={seed} mask={mask}"
                );
            }
        }
    }
    fn set_of(stats: &Stats, predicates: &[u64]) -> u32 {
        let key: Vec<_> = predicates.iter().map(|&p| TermId(p)).collect();
        stats.cs_lookup[&key] as u32
    }
    #[test]
    fn characteristic_pairs_count_linked_triples_by_set() {
        let mut t: Vec<[TermId; 3]> = Vec::new();
        let mut add = |s: u64, p: u64, o: u64| t.push([TermId(s), TermId(p), TermId(o)]);
        // Products 1..=4 {10 type, 11 producer}; producers 101, 102 {12 country}; reviews 201..=206
        // {13 reviewFor, 14 reviewer}; reviewers 301, 302 {12 country, 15 name}.
        for i in 1..=4 { add(i, 10, 900); add(i, 11, 100 + 1 + i % 2); }
        for i in 101..=102 { add(i, 12, 950); }
        for i in 201..=206 { add(i, 13, 1 + i % 4); add(i, 14, 301 + i % 2); }
        for i in 301..=302 { add(i, 12, 951); add(i, 15, 990 + i); }
        t.sort();
        let st = Stats::from_spo(t).unwrap();
        let (product, producer, review, reviewer) =
            (set_of(&st, &[10, 11]), set_of(&st, &[12]), set_of(&st, &[13, 14]), set_of(&st, &[12, 15]));
        let pairs = |p: u64| st.char_pairs(TermId(p)).cloned();
        assert_eq!(pairs(11), Some(PredicatePairs { pairs: vec![(product, producer, 4)], other: 0 }));
        assert_eq!(pairs(13), Some(PredicatePairs { pairs: vec![(review, product, 6)], other: 0 }));
        assert_eq!(pairs(14), Some(PredicatePairs { pairs: vec![(review, reviewer, 6)], other: 0 }));
        // Objects that are never subjects (classes, countries, names) have no set: no pairs.
        for p in [10, 12, 15] { assert_eq!(pairs(p), None, "{p}") }
        // The pairs survive persistence.
        let back = Stats::decode(&st.encode(), st.triple_count).unwrap();
        assert_eq!(back.char_pairs, st.char_pairs);
    }
    #[test]
    fn characteristic_pairs_keep_the_top_k_and_bucket_the_rest() {
        let n = PAIRS_PER_PREDICATE as u64 + 6;
        let mut t: Vec<[TermId; 3]> = Vec::new();
        let mut next = 10_000;
        for i in 0..n {
            // Object 1000 + i has its own set {2000 + i}; i + 1 linking subjects (all of set {5}) point at it.
            t.push([TermId(1000 + i), TermId(2000 + i), TermId(1)]);
            for _ in 0..=i {
                t.push([TermId(next), TermId(5), TermId(1000 + i)]);
                next += 1;
            }
        }
        t.sort();
        let st = Stats::from_spo(t).unwrap();
        let pp = st.char_pairs(TermId(5)).unwrap();
        assert_eq!(pp.pairs.len(), PAIRS_PER_PREDICATE);
        // The six smallest pairs (1 + 2 + ... + 6 triples) are bucketed.
        assert_eq!(pp.other, 21);
        let linking = set_of(&st, &[5]);
        let mut kept: Vec<u64> = pp.pairs.iter().map(|&(cs, co, c)| {
            assert_eq!(cs, linking);
            let i = st.characteristic_sets[co as usize].predicates[0].0 - 2000;
            assert_eq!(c, i + 1);
            c
        }).collect();
        kept.sort();
        assert_eq!(kept, (7..=n).collect::<Vec<_>>());
        assert!(pp.pairs.windows(2).all(|w| (w[0].0, w[0].1) < (w[1].0, w[1].1)));
        assert_eq!(pp.pairs.iter().map(|x| x.2).sum::<u64>() + pp.other, n * (n + 1) / 2);
    }
    #[test]
    fn hll_is_bounded_and_reasonable_for_tagged_sequential_terms() {
        let mut d = Distinct::default();
        assert_eq!(d.count(), 0.0);
        for i in 0..10_000 {
            d.add(TermId((3u64 << 60) | i));
        }
        assert!((7_000.0..13_000.0).contains(&d.count()), "{}", d.count());
    }
    #[test]
    fn pair_builder_skips_literals_and_reused_scratch_matches_fresh_estimate() {
        let iri = |n: u64| TermId((id_tag::IRI << 60) | n);
        let bnode = |n: u64| TermId((id_tag::BLANK_NODE << 60) | n);
        let lit = |n: u64| TermId((id_tag::LITERAL << 60) | n);
        let inline = |n: u64| TermId((id_tag::INLINE << 60) | n);
        let tt = |n: u64| TermId((id_tag::TRIPLE_TERM << 60) | n);
        let (p_link, p_lit, p_inline, p_type) = (iri(100), iri(101), iri(102), iri(103));
        let mut triples = vec![
            [iri(1), p_link, bnode(2)],
            [iri(1), p_lit, lit(1)],
            [iri(1), p_inline, inline(1)],
            [bnode(2), p_link, tt(3)],
            [bnode(2), p_type, iri(900)],
            [tt(3), p_type, iri(901)],
        ];
        triples.sort();
        let st = Stats::from_spo(triples).unwrap();
        assert!(st.char_pairs(p_link).is_some());
        assert_eq!(st.char_pairs(p_lit), None);
        assert_eq!(st.char_pairs(p_inline), None);
        let patterns = [
            TriplePattern { s: Slot::Var(0), p: Slot::Const(p_link), o: Slot::Var(1) },
            TriplePattern { s: Slot::Var(1), p: Slot::Const(p_link), o: Slot::Var(2) },
            TriplePattern { s: Slot::Var(1), p: Slot::Const(p_type), o: Slot::Var(3) },
            TriplePattern { s: Slot::Var(2), p: Slot::Const(p_type), o: Slot::Var(4) },
        ];
        let mut scratch = BgpScratch::default();
        for mask in 1usize..(1 << patterns.len()) {
            let subset: Vec<_> = patterns
                .iter()
                .enumerate()
                .filter(|(i, _)| mask & (1 << i) != 0)
                .map(|(_, p)| *p)
                .collect();
            assert_eq!(
                st.estimate_bgp_with_scratch(&subset, &mut scratch).to_bits(),
                st.estimate_bgp(&subset).to_bits(),
                "mask={mask}"
            );
        }
    }
}

// ---------- persistence (task #34): the scan-derived core, without the lazily filled query caches ----------

/// Byte-format and statistics-semantics version. Bump when either the layout or the meaning of a field changes.
/// Version 2 is version 1's layout followed by the characteristic pairs:
/// `u64 n`, then per predicate (ascending) `u64 predicate, u64 other, u64 k`, then `k` times
/// `u64 subject set, u64 object set, u64 triples` (ascending by sets).
pub const STATS_FORMAT: &[u8; 8] = b"TLSTATS2";
/// The previous version, without characteristic pairs. It still decodes (with no pairs: the pre-pairs estimates).
pub const STATS_FORMAT_V1: &[u8; 8] = b"TLSTATS1";

/// Why a persisted statistics payload was rejected (the caller then rescans; never a query error).
#[derive(Debug, PartialEq, Eq)]
pub enum DecodeError { BadMagic, Truncated, Malformed(&'static str), TrailingBytes }

/// Upper bounds checked before allocating while decoding (a valid checksum does not make a payload safe).
const MAX_SETS: u64 = 1 << 32;
const MAX_PREDICATES: u64 = 1 << 32;

struct Writer(Vec<u8>);
impl Writer {
    fn u64(&mut self, v: u64) { self.0.extend_from_slice(&v.to_le_bytes()) }
    fn distinct(&mut self, d: &Distinct) { self.0.extend_from_slice(&d.registers) }
    fn property(&mut self, p: &Property) {
        self.u64(p.triples); self.u64(p.subjects); self.distinct(&p.objects);
        self.u64(p.frequencies.rounds); self.u64(p.frequencies.counts.len() as u64);
        for (id, c) in &p.frequencies.counts { self.u64(id.0); self.u64(*c) }
        for e in p.equality { self.u64(e) }
    }
    fn properties(&mut self, m: &BTreeMap<TermId, Property>) {
        self.u64(m.len() as u64);
        for (id, p) in m { self.u64(id.0); self.property(p) }
    }
    fn pairs(&mut self, m: &BTreeMap<TermId, PredicatePairs>) {
        self.u64(m.len() as u64);
        for (id, pp) in m {
            self.u64(id.0); self.u64(pp.other); self.u64(pp.pairs.len() as u64);
            for &(cs, co, n) in &pp.pairs { self.u64(u64::from(cs)); self.u64(u64::from(co)); self.u64(n) }
        }
    }
}

struct Reader<'a> { buf: &'a [u8], at: usize, max_entries: u64 }
impl Reader<'_> {
    fn bytes(&mut self, n: usize) -> Result<&[u8], DecodeError> {
        let end = self.at.checked_add(n).ok_or(DecodeError::Truncated)?;
        let s = self.buf.get(self.at..end).ok_or(DecodeError::Truncated)?;
        self.at = end;
        Ok(s)
    }
    fn u64(&mut self) -> Result<u64, DecodeError> { Ok(u64::from_le_bytes(self.bytes(8)?.try_into().unwrap())) }
    /// A length that must fit both `max` and the bytes left at `min_bytes` per element.
    fn len(&mut self, max: u64, min_bytes: usize) -> Result<usize, DecodeError> {
        let n = self.u64()?;
        let left = (self.buf.len() - self.at) as u64;
        if n > max || n > self.max_entries || n.saturating_mul(min_bytes as u64) > left { return Err(DecodeError::Malformed("length exceeds payload or base")) }
        Ok(n as usize)
    }
    fn distinct(&mut self) -> Result<Distinct, DecodeError> {
        let mut registers = [0u8; 128];
        registers.copy_from_slice(self.bytes(128)?);
        if registers.iter().any(|&r| r > 58) { return Err(DecodeError::Malformed("HLL register out of range")) }
        Ok(Distinct { registers })
    }
    fn property(&mut self) -> Result<Property, DecodeError> {
        let (triples, subjects, objects, rounds) = (self.u64()?, self.u64()?, self.distinct()?, self.u64()?);
        let n = self.len(HISTOGRAM_SIZE as u64, 16)?;
        let mut counts = BTreeMap::new();
        for _ in 0..n {
            let (id, c) = (TermId(self.u64()?), self.u64()?);
            if c == 0 || counts.insert(id, c).is_some() { return Err(DecodeError::Malformed("frequency entry")) }
        }
        let mut equality = [0u64; 8];
        for e in &mut equality { *e = self.u64()? }
        Ok(Property { triples, subjects, objects, frequencies: Frequencies { counts, rounds }, equality })
    }
    /// The pair section, checked against the already decoded sets and predicates.
    fn pairs(&mut self, sets: &[CharacteristicSet], predicates: &BTreeMap<TermId, Property>) -> Result<BTreeMap<TermId, PredicatePairs>, DecodeError> {
        let bad = |what| DecodeError::Malformed(what);
        let n = self.len(MAX_PREDICATES, 24)?;
        let mut m = BTreeMap::new();
        for _ in 0..n {
            let id = TermId(self.u64()?);
            let other = self.u64()?;
            let k = self.len(PAIRS_PER_PREDICATE as u64, 24)?;
            let prop = predicates.get(&id).ok_or(bad("pairs of an unknown predicate"))?;
            let mut pairs = Vec::with_capacity(k);
            let mut by_subject_set: BTreeMap<u32, u64> = BTreeMap::new();
            let mut total = other;
            for _ in 0..k {
                let (cs, co, c) = (self.u64()?, self.u64()?, self.u64()?);
                let (Ok(cs), Ok(co)) = (u32::try_from(cs), u32::try_from(co)) else { return Err(bad("pair set index")) };
                if cs as usize >= sets.len() || co as usize >= sets.len() || c == 0 { return Err(bad("pair entry")) }
                if pairs.last().is_some_and(|&(a, b, _)| (a, b) >= (cs, co)) { return Err(bad("pairs not sorted")) }
                let in_set = sets[cs as usize].properties.get(&id).ok_or(bad("pair subject set lacks the predicate"))?.triples;
                let s = by_subject_set.entry(cs).or_default();
                *s = s.checked_add(c).ok_or(bad("overflow"))?;
                if *s > in_set { return Err(bad("pairs exceed the set's triples")) }
                total = total.checked_add(c).ok_or(bad("overflow"))?;
                pairs.push((cs, co, c));
            }
            if total == 0 || total > prop.triples { return Err(bad("pair totals")) }
            if m.insert(id, PredicatePairs { pairs, other }).is_some() { return Err(bad("duplicate pair predicate")) }
        }
        Ok(m)
    }
    fn properties(&mut self) -> Result<BTreeMap<TermId, Property>, DecodeError> {
        let n = self.len(MAX_PREDICATES, 8 + 8 * 4 + 128 + 64)?;
        let mut m = BTreeMap::new();
        for _ in 0..n {
            let id = TermId(self.u64()?);
            let p = self.property()?;
            if m.insert(id, p).is_some() { return Err(DecodeError::Malformed("duplicate predicate")) }
        }
        Ok(m)
    }
}

impl Stats {
    /// The scan-derived core in a self-describing little-endian encoding (magic/version first). The query-time
    /// caches (exact counts, star estimates, planning domains) are not included; they refill on demand.
    pub fn encode(&self) -> Vec<u8> {
        let mut w = self.encode_core(STATS_FORMAT);
        w.pairs(&self.char_pairs);
        w.0
    }
    /// A version-1 payload (no pairs), as statistics files written before version 2 hold.
    #[cfg(test)]
    pub(crate) fn encode_v1(&self) -> Vec<u8> {
        self.encode_core(STATS_FORMAT_V1).0
    }
    fn encode_core(&self, magic: &[u8; 8]) -> Writer {
        let mut w = Writer(magic.to_vec());
        w.u64(self.triple_count); w.u64(self.subject_count); w.u64(self.duplicate_triples_ignored);
        w.distinct(&self.objects);
        for e in self.equality { w.u64(e) }
        w.properties(&self.predicates);
        w.u64(self.characteristic_sets.len() as u64);
        for cs in self.characteristic_sets.iter() {
            w.u64(cs.subjects);
            w.u64(cs.predicates.len() as u64);
            for p in &cs.predicates { w.u64(p.0) }
            w.properties(&cs.properties);
        }
        w
    }

    /// Inverse of `encode` for a base holding `base_triples` triples (from its own metadata, not the payload).
    /// Every length is bounded by that count before allocation, and the decoded summary must satisfy the scan's
    /// invariants (see `check_invariants`); malformed input is an error, never a panic. A version-1 payload decodes
    /// with no characteristic pairs.
    pub fn decode(buf: &[u8], base_triples: u64) -> Result<Self, DecodeError> {
        if buf.len() < 8 { return Err(DecodeError::BadMagic) }
        let with_pairs = if &buf[..8] == STATS_FORMAT { true } else if &buf[..8] == STATS_FORMAT_V1 { false } else { return Err(DecodeError::BadMagic) };
        let mut r = Reader { buf, at: 8, max_entries: base_triples };
        let (triple_count, subject_count, duplicate_triples_ignored) = (r.u64()?, r.u64()?, r.u64()?);
        let objects = r.distinct()?;
        let mut equality = [0u64; 8];
        for e in &mut equality { *e = r.u64()? }
        let predicates = r.properties()?;
        let n = r.len(MAX_SETS, 16)?;
        let mut sets = Vec::with_capacity(n);
        for _ in 0..n {
            let subjects = r.u64()?;
            let k = r.len(MAX_PREDICATES, 8)?;
            let mut preds = Vec::with_capacity(k);
            for _ in 0..k { preds.push(TermId(r.u64()?)) }
            if preds.windows(2).any(|w| w[0] >= w[1]) { return Err(DecodeError::Malformed("characteristic set not sorted")) }
            let properties = r.properties()?;
            sets.push(CharacteristicSet { predicates: preds, subjects, properties });
        }
        let char_pairs = if with_pairs { r.pairs(&sets, &predicates)? } else { BTreeMap::new() };
        if r.at != buf.len() { return Err(DecodeError::TrailingBytes) }
        let cs_lookup: FastHashMap<Vec<TermId>, usize> = sets.iter().enumerate().map(|(i, cs)| (cs.predicates.clone(), i)).collect();
        if cs_lookup.len() != sets.len() { return Err(DecodeError::Malformed("duplicate characteristic set")) }
        let st = Stats {
            triple_count, subject_count, duplicate_triples_ignored,
            characteristic_sets: Arc::new(sets), cs_lookup: Arc::new(cs_lookup), predicates: Arc::new(predicates),
            objects, equality, char_pairs: Arc::new(char_pairs), ..Default::default()
        };
        st.check_invariants(base_triples)?;
        Ok(st)
    }

    /// Relations every scan-built summary satisfies; a payload that violates one is rejected as malformed.
    fn check_invariants(&self, base_triples: u64) -> Result<(), DecodeError> {
        let bad = |what| Err(DecodeError::Malformed(what));
        // Misra-Gries bookkeeping: every add either raises one counter by 1 or (on overflow) lowers all
        // HISTOGRAM_SIZE counters by 1 and drops the value, so triples = sum(counts) + (HISTOGRAM_SIZE + 1) * rounds.
        let props_ok = |m: &BTreeMap<TermId, Property>| m.iter().all(|(id, p)| {
            id.0 != 0 && p.triples > 0 && p.subjects <= p.triples && p.equality.iter().try_fold(0u64, |a, &e| a.checked_add(e)) == Some(p.triples)
                && p.frequencies.counts.keys().all(|k| k.0 != 0)
                && p.frequencies.counts.values().try_fold(0u64, |a, &c| a.checked_add(c))
                    .and_then(|f| p.frequencies.rounds.checked_mul(HISTOGRAM_SIZE as u64 + 1).and_then(|r| f.checked_add(r))) == Some(p.triples)
        });
        if self.triple_count != base_triples { return bad("triple count differs from the base") }
        if self.subject_count > self.triple_count || self.duplicate_triples_ignored != 0 { return bad("subject or duplicate count") }
        if self.equality.iter().try_fold(0u64, |a, &e| a.checked_add(e)) != Some(self.triple_count) { return bad("equality buckets") }
        if !props_ok(&self.predicates) { return bad("predicate summary") }
        if self.predicates.values().try_fold(0u64, |a, p| a.checked_add(p.triples)) != Some(self.triple_count) { return bad("predicate totals") }
        if self.characteristic_sets.iter().try_fold(0u64, |a, cs| a.checked_add(cs.subjects)) != Some(self.subject_count) { return bad("characteristic-set subjects") }
        // Per predicate: its triples split exactly across the characteristic sets containing it, and its subjects
        // are exactly those sets' subjects. Each set's property map has exactly the set's predicates.
        let mut triples_by_p: BTreeMap<TermId, u64> = BTreeMap::new();
        let mut subjects_by_p: BTreeMap<TermId, u64> = BTreeMap::new();
        for cs in self.characteristic_sets.iter() {
            if cs.subjects == 0 || cs.predicates.is_empty() || cs.predicates.iter().any(|p| !self.predicates.contains_key(p)) { return bad("characteristic set") }
            if !props_ok(&cs.properties) || !cs.properties.keys().eq(cs.predicates.iter()) { return bad("characteristic-set properties") }
            for (p, prop) in &cs.properties {
                if prop.triples < cs.subjects || prop.subjects != 0 { return bad("characteristic-set property counts") }
                let t = triples_by_p.entry(*p).or_default();
                *t = t.checked_add(prop.triples).ok_or(DecodeError::Malformed("overflow"))?;
                let n = subjects_by_p.entry(*p).or_default();
                *n = n.checked_add(cs.subjects).ok_or(DecodeError::Malformed("overflow"))?;
            }
        }
        for (p, prop) in self.predicates.iter() {
            if triples_by_p.get(p) != Some(&prop.triples) || subjects_by_p.get(p) != Some(&prop.subjects) { return bad("characteristic sets disagree with predicate summary") }
        }
        // Finite, positive estimates follow from the above; check the derived NDVs explicitly anyway.
        if !self.objects.count().is_finite() || self.predicates.values().any(|p| !p.ndv_objects().is_finite()) { return bad("non-finite estimate") }
        Ok(())
    }
}

#[cfg(test)]
#[path = "stats_tests.rs"]
mod persist_tests;
