//! The storage interface the query side is written against (snapshots and the term dictionary).
use crate::model::{Perm, TermId, TripleBatch};
use triplelight_rdf::{NamedNodeRef, Term, TermRef};

use crate::column::{FunctionalColumn, PredicateColumn};

pub type StorageError = std::io::Error;

pub trait Dictionary {
    /// Return the existing ID, or None if absent; storage failures are errors.
    fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError>;
    fn resolve(&self, id: TermId) -> Result<Term, StorageError>;
    /// Borrow a term only for the duration of the callback, allowing cached disk blocks.
    fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError>;
    /// Callbacks carry input positions and may be delivered in any order. On error,
    /// callers must discard partial output already produced by the callback.
    fn with_terms(
        &self,
        ids: &[TermId],
        f: &mut dyn FnMut(usize, TermRef<'_>),
    ) -> Result<(), StorageError> {
        for (position, &id) in ids.iter().enumerate() {
            self.with_term(id, &mut |term| f(position, term))?;
        }
        Ok(())
    }
    /// True only if the IDs tagged `id_tag::IRI` increase in byte order of
    /// the N-Triples spelling `<iri>`. This differs from SPARQL order at
    /// prefix boundaries. Delta and computed IDs carry other tags.
    fn iri_ids_in_text_order(&self) -> bool { false }
    /// For stores whose stored literal IDs (tag `id_tag::LITERAL`) ascend with the literals' N-Triples text
    /// (`Term::to_string()`, the unified disk dictionary): the smallest stored literal ID whose text is `>= text`, or
    /// `> text` when `strict`. When no stored literal qualifies it is `TermId((id_tag::LITERAL + 1) << 60)`, one past
    /// every literal ID. `Ok(None)` means the store makes no such ordering promise (the default), and callers must
    /// not derive ID ranges from term text. IDs of other tags (overlay deltas, inline terms) are never covered.
    fn literal_text_bound(&self, _text: &str, _strict: bool) -> Result<Option<TermId>, StorageError> { Ok(None) }
    /// The IDs of the subject, predicate and object of triple term `id` (RDF 1.2), or `None` if `id` is not a triple
    /// term. Every part of a stored triple term is a stored term. The default resolves the term and looks up its
    /// parts; stores with a parts table answer from it.
    #[cfg(feature = "rdf-12")]
    fn triple_term_parts(&self, id: TermId) -> Result<Option<[TermId; 3]>, StorageError> {
        let Term::Triple(t) = self.resolve(id)? else { return Ok(None) };
        let t = *t;
        let part = |term: Term| {
            self.lookup(&term)?.ok_or_else(|| StorageError::new(std::io::ErrorKind::InvalidData, "triple-term part missing from the dictionary"))
        };
        Ok(Some([part(t.subject.into())?, part(t.predicate.into())?, part(t.object)?]))
    }
}

/// `Snapshot::first_keys` by one full scan of `perm`: for views that override it only in some states.
pub fn first_keys_by_scan(snap: &(impl Snapshot + ?Sized), perm: Perm) -> Result<Vec<TermId>, StorageError> {
    let (mut keys, mut sorted) = (Vec::<TermId>::new(), true);
    for batch in snap.scan(perm, &[]) {
        for &k in &batch?.cols[0] {
            match keys.last() {
                Some(&last) if last == k => {}
                last => { sorted &= last.is_none_or(|&l| l < k); keys.push(k) }
            }
        }
    }
    // A scan is sorted by contract; a view that breaks it still gets the documented answer.
    if !sorted { keys.sort_unstable(); keys.dedup() }
    Ok(keys)
}

/// `Snapshot::scan_from` by a full prefix scan that skips the rows below `from`.
pub fn scan_from_by_scan<'a>(snap: &'a (impl Snapshot + ?Sized), perm: Perm, prefix: &[TermId], from: TermId) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
    let k = prefix.len();
    if k >= 3 { return snap.scan(perm, prefix) }
    Box::new(snap.scan(perm, prefix).filter_map(move |b| match b {
        Err(e) => Some(Err(e)),
        Ok(b) => {
            let start = b.cols[k].partition_point(|&v| v < from);
            if start == b.len() { return None }
            let mut out = TripleBatch::default();
            for (dst, src) in out.cols.iter_mut().zip(&b.cols) { dst.extend_from_slice(&src[start..]) }
            Some(Ok(out))
        }
    }))
}

