//! Aggregate diagnostics never contain graph IDs. The separate, bounded
//! replay stream is private, untimed and off by default.
use super::index::Space;
use super::protocol::{Config, Counts, FRINGE_K, Mode, Opening, Pair, Proof};
use crate::{model::TermId, path::{Walk, physical::diagnostics}};
use std::{borrow::Cow, fs::File, path::{Path, PathBuf}, io::{self, Write}, time::Instant};

#[cfg(feature = "crj-expanded-trace")]
mod expanded;
#[cfg(test)]
mod sink_tests;
#[cfg(test)]
mod tape_tests;

enum Channel {
    Decisions,
    Factors,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Publication {
    Complete,
    Omitted,
    Failed,
}

impl Channel {
    /// Write only complete aggregate lines. Formatting happens before
    /// opening the destination so that it is one append in the common case.
    fn report(self, cfg: &Config, line: &str) {
        let Some(log) = cfg.log.as_deref() else {
            return;
        };
        let (label, path): (_, Cow<'_, Path>) = match self {
            Self::Decisions => ("TL_CRJ_LOG", Cow::Borrowed(log)),
            Self::Factors => {
                let Some(file) = std::env::var_os("TL_CRJ_FACTOR_LOG") else {
                    return;
                };
                ("TL_CRJ_FACTOR_LOG", Cow::Owned(PathBuf::from(file)))
            }
        };
        diagnostics::aggregate(label, &path, line);
    }