/// Which blocks a probe may read directly from column-packed data.
/// Neither policy may change the order or the values it returns.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum FrameAccess {
    /// Permit mixed postings within a single-predicate frame.
    Predicate,
    /// Only cross an observed fence within the current posting.
    Continuation,
}

/// Physical work on a single retained compressed frame. Reads include
/// attempted loads that fell back to the ordinary checked decoder.
#[derive(Clone, Copy, Default)]
pub struct FrameWork {
    pub reads: u64,
    pub seeks: u64,
    pub advances: u64,
    pub members: u64,
}

/// Repeated `count` and `seek` probes on one order (`Snapshot::probe`). Every answer equals what `Snapshot::count` /
/// `Snapshot::seek` would return for the same arguments, whatever their order; a backend may remember where the
/// previous probe landed and search forward from there, so a caller whose probe keys ascend (a star join walking
/// sorted candidates) pays about a merge step per probe instead of a full index search.
pub trait Probe {
    fn frame_work(&self) -> FrameWork { FrameWork::default() }
    /// The immediate strict successor of an exact row in a checked frame.
    /// Return None if the frame cannot prove the answer. Some(None)
    /// certifies the end of the prefix. This operation must never read
    /// another block, and may be called after an unrelated probe.
    fn next_in_frame(&mut self, _prefix: &[TermId; 2], _last: TermId) -> Option<Option<TermId>> {
        None
    }
    /// Exact single-key membership when a resident frame proves either
    /// outcome, otherwise None. Never advances the cursor or issues I/O.
    fn in_frame(&self, _prefix: &[TermId; 2], _key: TermId) -> Option<bool> {
        None
    }
    /// Visit all last-column IDs for a two-key prefix, in ascending order.
    /// On error discard any output already delivered to the callback.
    fn visit(&mut self, prefix: &[TermId; 2], emit: &mut dyn FnMut(TermId)) -> Result<(), StorageError> {
        visit_by_seek(self, prefix, emit)
    }
    /// Replace `out` with the sorted final IDs when the prefix fits.
    /// Returns false with an empty buffer on overflow. On I/O error the
    /// caller must discard any partial output. Disks can fuse the size
    /// check with a single walk instead of locating the prefix twice.
    fn collect_tail(&mut self, prefix: &[TermId; 2], limit: usize, out: &mut Vec<TermId>) -> Result<bool, StorageError> {
        out.clear();
        let rows = self.count(prefix)?;
        if rows > limit as u64 { return Ok(false) }
        if rows != 0 {
            out.reserve(rows as usize);
            self.visit(prefix, &mut |id| out.push(id))?;
        }
        Ok(true)
    }
    /// Optional fused intersection of a prefix's tail with a strictly ascending
    /// candidate set. Emit each match in order. Return false without emitting
    /// when unsupported. Discard any partial output on error.
    fn intersect_tail(&mut self, _prefix: &[TermId; 2], _keys: &[TermId], _emit: &mut dyn FnMut(TermId)) -> Result<bool, StorageError> {
        Ok(false)
    }
    fn count(&mut self, prefix: &[TermId]) -> Result<u64, StorageError>;
    fn seek(&mut self, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError>;
}

fn visit_by_seek(probe: &mut (impl Probe + ?Sized), prefix: &[TermId; 2], emit: &mut dyn FnMut(TermId)) -> Result<(), StorageError> {
    let mut target = TermId(0);
    while let Some(id) = probe.seek(prefix, target)? {
        emit(id);
        let Some(next) = id.0.checked_add(1) else { break };
        target = TermId(next);
    }
    Ok(())
}

/// `Snapshot::probe` by the snapshot's own stateless `count` and `seek`.
struct Stateless<'a, S: ?Sized>(&'a S, Perm);
impl<S: Snapshot + ?Sized> Probe for Stateless<'_, S> {
    fn visit(&mut self, prefix: &[TermId; 2], emit: &mut dyn FnMut(TermId)) -> Result<(), StorageError> {
        if let Some(tail) = self.0.matching_tail(self.1, prefix) {
            for pair in tail { emit(pair[1]); }
        } else if let Some(rows) = self.0.matching_rows(self.1, prefix) {
            for row in rows { emit(row[2]); }
        } else {
            return visit_by_seek(self, prefix, emit);
        }
        Ok(())
    }
    fn count(&mut self, prefix: &[TermId]) -> Result<u64, StorageError> { self.0.count(self.1, prefix) }
    fn seek(&mut self, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> { self.0.seek(self.1, prefix, target) }
}

/// Admit one inline adapter for a view that cannot forward a probe to its base.
/// It uses the view's own count and seek and owns no child cursor.
pub fn try_stateless_probe<'a, S: Snapshot + ?Sized>(
    snap: &'a S, perm: Perm, reserve: &mut dyn FnMut(usize) -> bool,
) -> Option<Box<dyn Probe + 'a>> {
    if !reserve(size_of::<Stateless<'_, S>>()) { return None }
    Some(Box::new(Stateless(snap, perm)))
}

/// A reusable opener for one sorted SPO shard of a snapshot's statistics scan.
/// Returning a factory rather than an iterator lets statistics run two passes over the same
/// subject-aligned shard boundaries and spawn each shard on its own thread.
pub type StatsShard<'a> = Box<
    dyn Fn() -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a>
        + Send
        + Sync
        + 'a,
>;

/// Physical encoding family of a retained order. An adaptive order can mix
/// frame codecs. A reader must still check each frame's actual capabilities.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Encoding {
    Raw,
    Legacy,
    Packed,
    Adaptive,
}

/// Directory information for costing access to a sorted prefix. The block
/// interval includes uncertain boundary blocks. It describes cold logical
/// access, independent of cache residency, with no payload reads. It is
/// never an answer to a count, existence or membership test.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct PrefixProfile {
    encoding: Encoding,
    bounds: (u64, u64),
    blocks: u64,
    decoded_rows: u64,
    local_bytes: u64,
    references: u64,
    shared: bool,
    sampled: bool,
}

impl PrefixProfile {
    /// `bounds` encloses the number of matching rows. `decoded_rows` includes
    /// every row in the candidate blocks. `sampled` only affects the local
    /// byte and reference estimates. A projected block contributes its local
    /// descriptor here, with donor reads accounted for separately.
    pub fn new(
        encoding: Encoding, bounds: (u64, u64), blocks: u64, decoded_rows: u64,
        local_bytes: u64, references: u64, shared: bool, sampled: bool,
    ) -> Self {
        Self { encoding, bounds, blocks, decoded_rows, local_bytes, references, shared, sampled }
    }
    pub fn encoding(self) -> Encoding { self.encoding }
    pub fn row_bounds(self) -> (u64, u64) { self.bounds }
    pub fn blocks(self) -> u64 { self.blocks }
    pub fn decoded_rows(self) -> u64 { self.decoded_rows }
    pub fn local_bytes(self) -> u64 { self.local_bytes }
    pub fn references(self) -> u64 { self.references }
    /// Whether the physical order contains any references, including ones
    /// outside this prefix. A zero sampled reference count cannot rule them out.
    pub fn shared(self) -> bool { self.shared }
    pub fn sampled(self) -> bool { self.sampled }
}

/// A PSO scan that may omit blocks with no requested subject. Counts are
/// logical blocks in the candidate span, independent of cache residency.
/// `fence_hits` counts blocks whose last (predicate, subject) is requested.
pub struct SubjectScan<'a> {
    pub considered: u64,
    pub selected: u64,
    pub fence_hits: u64,
    pub batches: Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a>,
}