    fn private(
        self,
        cfg: &Config,
        space: &mut Space<'_>,
        encode: impl FnOnce(&mut io::BufWriter<&File>, &Space<'_>) -> io::Result<()>,
    ) -> Publication {
        let Some(trace) = cfg.trace.as_deref() else {
            return Publication::Omitted;
        };
        let factors = std::env::var_os("TL_CRJ_TRACE_FACTORS");
        let factors = factors.as_deref().map(Path::new);
        let (label, path, peer) = match self {
            Self::Decisions => ("TL_CRJ_TRACE", trace, factors),
            Self::Factors => {
                let Some(file) = factors else { return Publication::Omitted };
                ("TL_CRJ_TRACE_FACTORS", file, Some(trace))
            }
        };
        match record(path, [cfg.log.as_deref(), peer], space, encode) {
            Some(Ok(())) => Publication::Complete,
            Some(Err(e)) => {
                let _ = writeln!(io::stderr().lock(), "{label} write failed: {e}");
                Publication::Failed
            }
            None => Publication::Omitted,
        }
    }
}

/// Both collectors reserve their buffer while all input vectors are
/// still live. A refusal only omits this optional record.
fn record(
    path: &Path,
    reserved: [Option<&Path>; 2],
    space: &mut Space<'_>,
    encode: impl FnOnce(&mut io::BufWriter<&File>, &Space<'_>) -> io::Result<()>,
) -> Option<io::Result<()>> {
    let mut result = None;
    space.scratch(|s| {
        s.check();
        s.input(diagnostics::BUFFER as u64)?;
        result = Some(diagnostics::publish(path, reserved, |w| {
            encode(w, s)?;
            s.check();
            Ok(())
        }));
        Some(())
    })?;
    result
}

struct Event {
    round: u64,
    pair: Pair,
    reverse: bool,
    k: u64,
    neighbor: Option<TermId>,
    exhausted: bool,
}

#[derive(Default)]
enum Ownership {
    #[default]
    First,
    Union,
    Rolling,
    Watermark,
    Balance { demands: u64, stride: u64 },
    Ceiling { demands: u64 },
    Online { paid: u64 },
    Posting { paid: u64 },
    Composite { paid: u64 },
    Rebate { paid: u64, omitted: u64 },
    OppositeTie { paid: u64, omitted: u64, issued: u64, pending: u64 },
    Harmonic,
    Fringe,
}

#[derive(Default)]
struct Tiny {
    #[cfg(feature = "crj-expanded-trace")]
    expanded: bool,
    events: Vec<Event>,
    decisions: Vec<(Pair, u64, Proof)>,
    // Free advances are not deliveries. Record them separately, after
    // the indicated paid round and in their precise queue order.
    skips: Option<Vec<[u64; 6]>>,
    // A skip must cite the first owner under this particular retention rule.
    ownership: Ownership,
    // One entry for each finished strip. The positions are global
    // exclusive ends in the round and pivot streams, respectively.
    strips: Vec<[u64; 3]>,
}

impl Tiny {
    fn requested(cfg: &Config) -> Option<Self> {
        cfg.trace.as_ref().map(|_| Tiny {
            #[cfg(feature = "crj-expanded-trace")]
            expanded: expanded::enabled(cfg),
            skips: cfg.mode.certificate_direction().map(|_| Vec::new()),
            ownership: match cfg.mode {
                Mode::Union { .. } => Ownership::Union,
                mode if mode.balanced() => Ownership::Balance { demands: 0, stride: 1 },
                mode if mode.ceiling() => Ownership::Ceiling { demands: 0 },
                mode if mode.posting_meeting() => Ownership::Posting { paid: 0 },
                mode if mode.opposite_ties() =>
                    Ownership::OppositeTie { paid: 0, omitted: 0, issued: 0, pending: 0 },
                mode if mode.rebates() => Ownership::Rebate { paid: 0, omitted: 0 },
                mode if mode.composite().is_some() => Ownership::Composite { paid: 0 },
                mode if mode.online_ceiling() => Ownership::Online { paid: 0 },
                mode if mode.harmonic() => Ownership::Harmonic,
                mode if mode.watermarked() => Ownership::Watermark,
                Mode::Rolling { .. } => Ownership::Rolling,
                Mode::Fringe { .. } => Ownership::Fringe,
                _ => Ownership::First,
            },
            ..Tiny::default()
        })
    }

    /// The trace shares the execution reservation. Once omitted, all
    /// its buffers can be refunded without changing the recorded peak.
    fn release(self, space: &mut Space<'_>) {
        let bytes = self.events.capacity() * size_of::<Event>()
            + self.decisions.capacity() * size_of::<(Pair, u64, Proof)>()
            + self.skips.as_ref().map_or(0, Vec::capacity) * size_of::<[u64; 6]>()
            + self.strips.capacity() * size_of::<[u64; 3]>();
        space.release(self, bytes as u64);
    }

    fn limits(&self) -> (u64, usize) {
        #[cfg(feature = "crj-expanded-trace")]
        if self.expanded { return (1_048_576, 524_288) }
        (65_536, 4_096)
    }

    fn write(&self, cfg: &Config, strategy: &str, flags: [bool; 3], cap: Option<&Cap>, space: &mut Space<'_>) -> Publication {
        let [plus, inverse, known] = flags;
        Channel::Decisions.private(cfg, space, |w, s| {
            self.encode(w, strategy, plus, inverse, known, cap, |i| {
                if i.is_multiple_of(256) { s.check() }
            })
        })
    }

    // The expanded recorder must produce exactly the original private v1
    // bytes, including the ordering of zero and paid decisions.
    fn write_header(&self, w: &mut impl Write, cap: Option<&Cap>) -> io::Result<()> {
        if let Some(c) = cap {
            write!(w, "{{\"v\":2,\"slots\":{},\"transposed\":{},\"strip_retire\":{},\"strips\":{:?},",
                c.slots, c.transposed, c.retire, self.strips)?;
        } else if let Some(skips) = &self.skips {
            match self.ownership {
                Ownership::First => w.write_all(b"{\"v\":3,")?,
                Ownership::Union => w.write_all(b"{\"v\":4,")?,
                Ownership::Rolling => w.write_all(b"{\"v\":7,")?,
                Ownership::Watermark => w.write_all(b"{\"v\":8,")?,
                Ownership::Harmonic => w.write_all(b"{\"v\":11,")?,
                Ownership::Balance { demands, stride } => write!(w,
                    "{{\"v\":10,\"balance_m\":{demands},\"balance_s\":{stride},")?,
                Ownership::Ceiling { demands } => write!(w, "{{\"v\":13,\"ceiling_m\":{demands},")?,
                Ownership::Online { paid } => write!(w, "{{\"v\":14,\"online_m\":{paid},")?,
                Ownership::Posting { paid } => write!(w, "{{\"v\":15,\"online_m\":{paid},")?,
                Ownership::OppositeTie { paid, omitted, issued, pending } =>
                    write!(w, "{{\"v\":85,\"composite_h\":{paid},\"omitted\":{omitted},\"issued\":{issued},\"pending\":{pending},")?,
                Ownership::Rebate { paid, omitted } =>
                    write!(w, "{{\"v\":83,\"composite_h\":{paid},\"omitted\":{omitted},")?,
                Ownership::Composite { paid } => write!(w, "{{\"v\":76,\"composite_h\":{paid},")?,
                Ownership::Fringe => write!(w, "{{\"v\":5,\"fringe_k\":{FRINGE_K},")?,
            }
            write!(w, "\"skips\":{skips:?},")?;
        } else {
            w.write_all(b"{\"v\":1,")?;
        }
        Ok(())
    }

    fn encode(&self, w: &mut impl Write, strategy: &str, plus: bool, inverse: bool, known: bool, cap: Option<&Cap>, poll: impl Fn(usize)) -> io::Result<()> {
        self.write_header(w, cap)?;
        write!(w, "\"strategy\":\"{}\",\"plus\":{plus},\"inverse\":{inverse},\"predicate_known\":{known},\"pairs\":[", strategy)?;
        for (i, &((TermId(s), TermId(t)), _, _)) in self.decisions.iter().enumerate() {
            poll(i);
            if i != 0 { w.write_all(b",")? }
            write!(w, "[{s},{t}]")?;
        }
        w.write_all(b"],\"zero\":[")?;
        let mut sep = "";
        for (i, &((TermId(s), TermId(t)), _, proof)) in self.decisions.iter().enumerate() {
            poll(i);
            if let Proof::Zero(value) = proof {
                write!(w, "{sep}[{s},{t},{value}]")?;
                sep = ",";
            }
        }
        w.write_all(b"],\"events\":[")?;
        for (i, e) in self.events.iter().enumerate() {
            poll(i);
            if i != 0 { w.write_all(b",")? }
            let (TermId(s), TermId(t)) = e.pair;
            let (side, root) = if e.reverse { ('r', t) } else { ('f', s) };
            write!(w, "[{},{s},{t},\"{side}\",{root},{},", e.round, e.k)?;
            match e.neighbor { Some(TermId(y)) => write!(w, "{y}")?, None => w.write_all(b"null")? }
            write!(w, ",{}]", e.exhausted)?;
        }
        w.write_all(b"],\"decisions\":[")?;
        sep = "";
        for zero in [true, false] {
            for (i, &((TermId(s), TermId(t)), round, proof)) in self.decisions.iter().enumerate() {
                poll(i);
                if matches!(proof, Proof::Zero(_)) != zero { continue }
                write!(w, "{sep}[{round},{s},{t},\"{}\",{}]", proof.name(), proof.yes())?;
                sep = ",";
            }
        }
        w.write_all(b"]}\n")?;
        w.flush()
    }
}

/// Each strip visits a prefix of the still-live rows. Any absent
/// predecessor has been touched already, so the largest original
/// ordinal visited across all strips gives the distinct row count.
/// The kept columns belong to exactly one strip each.
#[derive(Default)]
struct Cap {
    slots: usize,
    strips: usize,
    completed: usize,
    transposed: bool,
    peak: usize,
    row_admissions: usize,
    column_admissions: usize,
    ordinal: usize,
    distinct_rows: usize,
    pivots: usize,
    retire: bool,
    retired: usize,
    future: u64,
}

struct Matching {
    rectangle: Option<bool>,
    roles: [usize; 2],
    size: usize,
    probes: u64,
    passes: u64,
    ns: u128,
}

/// Settlement is atomic. A plateau always supplies a reserve ledger
/// and a reserve always supplies the common round and posting counts.
pub(super) enum BidReceipt {
    Calibrated([u64; 4]),
    Reserve(([u64; 4], [u64; 3])),
    Plateau(([u64; 4], [u64; 3]), [u64; 5]),
}

#[derive(Default)]
pub(super) struct Meter {
    matching: Option<Matching>,
    contact: Option<String>,
    retained_roles: Option<(usize,usize)>,
    frames: super::frames::Trial,
    timed: bool,
    return_reuses: [u64; 2],
    pruned_edges: u64,
    rounds: u64,
    deferred: u64,
    repaid: u64,
    sealed: u64,
    certificate_roots: u64,
    redundant_roots: u64,
    composed_roots: u64,
    union_vertices: usize,
    union_bytes: u64,
    watermark_entries: usize,
    watermark_bytes: u64,
    watermark_hits: u64,
    watermark_misses: u64,
    harmonic_idle_fresh: u64,
    harmonic_paid_repeat: u64,
    posting_visits: u64,
    posting_commits: u64,
    posting_extensions: u64,
    // Only the selected clock writes its aggregate counts.
    clock_totals: [u64; 7],
    saturation: [u64; 5],
    composite_omitted: u64,
    composite_issued: u64,
    composite_pending: u64,
    ceiling_blocked: u64,
    fringe_lookups: u64,
    fringe_candidates: u64,
    skipped_vertices: u64,
    pending_skips: u64,
    positive_after_skip: u64,
    relayed: u64,
    exposed: u64,
    assisted: u64,
    citations: [u64; 3],
    sink_frames: u64,
    sink_max_depth: u64,
    sink_cycles: u64,
    sink_max_members: u64,
    sink_max_roles: u64,
    sink_live: u64,
    offers: u64,
    debits: u128,
    discount: u128,
    same_key: u64,
    free_rounds: u64,
    anchors: u64,
    max_streak: u32,
    merges: u64,
    transfers: [u64; 2],
    descents: u64,
    excluded: u64,
    rectangles: [u64; 2],
    dual: u128,
    alpha_max: u32,
    funded: u64,
    reused: u64,
    reused_edges: u64,
    exclusions: [u64; 2],
    fence_counts: u64,
    max_lag: u32,
    events: u64,
    seeks: u64,
    counts: u64,
    edges: u64,
    filter_ns: u128,
    group_ns: u128,
    replay_ns: u128,
    replay_bytes: Option<usize>,
    retained: Option<usize>,
    marked: Option<(usize, usize, bool, u128)>,
    sign_index: Option<[usize; 3]>,
    retention_ns: Option<u128>,
    sign_prefix: Option<(usize, [usize; 2], u128)>,
    weight_probe: Option<[usize; 2]>,
    ordinal_order: Option<([u32; 3], [u32; 3])>,
    total_ns: u128,
    probe_ns: u128,
    trace: Option<Tiny>,
    #[cfg(feature = "crj-expanded-trace")]
    trace_limit: Option<&'static str>,
    cap: Option<Cap>,
    factor_bytes: u64,
    input_bytes: u64,
    masks: Option<[u64; 5]>,
    fan: Option<[usize; 4]>,
    selection: Option<(bool, usize, u64)>,
    factor_request: u64,
}

impl Meter {
    pub(super) fn new(cfg: &Config) -> Self {
        let trace = Tiny::requested(cfg);
        Self { timed: cfg.log.is_some(), frames: super::frames::Trial::new(cfg.log.is_some()), trace, ..Self::default() }
    }

    fn drop_trace(&mut self, _limit: Option<&'static str>, space: &mut Space<'_>) {
        let Some(trace) = self.trace.take() else { return };
        #[cfg(feature = "crj-expanded-trace")]
        { self.trace_limit = _limit; }
        trace.release(space);
    }

    #[cfg(test)]
    pub(super) fn partial_counts(&self) -> [u64; 5] {
        [self.certificate_roots, self.skipped_vertices, self.pending_skips, self.positive_after_skip, self.sealed]
    }

    #[cfg(test)]
    pub(super) fn union_counts(&self) -> (usize, u64, u64, u64) {
        (self.union_vertices, self.union_bytes, self.composed_roots, self.redundant_roots)
    }

    #[cfg(test)]
    pub(super) fn union_skips(&self) -> Option<&[[u64; 6]]> {
        let trace = self.trace.as_ref()?;
        if matches!(trace.ownership, Ownership::First) { return None }
        trace.skips.as_deref()
    }

    #[cfg(test)]
    pub(super) fn fringe_counts(&self) -> (u64, u64) {
        (self.fringe_lookups, self.fringe_candidates)
    }

    #[cfg(test)]
    pub(super) fn residuals(&self) -> (u64, u64) { (self.sealed, self.relayed) }

    #[cfg(test)]
    pub(super) fn work(&self) -> (u64, u64, u64, u64) {
        (self.events, self.rounds, self.seeks, self.edges)
    }

    #[cfg(test)]
    pub(super) fn strip_work(&self) -> (usize, usize, usize, usize) {
        let c = self.cap.as_ref().expect("capped plan");
        (c.completed, c.peak, c.row_admissions, c.column_admissions)
    }

    pub(super) fn begin(&self) -> Option<Instant> { self.timed.then(Instant::now) }

    pub(super) fn matching(&mut self, roles: [usize; 2], size: usize, probes: u64, passes: u64, started: Option<Instant>) {
        let ns = started.map_or(0, |t| t.elapsed().as_nanos());
        self.matching = Some(Matching { rectangle: None, roles, size, probes, passes, ns });
    }

    pub(super) fn rectangle_cover(&mut self, roles: [usize; 2], reverse: bool, started: Option<Instant>) {
        let ns = started.map_or(0, |t| t.elapsed().as_nanos());
        self.matching = Some(Matching {
            rectangle: Some(reverse), roles, size: roles[0].min(roles[1]), probes: 0, passes: 0, ns,
        });
    }

    pub(super) fn request_contact(&mut self) {
        self.contact = Some(String::new());
    }

    pub(super) fn contact_work(&self) -> [u64; 2] { [self.events, self.edges] }

    /// A row-local worker can discard completed roots after the
    /// opening phase. Preserve logical role counts on its receipt.
    pub(super) fn contact_report(&mut self, roles: Option<(usize, usize)>, write: impl FnOnce(&mut String)) {
        if self.timed && let Some(output) = &mut self.contact {
            self.retained_roles = roles;
            write(output);
        }
    }

    pub(super) fn implicit_product(&self) -> bool {
        self.contact.is_some() || self.matching.as_ref().is_some_and(|m| m.rectangle.is_some())
    }

    pub(super) fn end(&mut self, started: Option<Instant>) {
        if let Some(t) = started { self.total_ns += t.elapsed().as_nanos() }
    }

    /// This interval covers building the weighted factors, maintaining
    /// the product, recycling cursors and all individual pivot intervals.
    pub(super) fn product_elapsed(&mut self, started: Option<Instant>) {
        if let Some(t) = started { self.total_ns = t.elapsed().as_nanos() }
    }

    pub(super) fn fan(&mut self, started: Option<Instant>, replay: Option<Instant>, stats: [usize; 4]) {
        self.replayed(replay);
        self.finish_filter(started, None);
        self.fan = Some(stats);
    }

    pub(super) fn rescanned(&mut self, started: Option<Instant>, replay: Option<Instant>,
        stats: [usize; 4], keep: (bool, usize, u64)) {
        self.fan(started, replay, stats);
        self.selection = Some(keep);
    }

    pub(super) fn masked(&mut self, started: Option<Instant>, cache: Option<&super::masks::Masks<'_>>) {
        self.product_elapsed(started);
        self.masks = cache.map(super::masks::Masks::summary);
    }

    /// Separate already materialized solution mappings from incremental
    /// filter scratch. The input remains live throughout speculative replay.
    pub(super) fn finish_filter(&mut self, started: Option<Instant>, accepted: Option<usize>) {
        if self.replay_bytes.is_some() { self.retained = accepted }
        if let Some(t) = started { self.filter_ns = t.elapsed().as_nanos() }
    }

    pub(super) fn grouped(&mut self, started: Option<Instant>) {
        if let Some(t) = started { self.group_ns = t.elapsed().as_nanos() }
    }

    pub(super) fn observe_order(&mut self, order: &mut [u32], key: impl Fn(u32) -> Pair, poll: impl FnMut()) {
        self.ordinal_order = Some(forecast(order, key, poll));
    }

    pub(super) fn indexed(&mut self, started: Option<Instant>, bytes: usize) {
        self.grouped(started);
        self.replay_bytes = Some(bytes);
    }

    pub(super) fn sign_prefix(
        &mut self, started: Option<Instant>, labels: usize, mass: [usize; 2], weighed: Option<[usize; 2]>,
    ) {
        if let Some(t) = started {
            self.sign_prefix = Some((labels, mass, t.elapsed().as_nanos()));
            self.weight_probe = weighed;
        }
    }

    pub(super) fn marked(&mut self, started: Option<Instant>, rows: usize, labels: usize, complement: bool) {
        if let Some(t) = started { self.marked = Some((rows, labels, complement, t.elapsed().as_nanos())) }
    }

    pub(super) fn sign_index(&mut self, covered: usize, selected: usize, writes: usize) {
        self.sign_index = Some([covered, selected, writes]);
    }

    pub(super) fn compacted(&mut self, started: Option<Instant>) {
        if let Some(t) = started { self.retention_ns = Some(t.elapsed().as_nanos()) }
    }

    pub(super) fn replayed(&mut self, started: Option<Instant>) {
        if let Some(t) = started { self.replay_ns = t.elapsed().as_nanos() }
    }

    pub(super) fn reserve_rows(&mut self, space: &mut Space<'_>, bytes: u64) -> Option<()> {
        space.input(bytes)?;
        self.input_bytes = bytes;
        Some(())
    }

    pub(super) fn reserve_factors(&mut self, space: &mut Space<'_>, bytes: u64, slots: Option<usize>) -> Option<()> {
        self.factor_request = bytes;
        self.cap = slots.map(|slots| Cap { slots, ..Cap::default() });
        space.input(bytes)?;
        self.factor_bytes = bytes;
        Some(())
    }

    pub(super) fn strip_layout(&mut self, transposed: bool, strips: usize, retire: bool) {
        let c = self.cap.as_mut().expect("strip slots reserved");
        c.transposed = transposed;
        c.strips = strips;
        c.retire = retire;
    }

    pub(super) fn begin_row(&mut self, ordinal: usize) {
        if let Some(c) = self.cap.as_mut() { c.ordinal = ordinal }
    }

    pub(super) fn strip_counts(&self) -> Option<Counts> {
        let c = self.cap.as_ref()?;
        let (rows, cols) = (c.distinct_rows, c.column_admissions);
        let (sources, targets) = if c.transposed { (cols, rows) } else { (rows, cols) };
        Some(Counts { sources, targets, pairs: c.pivots })
    }

    /// Counts are taken immediately before each eviction, including
    /// the last partially opened row if an allocation failed.
    pub(super) fn close_row(&mut self, (f, r): (usize, usize), pivots: usize, retired: bool) -> bool {
        let Some(c) = self.cap.as_mut() else { return false };
        debug_assert!(f <= 1 && f + r <= c.slots);
        c.peak = c.peak.max(f + r);
        c.row_admissions += f;
        if f != 0 { c.distinct_rows = c.distinct_rows.max(c.ordinal + 1) }
        c.retired += usize::from(retired);
        c.pivots += pivots;
        true
    }

    pub(super) fn close_strip(&mut self, columns: usize, count: Option<(u64,u64)>, space: &mut Space<'_>) -> Option<()> {
        let c = self.cap.as_mut().expect("strip slots reserved");
        c.column_admissions += columns;
        let Some((n, future)) = count else { return Some(()) };
        c.completed += 1;
        c.future += future;
        if let Some(t) = &mut self.trace {
            let len = t.strips.len();
            if len == t.strips.capacity() { space.grow(&mut t.strips, (2 * len).max(4))? }
            t.strips.push([self.rounds, t.decisions.len() as u64, n]);
        }
        Some(())
    }

    pub(super) fn probe<T>(&mut self, seek: bool, read: impl FnOnce() -> T) -> T {
        if seek { self.seeks += 1 } else { self.counts += 1 }
        let started = self.begin();
        let result = read();
        if let Some(t) = started { self.probe_ns += t.elapsed().as_nanos() }
        result
    }

    /// Record the original access stream, including repeated demands
    /// that resolve without issuing any physical work.
    pub(super) fn demand(&mut self, pair: Pair) { self.frames.demand(pair) }

    pub(super) fn direct(&mut self, arrivals: [Option<TermId>; 2]) -> Option<[Option<TermId>; 2]> {
        self.frames.delta(arrivals)
    }

    pub(super) fn posting_member(
        &mut self, probe: &dyn crate::storage::Probe, predicate: TermId, key: TermId,
        root_prefix: impl FnOnce() -> Option<(TermId, TermId)>, bracket: impl FnOnce() -> Option<bool>,
        rank: impl FnOnce() -> Option<bool>,
    ) -> Option<bool> {
        self.frames.member(probe, predicate, key, root_prefix, bracket, rank)
    }

    pub(super) fn close_probe(&mut self, probe: &dyn crate::storage::Probe, occupancy: [u64; 4]) {
        self.frames.residency(occupancy);
        if self.timed && super::frames::compressed().is_some() {
            self.frames.lane_work(probe.frame_work());
        }
    }

    pub(super) fn neighbor(&mut self, probe: &mut dyn crate::storage::Probe, prefix: &[TermId; 2], last: TermId, from: TermId) -> Option<TermId> {
        let started = self.begin();
        let result = self.frames.next(probe, prefix, last).unwrap_or_else(|| {
            self.seeks += 1;
            probe.seek(prefix, from).unwrap_or_else(|e| crate::storage_failure(e))
        });
        if let Some(t) = started { self.probe_ns += t.elapsed().as_nanos() }
        result
    }

    pub(super) fn return_event(&mut self, edge: bool, space: &mut Space<'_>) {
        self.events += 1;
        self.edges += u64::from(edge);
        // The v1 pair trace cannot express cross-root certificates.
        self.drop_trace(None, space);
    }

    pub(super) fn pruned(&mut self) { self.pruned_edges += 1 }

    pub(super) fn return_reuse(&mut self, positive: bool) {
        self.return_reuses[usize::from(positive)] += 1;
    }

    #[cfg(test)]
    pub(super) fn purchases(&self) -> (u64, u64) {
        (self.events - self.reused, self.edges - self.reused_edges)
    }

    #[cfg(test)]
    pub(super) fn balance(&self) -> (u64, u64) { (self.deferred, self.repaid) }

    pub(super) fn reuse(&mut self, edge: bool, space: &Space<'_>) {
        if self.reused.is_multiple_of(256) { space.check() }
        self.reused += 1;
        self.reused_edges += u64::from(edge);
    }

    pub(super) fn defer(&mut self) { self.deferred += 1 }

    pub(super) fn raise(&mut self, alpha: u32, delta: u32) {
        self.dual += u128::from(delta);
        self.alpha_max = self.alpha_max.max(alpha);
    }

    pub(super) fn fund(&mut self) { self.funded += 1 }

    #[cfg(test)]
    pub(super) fn funding(&self) -> (u128, u64) { (self.dual, self.funded) }

    pub(super) fn repay(&mut self) { self.repaid += 1 }

    pub(super) fn defer_lag(&mut self, pending: u32) {
        self.defer();
        self.max_lag = self.max_lag.max(pending);
    }

    pub(super) fn exclude(&mut self, counted: bool) { self.exclusions[usize::from(counted)] += 1 }

    pub(super) fn fence_count(&mut self) { self.fence_counts += 1 }

    #[cfg(test)]
    pub(super) fn fences(&self) -> ([u64; 2], u64, u32) {
        (self.exclusions, self.fence_counts, self.max_lag)
    }

    pub(super) fn rectangle(&mut self, yes: bool) {
        self.rectangles[usize::from(yes)] += 1;
    }

    #[cfg(test)]
    pub(super) fn rectangles(&self) -> [u64; 2] { self.rectangles }

    pub(super) fn citation(&mut self, answer: Option<bool>) {
        self.citations[match answer { None => 0, Some(false) => 1, Some(true) => 2 }] += 1;
    }

    pub(super) fn sink_frame(&mut self, depth: usize, space: &mut Space<'_>) {
        // Tiny v1 cannot express decisions outside the input order.
        self.drop_trace(None, space);
        self.sink_frames += 1;
        self.sink_max_depth = self.sink_max_depth.max(depth as u64);
    }

    pub(super) fn anchor(&mut self, streak: u32) {
        self.anchors += 1;
        self.max_streak = self.max_streak.max(streak);
    }

    #[cfg(test)]
    pub(super) fn representative_rounds(&self) -> (u64, u32) { (self.anchors, self.max_streak) }

    pub(super) fn union(&mut self) { self.merges += 1 }
    pub(super) fn descent(&mut self) { self.descents += 1 }

    #[cfg(test)]
    pub(super) fn cycles(&self) -> (u64, [u64; 2], u64, u64) {
        (self.merges, self.transfers, self.descents, self.excluded)
    }

    pub(super) fn sink_link(&mut self) { self.sink_live += 1 }

    pub(super) fn bid(&mut self, delta: u32, offers: usize, cells: usize, discount: u64) {
        self.dual += u128::from(delta);
        self.debits += (offers as u128) * u128::from(delta);
        self.discount += u128::from(discount);
        self.same_key += u64::from(offers > cells);
        self.free_rounds += u64::from(delta == 0);
    }

    #[cfg(test)]
    pub(super) fn bids(&self) -> (u128, u128, u128, u64, u64) {
        (self.dual, self.debits - self.discount, self.discount, self.same_key, self.free_rounds)
    }

    pub(super) fn sink_round(&mut self, roles: u64, members: usize) {
        self.offers += roles;
        self.sink_cycles += u64::from(members > 1);
        self.sink_max_members = self.sink_max_members.max(members as u64);
        self.sink_max_roles = self.sink_max_roles.max(roles);
    }

    #[cfg(test)]
    pub(super) fn components(&self) -> (u64, u64, u64) {
        (self.sink_cycles, self.sink_max_members, self.sink_max_roles)
    }

    pub(super) fn assistance(&mut self, advance: bool, space: &mut Space<'_>) {
        self.exposed += 1;
        self.assisted += u64::from(advance);
        // Tiny v1 infers the event root from the demand. Never log an
        // auxiliary advancement as a principal traversal.
        if advance { self.drop_trace(None, space) }
    }

    pub(super) fn round(&mut self, space: &Space<'_>) {
        if self.rounds.is_multiple_of(256) { space.check() }
        self.rounds += 1;
    }

    pub(super) fn settle(&mut self, receipt: BidReceipt) -> Option<()> {
        match receipt {
            BidReceipt::Calibrated(counts) => self.close_calibrated(counts),
            BidReceipt::Reserve((ledger, work)) => self.close_concave(ledger, work),
            BidReceipt::Plateau((ledger, work), counts) => self.close_saturated(ledger, work, counts),
        }
    }

    /// A tie moves both heads. Every priced round moves at least one.
    /// The directory can also contain partially paid, still unread cells.
    fn close_calibrated(&mut self, [ties, free, cells, bytes]: [u64; 4]) -> Option<()> {
        if self.events != self.rounds.checked_add(ties)? || ties > self.rounds
            || free > self.rounds || self.events.checked_sub(self.reused)? > cells {
            return None
        }
        self.clock_totals[..4].copy_from_slice(&[ties, free, cells, bytes]);
        Some(())
    }

    /// Each round serves at least one head. All other steps drain a
    /// reserve or activate a position. No head buys over one unit of
    /// service across all visits, including its initial reserve share.
    fn close_concave(
        &mut self, ledger: [u64; 4], [activations, steps, ticks]: [u64; 3],
    ) -> Option<()> {
        let [_, free, cells, _] = ledger;
        let positive = self.rounds.checked_sub(free)?;
        let internal = steps.checked_sub(self.rounds)?;
        let limit = positive.saturating_mul(u64::from(super::protocol::SERVICE_TICKS));
        if activations > cells || internal > cells.saturating_add(activations)
            || !(positive..=limit).contains(&ticks) {
            return None
        }
        self.close_calibrated(ledger)?;
        self.clock_totals[4..].copy_from_slice(&[activations, steps, ticks]);
        Some(())
    }

    /// A posting can reach its price cap on its first physical read.
    /// Every subsequent delivery there is a reuse, even for a new root.
    fn close_saturated(
        &mut self, ledger: [u64; 4], work: [u64; 3], counts: [u64; 5],
    ) -> Option<()> {
        let [saturations, first, delivered, untouched, excess] = counts;
        // Once the price is flat, every further delivery at that key
        // makes the whole bid free. A free tie can deliver two such heads.
        let repeats = delivered.checked_sub(saturations)?;
        let [ties, free, ..] = ledger;
        let positive = self.rounds.checked_sub(free)?;
        if first > saturations || saturations > work[0] || delivered > self.events
            || excess > repeats || (saturations == 0 && repeats != 0)
            || saturations > positive.checked_add(positive.min(ties))?
            || delivered.checked_sub(first)? > self.reused
            || saturations > self.events.checked_sub(self.reused)?
            || untouched > repeats || repeats > free.checked_add(free.min(ties))? {
            return None
        }
        self.close_concave(ledger, work)?;
        self.saturation = counts;
        Some(())
    }

    #[cfg(test)]
    pub(super) fn saturation_counts(&self) -> [u64; 5] { self.saturation }

    pub(super) fn fringe_lookup(&mut self) { self.fringe_lookups += 1 }

    pub(super) fn fringe_candidate(&mut self) { self.fringe_candidates += 1 }

    pub(super) fn certificate(&mut self) { self.certificate_roots += 1 }

    pub(super) fn watermark_attempt(&mut self, fresh: Option<bool>, entries: usize, bytes: u64) {
        self.watermark_entries = entries;
        self.watermark_bytes = bytes;
        if let Some(fresh) = fresh {
            self.watermark_repeat_visit(fresh);
        }
    }

    pub(super) fn harmonic_step(&mut self, fresh: bool, paired: bool) {
        self.harmonic_idle_fresh += u64::from(fresh && !paired);
        self.harmonic_paid_repeat += u64::from(!fresh && paired);
    }

    // Reconstruct the funded count from classifications independently
    // of the clock. Complete runs must also agree with physical events.
    pub(super) fn harmonic_counts(&self) -> [u64; 5] {
        let u = self.watermark_misses;
        let idle = self.harmonic_idle_fresh;
        let paid = self.harmonic_paid_repeat;
        [self.rounds, u, u - idle + paid, idle, paid]
    }

    pub(super) fn posting_open(&mut self, fresh: Option<bool>, entries: usize, bytes: u64) {
        self.watermark_attempt(fresh, entries, bytes);
        self.posting_visits += u64::from(fresh.is_some());
    }

    pub(super) fn watermark_repeat_visit(&mut self, fresh: bool) {
        self.watermark_misses += u64::from(fresh);
        self.watermark_hits += u64::from(!fresh);
    }

    pub(super) fn posting_commit(&mut self, extended: bool) {
        self.posting_commits += 1;
        self.posting_extensions += u64::from(extended);
    }

    pub(super) fn composite_close(&mut self, totals: [u64;7], [omitted, issued, pending]: [u64; 3]) -> Option<()> {
        let [prior, prior_f, ..] = self.clock_totals;
        let [h,f,u,r,early,waived,quotes] = totals;
        let classified = f.checked_add(issued)?;
        let claims = u.checked_add(pending)?;
        if omitted < self.composite_omitted || omitted.checked_add(issued)? > waived
            || issued < self.composite_issued || pending > issued
            || issued - pending < self.composite_issued - self.composite_pending
            || f < prior_f || h != prior.checked_add(u64::from(f > prior_f))?
            || self.events != f.checked_add(r)? || self.rounds != f.checked_add(waived)?
            || waived > early || early > r || r > classified || claims > r || h > u || u > f
            || self.watermark_misses != claims || self.watermark_hits != classified.checked_sub(claims)?
            || self.posting_visits > classified || quotes > self.posting_visits.checked_add(waived)?
        { return None }
        self.clock_totals = totals;
        self.composite_omitted = omitted;
        self.composite_issued = issued;
        self.composite_pending = pending;
        if let Some(t) = &mut self.trace {
            t.ownership = if matches!(t.ownership, Ownership::OppositeTie { .. }) {
                Ownership::OppositeTie { paid: h, omitted, issued, pending }
            } else if matches!(t.ownership, Ownership::Rebate { .. }) {
                Ownership::Rebate { paid: h, omitted }
            } else {
                Ownership::Composite { paid: h }
            };
        }
        self.posting_closed()
    }

    #[cfg(test)]
    pub(super) fn omitted(&self) -> u64 { self.composite_omitted }

    #[cfg(test)]
    pub(super) fn pending(&self) -> (u64, u64) { (self.composite_issued, self.composite_pending) }

    pub(super) fn posting_closed(&self) -> Option<()> {
        (self.posting_visits == self.posting_commits
            && self.clock_totals[0] <= self.posting_visits && self.posting_visits <= self.rounds
            && self.watermark_entries as u64 <= self.posting_extensions
            && self.posting_extensions <= self.posting_visits.min(self.watermark_misses)).then_some(())
    }

    #[cfg(test)]
    pub(super) fn posting_counts(&self) -> [u64; 3] {
        [self.posting_visits, self.posting_commits, self.posting_extensions]
    }

    /// Compare the decision clock to the delivered events before any
    /// binding is committed. Preserve diagnostics on a failed attempt.
    pub(super) fn balance_close(&mut self, counts: [u64; 7], blocked: Option<u64>) -> Option<()> {
        if counts[1] != counts[0].saturating_sub(1).isqrt() + 1 { return None }
        self.clock_close(counts, blocked, false)
    }

    /// The distinct root's selected delivery count can stay constant only
    /// on a free verdict. Reconcile before exposing this pivot to replay.
    pub(super) fn online_close(&mut self, counts: [u64; 7], blocked: u64) -> Option<()> {
        let [m, stride, f, ..] = counts;
        let [prior_m, _, prior_f, ..] = self.clock_totals;
        if stride != 0 || f < prior_f || m != prior_m.checked_add(u64::from(f > prior_f))? {
            return None
        }
        self.clock_close(counts, Some(blocked), true)
    }

    fn clock_close(&mut self, counts: [u64; 7], blocked: Option<u64>, online: bool) -> Option<()> {
        self.clock_totals = counts;
        let [demands, stride, f, u, r, idle, repeat] = counts;
        if let Some(tiny) = &mut self.trace {
            tiny.ownership = if online && matches!(tiny.ownership, Ownership::Posting { .. }) {
                Ownership::Posting { paid: demands }
            } else if online { Ownership::Online { paid: demands } }
                else if blocked.is_some() { Ownership::Ceiling { demands } }
                else { Ownership::Balance { demands, stride } };
        }
        self.ceiling_blocked = blocked.unwrap_or_default();
        let hits = f.checked_sub(u)?;
        let funded = u.checked_sub(idle)?.checked_add(repeat)?;
        let clock_ok = if let Some(denied) = blocked {
            // Each blocked bid is an idle step. Check the terminal
            // square against the exact cap, with no integer rounding.
            let cap = u128::from(u).pow(2).checked_mul(u128::from(demands));
            let product = u128::from(f) * u128::from(u);
            let paid = u128::from(r) * u128::from(r.saturating_sub(1));
            idle == 0 && u <= r && denied <= f.checked_sub(r)?
                && (r == 0 || paid < product)
                && cap.is_none_or(|c| u128::from(r).pow(2) <= c)
        } else {
            r == u.max(f.div_ceil(stride))
        };
        (self.rounds == f && self.events == f.checked_add(r)? && self.edges <= self.events
            && self.watermark_misses == u && self.watermark_hits == hits
            && self.watermark_entries as u64 <= u && repeat <= hits
            && funded == r && clock_ok
            && u128::from(f) <= u128::from(demands) * u128::from(u)).then_some(())
    }

    #[cfg(test)]
    pub(super) fn ceiling_counts(&self) -> [u64; 7] {
        let [m, _, f, u, r, idle, repeat] = self.clock_totals;
        [m, f, u, r, idle, repeat, self.ceiling_blocked]
    }

    #[cfg(test)]
    pub(super) fn ceiling_header(&self) -> Vec<u8> {
        let mut bytes = Vec::new();
        self.trace.as_ref().unwrap().write_header(&mut bytes, None).unwrap();
        bytes
    }

    #[cfg(test)]
    pub(super) fn clock_counts(&self) -> [u64; 7] { self.clock_totals }

    #[cfg(test)]
    pub(super) fn watermark_counts(&self) -> (usize, u64, u64, u64) {
        (self.watermark_entries, self.watermark_bytes, self.watermark_hits, self.watermark_misses)
    }

    pub(super) fn published(&mut self, vertices: usize, bytes: u64, skipped: bool) {
        if vertices == self.union_vertices {
            self.redundant_roots += 1;
        } else {
            self.certificate();
            self.composed_roots += u64::from(skipped);
        }
        self.union_vertices = vertices;
        self.union_bytes = bytes;
    }

    pub(super) fn won_after_skip(&mut self) { self.positive_after_skip += 1 }

    pub(super) fn skip_vertex(
        &mut self, (s, t): Pair, node: TermId, root: TermId, pending: bool, space: &mut Space<'_>,
    ) -> Option<()> {
        if self.skipped_vertices.is_multiple_of(256) { space.check() }
        self.skipped_vertices += 1;
        self.pending_skips += u64::from(pending);
        if self.skipped_vertices > 65536 { self.drop_trace(Some("skip_limit"), space) }
        if let Some(skips) = self.trace.as_mut().and_then(|t| t.skips.as_mut()) {
            let n = skips.len();
            if n == skips.capacity() { space.grow(skips, (2 * n).max(4))? }
            skips.push([self.rounds, s.0, t.0, node.0, root.0, u64::from(pending)]);
        }
        Some(())
    }

    pub(super) fn event(
        &mut self, pair: Pair, reverse: bool, k: u64, neighbor: Option<TermId>, exhausted: bool,
        space: &mut Space<'_>,
    ) -> Option<()> {
        self.events += 1;
        self.edges += u64::from(neighbor.is_some());
        self.frames.event(pair, self.rounds, reverse, k, neighbor, exhausted);
        if let Some(t) = &mut self.trace {
            let n = t.events.len();
            if self.events > t.limits().0 { self.drop_trace(Some("event_limit"), space); return Some(()) }
            if n == t.events.capacity() { space.grow(&mut t.events, (2 * n).max(4))? }
            t.events.push(Event { round: self.rounds, pair, reverse, k, neighbor, exhausted });
        }
        Some(())
    }

    pub(super) fn decide(&mut self, pair: Pair, proof: Proof, space: &mut Space<'_>) -> Option<()> {
        if let Proof::Equivalent(sign) = proof { self.transfers[usize::from(sign)] += 1 }
        self.excluded += u64::from(matches!(proof, Proof::Descent));
        self.relayed += u64::from(matches!(proof, Proof::Relay));
        self.sealed += u64::from(matches!(proof, Proof::Seal));
        self.frames.verdict(proof);
        if let Some(t) = &mut self.trace {
            let n = t.decisions.len();
            if n == t.limits().1 { self.drop_trace(Some("pair_limit"), space); return Some(()) }
            if n == t.decisions.capacity() { space.grow(&mut t.decisions, (2 * n).max(4))? }
            let round = if matches!(proof, Proof::Zero(_)) { 0 } else { self.rounds };
            t.decisions.push((pair, round, proof));
        }
        Some(())
    }

    // Only demand accounting can change the reported role cardinalities.
    // Other groups append counters in wire order without seeing any IDs.
    fn write_demand(&self, product: &mut String, cardinalities: Counts) -> Counts {
        use std::fmt::Write;
        let Counts { mut sources, mut targets, pairs } = cardinalities;
        if let Some([centers, nodes, tape, skipped]) = self.fan {
            write!(product, ",\"fan_centers\":{centers},\"prefix_nodes\":{nodes},\"tape_bytes\":{tape},\"prefix_skipped\":{skipped}").unwrap();
        }
        if let Some((default, count, bytes)) = self.selection {
            write!(product, ",\"rescan_default\":{default},\"rescan_exceptions\":{count},\"rescan_bytes\":{bytes}").unwrap();
        }
        if let Some(Matching { rectangle, roles, size, probes, passes, ns }) = &self.matching {
            if let Some(reverse) = rectangle {
                let side = if *reverse { "reverse" } else { "forward" };
                write!(product, r#","rectangle_cover":"{side}""#).unwrap();
            }
            write!(product, ",\"matched_pairs\":{size},\"matching_probes\":{probes},\"matching_passes\":{passes},\
                \"matching_ns\":{ns},\"opened_forward\":{sources},\"opened_reverse\":{targets}").unwrap();
            [sources, targets] = *roles;
        }
        if let Some(data) = &self.contact {
            if let Some(roles) = self.retained_roles { (sources, targets) = roles; }
            if data.is_empty() {
                product.push_str(r#","contact":"refused","contact_events":0,"contact_edges":0"#);
            } else {
                product.push_str(data);
            }
        }
        if let Some([bytes, fills, hits, restricted, skipped]) = self.masks {
            write!(product, ",\"mask_bytes\":{bytes},\"mask_fills\":{fills},\"mask_hits\":{hits},\"mask_restricted\":{restricted},\"mask_skipped\":{skipped}").unwrap();
        }
        Counts { sources, targets, pairs }
    }

    fn write_replay(&self, product: &mut String, peak: u64) {
        use std::fmt::Write;
        if self.input_bytes != 0 {
            write!(product, ",\"input_bytes\":{},\"scratch_bytes\":{}", self.input_bytes, peak - self.input_bytes).unwrap();
        }
        if self.filter_ns != 0 {
            write!(product, ",\"filter_ns\":{},\"group_ns\":{},\"replay_ns\":{}",
                self.filter_ns, self.group_ns, self.replay_ns).unwrap();
        }
        if let Some((positions, latest)) = self.ordinal_order {
            write!(product, ",\"first_rows\":{positions:?},\"latest_rows\":{latest:?}").unwrap();
        }
        if let Some(bytes) = self.replay_bytes {
            write!(product, ",\"replay_bytes\":{bytes}").unwrap();
        }
        if let Some(n) = self.retained {
            write!(product, ",\"retained_rows\":{n}").unwrap();
        }
    }

    fn write_selection(&self, product: &mut String) {
        use std::fmt::Write;
        if let Some((k, [no, yes], ns)) = self.sign_prefix {
            if let Some([reads, chunks]) = self.weight_probe {
                write!(product, ",\"weight_labels\":{k},\"weight_lower_no\":{no},\
                    \"weight_lower_yes\":{yes},\"weight_ns\":{ns},\"weight_reads\":{reads},\
                    \"weight_chunks\":{chunks}").unwrap();
            } else {
                write!(product, ",\"sign_prefix_labels\":{k},\"sign_prefix_no\":{no},\
                    \"sign_prefix_yes\":{yes},\"sign_prefix_ns\":{ns}").unwrap();
            }
        }
        if let Some((n, labels, complement, ns)) = self.marked {
            write!(product, ",\"marked_rows\":{n},\"marked_labels\":{labels},\"complement\":{complement},\"mark_ns\":{ns}").unwrap();
        }
        if let Some([covered, selected, writes]) = self.sign_index {
            write!(product, ",\"indexed_labels\":{covered},\"selected_labels\":{selected},\
                \"index_words\":{writes}").unwrap();
        }
        if let Some(ns) = self.retention_ns {
            write!(product, ",\"retention_ns\":{ns}").unwrap();
        }
        if self.factor_request != 0 {
            write!(product, ",\"factor_request\":{},\"factor_bytes\":{}", self.factor_request, self.factor_bytes).unwrap();
        }
    }

    fn write_strips(&self, product: &mut String, fallback: bool) {
        use std::fmt::Write;
        if let Some(c) = &self.cap {
            write!(product, ",\"slots\":{},\"strips\":{},\"completed_strips\":{},\"transposed\":{},\
                \"peak_cursors\":{},\"row_admissions\":{},\"column_admissions\":{}",
                c.slots, c.strips, c.completed, c.transposed, c.peak, c.row_admissions, c.column_admissions).unwrap();
            let skipped = if fallback { 0 } else { c.strips - c.completed };
            write!(product, ",\"strip_retire\":{},\"retired_rows\":{},\"future_answers\":{},\"skipped_strips\":{}",
                c.retire, c.retired, c.future, skipped).unwrap();
        }
    }

    fn write_certificates(&self, product: &mut String, mode: Mode) {
        use std::fmt::Write;
        if let Mode::Assist(_) = mode {
            write!(product, ",\"exposures\":{},\"assisted\":{}", self.exposed, self.assisted).unwrap();
        }
        if mode.cites() {
            let [absent, no, yes] = self.citations;
            write!(product, ",\"citation_miss\":{absent},\"citation_no\":{no},\"citation_yes\":{yes}").unwrap();
        }
        if mode.dependent() {
            write!(product, ",\"sink_frames\":{},\"sink_live\":{},\"sink_max_depth\":{},\
                \"sink_cycles\":{},\"sink_max_members\":{},\"sink_max_roles\":{},\"sink_roles\":{},\"sink_components\":{}",
                self.sink_frames, self.sink_live, self.sink_max_depth, self.sink_cycles, self.sink_max_members,
                self.sink_max_roles, self.offers, self.rounds).unwrap();
        }
        if mode.dependent() || matches!(mode, Mode::Spokes { .. }) {
            let [no, yes] = self.rectangles;
            write!(product, ",\"rect_no\":{no},\"rect_yes\":{yes}").unwrap();
        }
        if mode.frontier().is_some() || mode.dependent() || matches!(mode, Mode::Spokes { .. } | Mode::Residual { .. } | Mode::Assist(_)) {
            write!(product, ",\"sealed\":{},\"relayed\":{}", self.sealed, self.relayed).unwrap();
        }
        if matches!(mode, Mode::Seal { .. } | Mode::Arena { seal: true, .. }) {
            write!(product, ",\"sealed\":{}", self.sealed).unwrap();
        }
        if mode.certificate_direction().is_some() {
            write!(product, ",\"certificate_roots\":{},\"skipped_vertices\":{},\"pending_skips\":{},\"positive_after_skip\":{},\"sealed\":{}",
                self.certificate_roots, self.skipped_vertices, self.pending_skips, self.positive_after_skip, self.sealed).unwrap();
        }
    }

    fn write_clock(&self, product: &mut String, mode: Mode, completed: bool) {
        use std::fmt::Write;
        if matches!(mode, Mode::Union { .. } | Mode::Rolling { .. }) {
            write!(product, ",\"redundant_roots\":{},\"composed_roots\":{},\"union_vertices\":{},\"union_bytes\":{},\"list_ends\":{}",
                self.redundant_roots, self.composed_roots, self.union_vertices, self.union_bytes, self.events - self.edges).unwrap();
        }
        if mode.watermarked() {
            write!(product, ",\"watermark_entries\":{},\"watermark_bytes\":{},\"watermark_hits\":{},\"watermark_misses\":{}",
                self.watermark_entries, self.watermark_bytes, self.watermark_hits, self.watermark_misses).unwrap();
            if mode.harmonic() {
                let [f, u, r, idle, paid] = self.harmonic_counts();
                if completed {
                    debug_assert!(u <= r && r <= f);
                    debug_assert_eq!(f, u + self.watermark_hits);
                    debug_assert_eq!(self.events, f + r);
                }
                write!(product, ",\"harmonic_f\":{f},\"harmonic_u\":{u},\"harmonic_r\":{r},\"harmonic_idle_fresh\":{idle},\"harmonic_paid_repeat\":{paid}").unwrap();
            }
        }
        if mode.balanced() {
            let [m, s, f, u, r, idle, repeat] = self.clock_totals;
            write!(product, ",\"balance_m\":{m},\"balance_s\":{s},\"balance_f\":{f},\
                \"balance_u\":{u},\"balance_r\":{r},\"balance_idle_fresh\":{idle},\
                \"balance_paid_repeat\":{repeat}").unwrap();
        }
        if mode.ceiling() {
            let [m, _, f, u, r, idle, repeat] = self.clock_totals;
            write!(product, ",\"ceiling_m\":{m},\"ceiling_f\":{f},\"ceiling_u\":{u},\
                \"ceiling_r\":{r},\"ceiling_idle_fresh\":{idle},\"ceiling_paid_repeat\":{repeat},\
                \"ceiling_blocked\":{}", self.ceiling_blocked).unwrap();
        }
        if mode.online_ceiling() {
            let [m, _, f, u, r, idle, repeat] = self.clock_totals;
            write!(product, ",\"online_m\":{m},\"online_f\":{f},\"online_u\":{u},\
                \"online_r\":{r},\"online_idle_fresh\":{idle},\"online_paid_repeat\":{repeat},\
                \"online_blocked\":{}", self.ceiling_blocked).unwrap();
        }
    }

    fn write_posting(&self, product: &mut String, mode: Mode) {
        use std::fmt::Write;
        if let Some(price) = mode.composite() {
            let (p,q) = price.parts();
            let [h,f,u,r,early,waived,quotes] = self.clock_totals;
            write!(product, ",\"composite_p\":{p},\"composite_q\":{q},\"composite_h\":{h},\
                \"composite_f\":{f},\"composite_u\":{u},\"composite_r\":{r},\
                \"composite_early\":{early},\"composite_waived\":{waived},\"composite_quotes\":{quotes}").unwrap();
            if mode.opposite_ties() {
                write!(product, ",\"composite_issued\":{},\"composite_pending\":{}",
                    self.composite_issued, self.composite_pending).unwrap();
            }
            if mode.rebates() {
                write!(product, ",\"composite_omitted\":{}", self.composite_omitted).unwrap();
            }
        }
        if mode.posting_meeting() || mode.composite().is_some() {
            write!(product, ",\"posting_visits\":{},\"posting_commits\":{},\"posting_extensions\":{}",
                self.posting_visits, self.posting_commits, self.posting_extensions).unwrap();
        }
        if matches!(mode, Mode::Fringe { .. }) {
            write!(product, ",\"fringe_k\":{FRINGE_K},\"fringe_lookups\":{},\"fringe_candidates\":{},\"fringe_vertices\":{},\"fringe_bytes\":{}",
                self.fringe_lookups, self.fringe_candidates, self.union_vertices, self.union_bytes).unwrap();
            write!(product, ",\"redundant_roots\":{},\"composed_roots\":{},\"list_ends\":{}",
                self.redundant_roots, self.composed_roots, self.events - self.edges).unwrap();
        }
    }

    fn write_tariff(&self, product: &mut String, mode: Mode, completed: bool) {
        use std::fmt::Write;
        if let Mode::Weighted { price, .. } = mode {
            write!(product, ",\"alpha\":{},\"alpha_max\":{},\"dual\":{},\"funded\":{}", price as u8, self.alpha_max, self.dual, self.funded).unwrap();
        }
        if let Mode::Cycle { .. } = mode {
            let [no, yes] = self.transfers;
            write!(product, ",\"anchors\":{},\"full_rounds\":{},\"max_streak\":{}",
                self.anchors, self.rounds - self.anchors, self.max_streak).unwrap();
            write!(product, ",\"unions\":{},\"transfer_no\":{no},\"transfer_yes\":{yes},\"descent_groups\":{},\"descent_no\":{}",
                self.merges, self.descents, self.excluded).unwrap();
        }
        if let Some(tariff) = mode.tariff() {
            let (alpha, beta) = tariff.prices();
            let paid = u128::from(alpha) * u128::from(self.events - self.reused)
                + u128::from(beta) * u128::from(self.events);
            let credit = self.debits - self.discount;
            write!(product, ",\"alpha\":{alpha},\"beta\":{beta},\"paid\":{paid},\"credit\":{credit},\
                \"dual\":{},\"discount\":{},\"same_key\":{},\"free_rounds\":{}",
                self.dual, self.discount, self.same_key, self.free_rounds).unwrap();
            // A capacity refusal can interrupt a partially executed
            // round. Only completed schedules certify a final balance.
            if completed {
                write!(product, ",\"unread_credit\":{}", credit - paid).unwrap();
            }
        }
    }

    fn write_bids(&self, product: &mut String, mode: Mode, completed: bool) {
        use std::fmt::Write;
        if mode.has_ledger() && completed {
            let [ties, free, cells, bytes, ..] = self.clock_totals;
            write!(product, r#","ties":{ties},"free_rounds":{free},"bid_cells":{cells},"bid_bytes":{bytes}"#).unwrap();
            if matches!(mode, Mode::Concave { .. } | Mode::Plateau { .. }) {
                let [.., active, steps, ticks] = self.clock_totals;
                write!(product, r#","bid_activations":{active},"bid_steps":{steps},"bid_ticks":{ticks}"#).unwrap();
            }
            if let Mode::Plateau { .. } = mode {
                let [capped, first, delivered, untouched, excess] = self.saturation;
                write!(product, r#","bid_saturations":{capped},"bid_saturated_first":{first},"bid_saturated_deliveries":{delivered},"bid_untouched":{untouched},"bid_excess":{excess}"#).unwrap();
            }
        }
        if mode.posts() || mode.tariff().is_some() || mode.has_ledger() {
            write!(product, ",\"reused\":{},\"reused_edges\":{},\"items\":{},\"edge_items\":{}",
                   self.reused, self.reused_edges, self.events - self.reused, self.edges - self.reused_edges).unwrap();
        }
    }

    fn write_deferred(&self, product: &mut String, mode: Mode) {
        use std::fmt::Write;
        if let Mode::Deferred(_) = mode {
            write!(product, ",\"deferred\":{},\"repaid\":{}", self.deferred, self.repaid).unwrap();
            if let Mode::Deferred(Opening::Fence { .. }) = mode {
                let [free, degree] = self.exclusions;
                write!(product, ",\"fence_free\":{free},\"fence_degree\":{degree},\"fence_counts\":{},\"max_lag\":{}",
                    self.fence_counts, self.max_lag).unwrap();
            }
        }
    }

    pub(super) fn report(&self, (cfg, mode): (&Config, Mode), walk: Option<&Walk>, rows: usize, cardinalities: Counts, reason: &str, mut space: Option<&mut Space<'_>>) {
        let fallback = matches!(reason, "capacity" | "policy" | "staging" | "producer"
            | "clock_invariant" | "clock_overflow" | "clock_limit");
        let eligible = fallback || matches!(reason, "eligible" | "observe_capacity");
        let plus = walk.is_some_and(|w| !w.zero);
        let inverse = walk.is_some_and(|w| w.reverse);
        let known = walk.is_some_and(|w| w.predicate.is_some());
        let flags = [plus, inverse, known];
        #[cfg(feature = "crj-expanded-trace")]
        let status = self.expanded_report(cfg, mode, flags, cardinalities.pairs, reason, space.as_deref_mut());
        #[cfg(not(feature = "crj-expanded-trace"))]
        let status = None::<&str>;
        // A requested trace is complete only after the record has been
        // flushed. Expanded traces carry their own status.
        let legacy_omitted = status.is_none() && cfg.trace.is_some()
            && (fallback || !self.trace.as_ref().zip(space.as_deref_mut())
                .is_some_and(|(t, s)| t.write(cfg, &cfg.name(mode), flags, self.cap.as_ref(), s) == Publication::Complete));
        let peak = space.map_or(0, |s| s.peak());
        if cfg.log.is_some() {
            let mut product = String::new();
            let completed = reason == "eligible";
            let Counts { sources, targets, pairs } = self.write_demand(&mut product, cardinalities);
            self.write_replay(&mut product, peak);
            self.write_selection(&mut product);
            self.write_strips(&mut product, fallback);
            self.write_certificates(&mut product, mode);
            self.write_clock(&mut product, mode, completed);
            self.write_posting(&mut product, mode);
            self.write_tariff(&mut product, mode, completed);
            self.write_bids(&mut product, mode, completed);
            self.write_deferred(&mut product, mode);
            self.frames.report(&mut product);
            let omitted = if let Some(status) = status {
                use std::fmt::Write;
                write!(&mut product, r#","trace_profile":"expanded-v1","trace_status":"{status}""#).unwrap();
                status != "complete"
            } else {
                legacy_omitted
            };
            let [gap_hits, walk_hits] = self.return_reuses;
            let pruned_edges = self.pruned_edges;
            let line = format!(
                "{{\"v\":1,\"strategy\":\"{}\",\"eligible\":{eligible},\"reason\":\"{reason}\",\"rows\":{rows},\
                 \"sources\":{sources},\"targets\":{targets},\"pairs\":{pairs},\"plus\":{plus},\"inverse\":{inverse},\
                 \"predicate_known\":{known},\"events\":{},\"seeks\":{},\"edges\":{},\"rounds\":{},\"scheduler_ns\":{},\
                 \"fallback\":{fallback},\"counts\":{},\"probe_ns\":{},\"peak_bytes\":{peak},\"pruned_edges\":{pruned_edges},\"gap_hits\":{gap_hits},\"walk_hits\":{walk_hits},\"trace_omitted\":{}{product}}}\n",
                cfg.name(mode), self.events, self.seeks, self.edges, self.rounds, self.total_ns.saturating_sub(self.probe_ns),
                self.counts, self.probe_ns, omitted
            );
            Channel::Decisions.report(cfg, &line);
        }
    }
}

impl Meter {
    /// The aggregate stream is safe to publish. Only explicit tracing
    /// of a small complete run also writes private keys and weights.
    pub(super) fn factor(&self, cfg: &Config, keys: [&[TermId]; 2], mass: [&[u64]; 2], [count,bulk,scanned]: [u64;3], space: &mut Space<'_>) {
        if cfg.log.is_some() {
            let summary = format!("{{\"v\":1,\"count\":{count},\"bulk\":{bulk},\"scanned\":{scanned},\"sources\":{},\"targets\":{}}}\n", keys[0].len(), keys[1].len());
            Channel::Factors.report(cfg, &summary);
        }
        if self.trace.is_none() { return }
        Channel::Factors.private(cfg, space, |w, s| {
            write!(w,"{{\"count\":{count}")?;
            for (i,side) in ["source","target"].iter().enumerate() {
                write!(w,",\"{side}_ids\":[")?;
                let mut sep = "";
                for (ordinal, TermId(k)) in keys[i].iter().enumerate() {
                    if ordinal.is_multiple_of(256) { s.check() }
                    write!(w,"{sep}{k}")?;
                    sep = ",";
                }
                write!(w,"],\"{side}_weights\":{:?}",mass[i])?;
            }
            writeln!(w,"}}")?;
            w.flush()
        });
    }
}

/// Independently measure when the first 256, 65536 and 16777216
/// distinct pairs have been passed and how far the same multiplicities
/// could delay each crossing. Input is the observer's pair-sorted row
/// permutation. No ordinal directory or extra per-row allocation is used.
fn forecast(
    order: &mut [u32],
    key: impl Fn(u32) -> Pair,
    mut poll: impl FnMut(),
) -> ([u32; 3], [u32; 3]) {
    const BOUNDARIES: [usize; 3] = [256, 65536, 16777216];
    let n = order.len();
    // Each group becomes a run of its minimum original row index.
    let mut start = 0;
    while start < n {
        let mut first = order[start];
        let pair = key(first);
        let mut end = start + 1;
        while end < n && key(order[end]) == pair {
            poll();
            first = first.min(order[end]);
            end += 1;
        }
        for row in &mut order[start..end] {
            poll();
            *row = first;
        }
        start = end;
    }
    // Sorting restores the order of first occurrences. Compact lengths
    // over consumed input so their decreasing prefix sums can be reused.
    order.sort_unstable_by_key(|&v| {
        poll();
        v
    });
    let mut positions = [n as u32; 3];
    let mut distinct = 0;
    start = 0;
    while start < n {
        poll();
        let first = order[start];
        let mut end = start + 1;
        while end < n && order[end] == first {
            poll();
            end += 1;
        }
        if let Some(level) = BOUNDARIES.iter().position(|&b| b == distinct) {
            positions[level] = first;
        }
        order[distinct] = (end - start) as u32;
        distinct += 1;
        start = end;
    }
    let multiplicity = &mut order[..distinct];
    multiplicity.sort_unstable_by_key(|&v| {
        poll();
        std::cmp::Reverse(v)
    });
    let mut latest = [n as u32; 3];
    let mut sum = 0;
    for (i, &count) in multiplicity.iter().enumerate() {
        poll();
        if let Some(level) = BOUNDARIES.iter().position(|&b| b == i) {
            latest[level] = sum;
        }
        sum += count;
    }
    (positions, latest)
}

#[cfg(test)]
#[test]
fn certificate_tapes_pin_distinct_retention_rules() {
    use super::protocol::Race;
    for reverse in [false, true] {
        for (mode, expected) in [
            (Mode::Rolling { reverse, schedule: Race::Solo }, r#"{"v":7,"skips":[],"#),
            (Mode::Rolling { reverse, schedule: Race::Paired }, r#"{"v":7,"skips":[],"#),
            (Mode::Rolling { reverse, schedule: Race::Meeting }, r#"{"v":7,"skips":[],"#),
            (Mode::Rolling { reverse, schedule: Race::Watermark { meeting: false } }, r#"{"v":8,"skips":[],"#),
            (Mode::Rolling { reverse, schedule: Race::Watermark { meeting: true } }, r#"{"v":8,"skips":[],"#),
            (Mode::Rolling { reverse, schedule: Race::Balance { meeting: false } },
                r#"{"v":10,"balance_m":0,"balance_s":1,"skips":[],"#),
            (Mode::Rolling { reverse, schedule: Race::Balance { meeting: true } },
                r#"{"v":10,"balance_m":0,"balance_s":1,"skips":[],"#),
            (Mode::Rolling { reverse, schedule: Race::Harmonic { meeting: false } }, r#"{"v":11,"skips":[],"#),
            (Mode::Rolling { reverse, schedule: Race::Harmonic { meeting: true } }, r#"{"v":11,"skips":[],"#),
            (Mode::Rolling { reverse, schedule: Race::CeilingMeeting }, r#"{"v":13,"ceiling_m":0,"skips":[],"#),
            (Mode::Rolling { reverse, schedule: Race::OnlineMeeting }, r#"{"v":14,"online_m":0,"skips":[],"#),
            (Mode::Rolling { reverse, schedule: Race::PostingMeeting }, r#"{"v":15,"online_m":0,"skips":[],"#),
            (Mode::Partial { reverse }, r#"{"v":3,"skips":[],"#),
            (Mode::Union { reverse }, r#"{"v":4,"skips":[],"#),
            (Mode::Rolling { reverse, schedule: super::protocol::Race::Paired }, r#"{"v":7,"skips":[],"#),
            (Mode::Fringe { reverse }, r#"{"v":5,"fringe_k":8,"skips":[],"#),
        ] {
            let mut cfg = Config::new(mode);
            cfg.trace = Some(Default::default());
            let mut bytes = Vec::new();
            Tiny::requested(&cfg).unwrap().write_header(&mut bytes, None).unwrap();
            assert_eq!(bytes, expected.as_bytes());
        }
    }
}

#[cfg(test)]
mod trace_budget_tests {
    use super::*;
    use crate::MemoryBudget;

    const PAIR: Pair = (TermId(1), TermId(2));

    fn event(meter: &mut Meter, space: &mut Space<'_>) {
        meter.round(space);
        meter.event(PAIR, false, meter.work().0 + 1, Some(PAIR.1), false, space).unwrap();
    }

    fn skip(meter: &mut Meter, space: &mut Space<'_>) {
        meter.skip_vertex(PAIR, PAIR.0, PAIR.1, false, space).unwrap();
    }

    fn decision(meter: &mut Meter, space: &mut Space<'_>) {
        meter.decide(PAIR, Proof::Forward, space).unwrap();
    }

    // Keep every trace buffer live and pin all remaining query memory.
    // Only retiring the trace can make room for the next operator charge.
    fn check_release(
        prepare: impl FnOnce(&mut Meter, &mut Space<'_>),
        omit: impl Fn(&mut Meter, &mut Space<'_>),
    ) {
        let budget = MemoryBudget::new(8 << 20);
        {
            let mut space = Space::new(Some(&budget), 0, None).unwrap();
            let files = tape_tests::Files::new();
            let mut meter = Meter::new(&files.config(Mode::Union { reverse: false }));
            let other = 73;
            meter.reserve_factors(&mut space, other, Some(2)).unwrap();
            event(&mut meter, &mut space);
            let event_bytes = budget.used();
            assert!(event_bytes > other);
            decision(&mut meter, &mut space);
            let both = budget.used();
            assert!(both > event_bytes);
            meter.close_strip(1, Some((1, 0)), &mut space).unwrap();
            assert!(budget.used() > both);
            skip(&mut meter, &mut space);
            prepare(&mut meter, &mut space);
            assert!(meter.union_skips().is_some());
            let peak = space.peak();
            let charged = budget.used() - other;
            assert!(charged > 0);
            let hold = budget.try_charge(budget.available()).unwrap();
            assert!(space.input(1).is_none());
            omit(&mut meter, &mut space);
            assert!(meter.union_skips().is_none());
            assert_eq!(budget.available(), charged);
            assert_eq!(space.peak(), peak);
            omit(&mut meter, &mut space);
            assert_eq!(budget.available(), charged);
            space.input(charged).unwrap();
            assert_eq!(budget.available(), 0);
            drop(hold);
        }
        assert_eq!(budget.used(), 0);
    }

    #[test]
    fn preserve_the_last_allowed_record_then_refund_all_capacity() {
        check_release(|m, s| { for _ in 1..65536 { event(m, s) } }, event);
        check_release(|m, s| { for _ in 1..65536 { skip(m, s) } }, skip);
        check_release(|m, s| { for _ in 1..4096 { decision(m, s) } }, decision);
    }

    #[test]
    fn unrepresentable_schedules_retire_the_trace_exactly_once() {
        check_release(|_, _| {}, |m, s| m.return_event(false, s));
        check_release(|_, _| {}, |m, s| m.sink_frame(1, s));
        check_release(|m, s| m.assistance(false, s), |m, s| m.assistance(true, s));
    }
}

#[cfg(test)]
mod order_tests {
    use super::forecast;

    #[test]
    fn sorting_recovers_boundaries_and_exact_multiplicity_limits() {
        use super::super::TermId;
        let mut keys: Vec<u64> = (0..65537).rev().collect();
        keys.splice(128..128, [65536; 8]);
        keys.splice(4100..4100, [65119; 100]);
        keys.extend([0; 700]);
        let key = |i: u32| (TermId(keys[i as usize] + 1), TermId(1));
        let mut order: Vec<_> = (0..keys.len() as u32).rev().collect();
        order.sort_unstable_by_key(|&i| key(i));
        let n = keys.len() as u32;
        assert_eq!(
            forecast(&mut order, key, || {}),
            (
                [256 + 8, 65536 + 8 + 100, n],
                [256 + 8 + 100 + 700, 65536 + 8 + 100 + 700, n]
            )
        );
        assert_eq!(forecast(&mut [], key, || {}), ([0; 3], [0; 3]));
    }
}