/// Counters for one successful physical PSO page, before projection.
#[doc(hidden)]
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct WeightedPage {
    pub rows: usize,
    pub skipped: usize,
    /// Outer positions inspected, including replay of the first output.
    pub outer: u64,
    /// Anchor dictionary entries inspected across alignment passes.
    pub groups: u64,
    /// Logical inverse slots used to address the page, excluding replay.
    pub slots: u64,
    /// Rounds of inverse-window selection.
    pub windows: u64,
    /// Bytes admitted by the caller for private search state.
    pub scratch: usize,
    /// A denied optional request commits the search to a direct walk.
    pub scratch_denied: bool,
    /// Nonempty positive posting cursors admitted for sparse continuation.
    pub frontier_labels: usize,
    /// PSO occurrences replayed by the frontier, before expansion.
    pub frontier_rows: u64,
    /// Logical inverse probes for continuation only.
    pub frontier_slots: u64,
}

/// A consistent read view (snapshot) of the store.
pub trait Snapshot: Dictionary + Send + Sync {
    /// With integer_pos, promise that an ordinary fixed-predicate scan of
    /// two free variables produces ascending (subject,object) IDs, with
    /// no alternative range or column order. Needed only for lexical ties.
    fn numeric_pso_order(&self) -> bool { false }

    /// Complete, sorted (object, subject) rows for one predicate, including
    /// lexical exceptions. Every INLINE_INT ID must denote exactly the
    /// canonical xsd:integer given by value_id::decode_inline. SIGNED_DECIMAL
    /// must follow value_id::signed, including its lexical scale. Other IDs
    /// confer no value-order guarantee. Decline for incomplete views.
    fn integer_pos(&self, _predicate: TermId) -> Option<&[[TermId; 2]]> { None }

    /// Count matches of the integer cuts over ALL residual rows of
    /// integer_pos (outside INLINE_INT and SIGNED_DECIMAL). A cut (x, false)
    /// is before x and (x, true) is after x. (i64::MIN, false) and
    /// (i64::MAX, true) stand for unbounded ends. Include multiplicities,
    /// exclude comparison errors, and decline unless exact for every row.
    fn integer_residual_count(&self, _predicate: TermId, _cuts: std::ops::Range<(i64, bool)>) -> Option<usize> { None }

    /// Filtered decimal SUM/AVG only, with the cuts of integer_residual_count.
    /// On success each matching decimal occurs once across the emitted
    /// (signed coefficient sum, scale, multiplicity) batches. A batch must
    /// have one sign and one exact scale so absolute mass is recoverable.
    /// No other row may pass the filter. Ignore all batches on refusal.
    fn decimal_subtotals(
        &self, _predicate: TermId, _cuts: std::ops::Range<(i64, bool)>,
        _emit: &mut dyn FnMut(i128, u32, usize),
    ) -> bool { false }

    /// Sorted scan of `perm` where the first `prefix.len()` key components (0..=3) equal `prefix`.
    /// Yields batches of at most ~4096 rows, sorted by the full key.
    fn scan<'a>(
        &'a self,
        perm: Perm,
        prefix: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a>;
    /// Full ordered scan intended for one-pass statistics; backends may bypass their query cache.
    fn scan_for_stats(&self) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + '_> {
        self.scan(Perm::Spo, &[])
    }
    /// Disjoint, sorted, subject-aligned SPO shards whose concatenation equals `scan_for_stats()`.
    /// Shard boundaries must not split a subject across shards, and the shard count/boundaries should be
    /// derived from the data (not CPU core count) so parallel statistics builds stay deterministic.
    fn scan_for_stats_shards(&self) -> Vec<StatsShard<'_>> {
        vec![Box::new(move || self.scan_for_stats())]
    }
    /// The distinct values of `perm`'s first key column, ascending (every subject for `Spo`, every object for `Osp`).
    /// The default is one full scan; backends may answer it from their block layout instead.
    fn first_keys(&self, perm: Perm) -> Result<Vec<TermId>, StorageError> { first_keys_by_scan(self, perm) }
    /// The rows of `scan(perm, prefix)` from the first whose key column `prefix.len()` is `>= from`, in key order; the
    /// consumer may stop early. The default scans and skips; backends that can position a scan should.
    fn scan_from<'a>(
        &'a self,
        perm: Perm,
        prefix: &[TermId],
        from: TermId,
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        scan_from_by_scan(self, perm, prefix, from)
    }
    /// Candidate stream for a PSO merge with nondecreasing, bound subject IDs.
    /// Return only this predicate in the closed subject span, in PSO order,
    /// including every matching triple exactly once. Other subjects in the
    /// span may occur, so the caller must still perform the exact merge.
    /// A refusal may consume keys but precedes output. Never retry an error.
    fn scan_subject_candidates(
        &self, _predicate: TermId, _subjects: &mut dyn Iterator<Item = TermId>,
    ) -> Option<SubjectScan<'_>> { None }
    /// Optional, bounded-cost planning metadata for this exact view. Return
    /// `None` for an unknown layout or when answering would require reading
    /// data blocks. Metadata must never substitute for checked execution.
    fn prefix_profile(&self, _perm: Perm, _prefix: &[TermId]) -> Option<PrefixProfile> { None }
    /// Exact number of triples matching the prefix (from block index / aggregated counts, no full scan).
    fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError>;
    /// Seek support for leapfrog joins: smallest value >= `target` in key position `prefix.len()` under `prefix`.
    fn seek(
        &self,
        perm: Perm,
        prefix: &[TermId],
        target: TermId,
    ) -> Result<Option<TermId>, StorageError>;
    /// Probes on `perm` for a caller that issues many of them, mostly in ascending key order (see `Probe`). The
    /// default answers each by `count` / `seek`; a backend whose search can resume from the previous position should
    /// override it, and a wrapper that forwards `count` and `seek` unchanged to an inner view should forward this too.
    fn probe(&self, perm: Perm) -> Box<dyn Probe + '_> { Box::new(Stateless(self, perm)) }
    /// Open a probe only after admitting the entire private cursor allocation.
    /// Call `reserve` exactly once, before allocating, with the boxed body size
    /// including padding and all privately owned child buffers. A refusal returns
    /// `None` without retrying. On approval return the probe without further
    /// admission. The caller holds the charge until the probe drops and accounts
    /// for the box handle separately. Shared backend pages, cache entries,
    /// per-operation scratch and allocator overhead are outside this charge.
    /// The default uses stateless probes even if `probe` has been overridden.
    fn try_probe(&self, perm: Perm, reserve: &mut dyn FnMut(usize) -> bool) -> Option<Box<dyn Probe + '_>> {
        try_stateless_probe(self, perm, reserve)
    }

    /// About to read the rows of this predicate. Backends that must
    /// initialize an entire relation before serving any row can do so
    /// here, polling check while they load or wait. No scan, reservation
    /// or validation of unrelated predicates is implied. Errors are final.
    #[doc(hidden)]
    fn prepare_predicate(&self, _predicate: TermId, _check: &dyn Fn()) -> Result<(), StorageError> { Ok(()) }

    /// Optional exact two-key adjacency access by zero-based rank, in
    /// scan order. Validate the prefix degree and all sorted, disjoint,
    /// half-open intervals before emitting anything. Empty intervals are
    /// valid. Emit every requested (rank, third ID) exactly once, in order.
    /// An unsupported view returns Ok(false) before output. A read error
    /// is final and discards partial output. Poll check between blocks.
    /// Use shared pages or operation scratch only, no retained workspace.
    #[doc(hidden)]
    fn visit_tail_ranks(
        &self, _perm: Perm, _prefix: &[TermId; 2], _degree: u64, _ranges: &[std::ops::Range<u64>],
        _check: &dyn Fn(), _emit: &mut dyn FnMut(u64, TermId),
    ) -> Result<bool, StorageError> { Ok(false) }

    /// Slice the bag (s,p,o) join (t,q,o) for predicates [p,q]. Follow
    /// PSO on p and, within each occurrence, POS on [q,o]. Emit the
    /// zero-based page index and [s,o,t] once per row, even for s=t.
    /// Report skipped=min(offset,total) and rows=min(limit,total-skipped).
    /// Poll check during long scans. Call reserve at most once, before
    /// allocating any private search buffer. The caller holds an accepted
    /// charge through return. On denial use constant private space.
    /// Unsupported views return None before reservation or output.
    /// Errors are terminal and the caller must discard any partial rows.
    #[doc(hidden)]
    fn visit_weighted_pso(
        &self, _predicates: [TermId; 2], _offset: usize, _limit: usize,
        _reserve: &mut dyn FnMut(usize) -> bool, _check: &dyn Fn(),
        _emit: &mut dyn FnMut(usize, [TermId; 3]),
    ) -> Result<Option<WeightedPage>, StorageError> { Ok(None) }

    /// Same ordered bag and refusal contract as visit_weighted_pso. This
    /// variant may request its single reservation after some successful
    /// callbacks, before creating its first search buffer. Request a
    /// nonzero size and report any refusal in scratch_denied. If denied,
    /// continue without a buffer. None still requires zero calls
    /// to reserve and emit. Never retry or expose partial output on error.
    #[doc(hidden)]
    fn visit_sparse_pso(
        &self, _predicates: [TermId; 2], _offset: usize, _limit: usize,
        _reserve: &mut dyn FnMut(usize) -> bool, _check: &dyn Fn(),
        _emit: &mut dyn FnMut(usize, [TermId; 3]),
    ) -> Result<Option<WeightedPage>, StorageError> { Ok(None) }

    /// Optional intersection of sorted two-key tails. Return their common
    /// cardinality and, when requested, visit the common IDs in ascending
    /// order. A backend declining returns `None` before emitting. The caller
    /// discards partial output on error. Poll `check` during long scans.
    fn intersect_tails(
        &self, _lists: &[(Perm, [TermId; 2])], _check: &dyn Fn(),
        _emit: Option<&mut dyn FnMut(TermId)>,
    ) -> Result<Option<u64>, StorageError> { Ok(None) }

    /// A probe specialized for ascending adjacency visits. Ask the caller
    /// to reserve additional retained bytes before creating a larger cursor.
    /// A refusal leaves ordinary snapshot semantics available.
    fn frame_probe(&self, perm: Perm, _access: FrameAccess, _reserve: &mut dyn FnMut(usize) -> bool) -> Box<dyn Probe + '_> {
        self.probe(perm)
    }

    /// Zero-copy view of the rows `scan` would yield (key order of `perm`), for stores that keep the permutation as one
    /// in-memory sorted array. Lets an index nested-loop join probe without allocating a batch per input row.
    fn matching_rows(&self, _perm: Perm, _prefix: &[TermId]) -> Option<&[[TermId; 3]]> { None }
    /// Zero-copy view of the rows matching a non-empty `prefix` without their first key column (which equals
    /// `prefix[0]`): element `t[k - 1]` is key position `k` of `perm`. For stores that keep each permutation's leading
    /// column only once per distinct value. `None` for an empty prefix or when the store has no such layout.
    fn matching_tail(&self, _perm: Perm, _prefix: &[TermId]) -> Option<&[[TermId; 2]]> { None }
    /// Whether this view may hold an RDF 1.2 term (a triple term or a directional literal). A store-level flag, not a
    /// scan: `false` guarantees there is none, so outputs can stay exactly RDF 1.1. Stores without 1.2 support
    /// return `false`.
    fn has_rdf12_terms(&self) -> bool { false }
    /// Matches and unchecked literal IDs for every token. An unusable index returns `None`.
    /// The caller limits candidates to bound working memory; the default uses scalar filtering.
    fn text_candidates(&self, _tokens: &[&str], _limit: usize) -> Option<TextCandidates> { None }
    /// A memo the executor may fill with facts that depend only on this view's contents (range pushdown's
    /// per-predicate check), shared by every query on it. Only an immutable view may return one; `None` (the default)
    /// makes the executor recompute per query.
    fn object_memo(&self) -> Option<&ObjectMemo> { None }
    /// Optional, complete subject-to-object projection of a predicate in this exact view.
    /// A backend may decline at any time. Build only for predicates with at
    /// most `max_build_rows` edges, polling `check`. Cached reads have no such limit.
    fn functional_column(&self, _predicate: TermId, _max_build_rows: u64, _check: &dyn Fn())
        -> Result<Option<std::sync::Arc<FunctionalColumn>>, StorageError> { Ok(None) }
    /// A complete predicate in this view, allowing gaps and many objects per
    /// subject. Existing functional backends can use the same payload.
    fn predicate_column(&self, predicate: TermId, max_build_rows: u64, check: &dyn Fn())
        -> Result<Option<std::sync::Arc<PredicateColumn>>, StorageError> {
        Ok(self.functional_column(predicate, max_build_rows, check)?
            .map(|c| std::sync::Arc::new(PredicateColumn::from_functional(c))))
    }
    /// The wide tables of this view (#140), an extra access path for subject stars; see `crate::wide`. Only a view
    /// whose contents equal the tables' (an immutable base, or an overlay with an empty delta over it) may return
    /// them. Inferred-triple views (RDFS) and named-graph views without tables return `None` (the default).
    fn wide_tables(&self) -> Option<&dyn crate::wide::TableCatalog> { None }
}

/// A text index's confirmed matches and literals that still require scalar matching.
#[derive(Debug)]
pub struct TextCandidates {
    matched: Vec<TermId>,
    unchecked: Vec<TermId>,
}

impl TextCandidates {
    /// Both input lists must be sorted by term ID.
    pub fn new(matched: Vec<TermId>, unchecked: Vec<TermId>) -> Self {
        Self { matched, unchecked }
    }

    /// `None` means the literal must be evaluated by the scalar matcher.
    pub fn matches(&self, id: TermId) -> Option<bool> {
        if self.unchecked.binary_search(&id).is_ok() {
            None
        } else {
            Some(self.matched.binary_search(&id).is_ok())
        }
    }

    /// Bytes retained by both ID lists.
    pub fn heap_bytes(&self) -> u64 {
        ((self.matched.capacity() + self.unchecked.capacity()) * std::mem::size_of::<TermId>()) as u64
    }
}

/// A query-time entailment provider over a read-only RDF graph.
pub trait EntailmentProvider: Send + Sync {
    /// Predicates the provider can infer even when their IRIs are absent from the store dictionary.
    fn virtual_predicates(&self) -> &'static [NamedNodeRef<'static>];

    /// Wraps one graph. Each missing predicate has a stable ID assigned by the executor for this query.
    fn graph<'a>(
        &self,
        source: &'a dyn Snapshot,
        virtual_ids: &[(NamedNodeRef<'static>, TermId)],
    ) -> Result<Box<dyn Snapshot + 'a>, StorageError>;
}

/// See `Snapshot::object_memo`: for a (predicate, datatype IRI), the predicate's stored-literal objects ascending if
/// every one of that datatype is in canonical form, else `None`; for (predicate, "iri-only objects"), `Some` (empty)
/// if every object of the predicate is an IRI.
#[derive(Default)]
pub struct ObjectMemo(pub std::sync::Mutex<std::collections::HashMap<(TermId, &'static str), Option<std::sync::Arc<[TermId]>>>>);


/// An RDF dataset read view: the default graph plus a catalog of named graphs, all sharing one dictionary and one
/// consistent snapshot (provisional query-side contract for named graphs, task #36).
///
/// An absent graph (`graph` returns `Ok(None)`) differs from an empty one (`Ok(Some(view))` with no triples); the
/// catalog lists every named graph, empty ones included. Graph names are dictionary IDs of IRIs.
pub trait DatasetView: Send + Sync {
    /// The stored default graph (distinct from every named graph).
    fn default_graph(&self) -> &dyn Snapshot;
    /// The named graph `name`, or `None` if the catalog does not contain it.
    fn graph(&self, name: TermId) -> Result<Option<&dyn Snapshot>, StorageError>;
    /// Every named graph in the catalog, in ascending ID order, empty graphs included.
    fn graph_names(&self) -> Result<Vec<TermId>, StorageError>;
    /// Whether some blank node occurs in more than one of `graphs`. A FROM default graph is the RDF merge of its
    /// sources, which standardizes blank nodes apart; a plain union over shared IDs is only that merge when no blank
    /// node is shared. `None` means the store cannot tell cheaply, and the evaluator then refuses such a FROM.
    fn shares_blank_nodes(&self, _graphs: &[TermId]) -> Result<Option<bool>, StorageError> { Ok(None) }
}
