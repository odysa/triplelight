//! Positive diagonal of a union of forward links. Intersect the two
//! endpoint domains, test cycles on their induced graph, then restore
//! first-subject order. Neither a step table nor a closure is materialized.
mod adaptive;
mod membership;
mod span;

use super::{Frame, Search, next_candidate, slots};
use crate::path::physical::Scope;
use crate::path::{Links, P, PathBuffer, Perm, Row, Snapshot, TermId, UNBOUND};
use crate::storage::Probe;
use crate::{limits::Reservation, plan_trace, storage_failure};
use std::sync::OnceLock;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Layout {
    Packed,
    Compact,
    Single,
    Adaptive,
    Plain,
    Bits,
    Span,
    Route,
    Survey,
    Sparse,
}

impl Layout {
    fn selected() -> Option<Self> {
        static POLICY: OnceLock<Option<Layout>> = OnceLock::new();
        *POLICY.get_or_init(|| match std::env::var("TL_PATH_UNION").as_deref() {
            Ok("packed") => Some(Self::Packed),
            Ok("compact") => Some(Self::Compact),
            Ok("single") => Some(Self::Single),
            Ok("adaptive") => Some(Self::Adaptive),
            Ok("plain") => Some(Self::Plain),
            Ok("bits") => Some(Self::Bits),
            Ok("span") => Some(Self::Span),
            Ok("route") => Some(Self::Route),
            Ok("sparse") => Some(Self::Sparse),
            Ok("survey") => Some(Self::Survey),
            _ => None,
        })
    }

    fn label(self) -> &'static str {
        match self {
            Self::Packed => "packed",
            Self::Compact => "compact",
            Self::Single => "single",
            Self::Adaptive => "adaptive",
            Self::Plain => "plain",
            Self::Bits => "bits",
            Self::Span => "span",
            Self::Route => "route",
            Self::Survey => "survey",
            Self::Sparse => "sparse",
        }
    }

    fn scratch(self, n: usize) -> Option<u64> {
        match self {
            Self::Packed => {
                u32::try_from(n).ok()?;
                Some(Search::<u32>::bytes(n))
            }
            Self::Compact if n <= MAX_ACTIVE => {
                let width = 2 * size_of::<u32>() + size_of::<Frame<u32>>();
                (n as u64).checked_mul(width as u64)
            }
            _ => None,
        }
    }
}

// Each arm has its own storage cursor. In a monotone endpoint scan a
// sparse arm can stay ahead for many steps. None means exhausted.
struct Arm<'a> {
    predicate: TermId,
    probe: Box<dyn Probe + 'a>,
    next: Option<TermId>,
    _held: Option<Reservation<'a>>,
}

impl Arm<'_> {
    fn endpoint(&mut self, target: TermId, seeks: &mut u64) -> Option<TermId> {
        if self.next? < target {
            *seeks = seeks.saturating_add(1);
            self.next = self
                .probe
                .seek(&[self.predicate], target)
                .unwrap_or_else(|e| storage_failure(e));
        }
        self.next
    }
}

fn cursors<'a, S: Snapshot + ?Sized>(
    scope: &Scope<'a, S>,
    links: &Links,
    perm: Perm,
) -> Option<PathBuffer<'a, Arm<'a>>> {
    let mut arms = scope.list(size_of::<Arm<'_>>() as u64);
    arms.stage_capacity(links.arms().len())?;
    for &(predicate, _) in links.arms() {
        // Each arm owns a single reservation for its entire private
        // cursor. Its handle lives in the already admitted arm array.
        let mut held = None;
        let probe = if let Some(budget) = scope.budget {
            let probe = scope.graph.try_probe(perm, &mut |bytes| {
                let Ok(bytes) = u64::try_from(bytes) else {
                    return false;
                };
                held = budget.try_charge(bytes).ok();
                held.is_some()
            })?;
            held.as_ref()?;
            probe
        } else {
            scope.graph.probe(perm)
        };
        arms.values.push(Arm {
            predicate,
            probe,
            next: Some(UNBOUND),
            _held: held,
        });
    }
    Some(arms)
}

fn minimum(arms: &mut [Arm<'_>], from: TermId, seeks: &mut u64) -> Option<TermId> {
    let mut hit = None;
    for arm in arms {
        if let Some(x) = arm.endpoint(from, seeks) {
            if x == from {
                return Some(x);
            }
            hit = Some(hit.map_or(x, |y: TermId| x.min(y)));
        }
    }
    hit
}

/// Intersect sorted unions. Drives both counting and collection.
/// Each hit advances both streams. An unmatched object skips a gap.
fn domain<S: Snapshot + ?Sized>(
    scope: &Scope<'_, S>,
    links: &Links,
    seeks: &mut u64,
    mut emit: impl FnMut(TermId) -> Option<()>,
) -> Option<()> {
    merge(scope, links, seeks, |id, _| emit(id))
}

/// After a hit, each subject cursor carries either a witness or a gap.
/// A cursor that still trails the hit is unknown. Advancing it early is
/// optional: subsequent domain targets are strictly greater than the hit.
fn merge<S: Snapshot + ?Sized>(
    scope: &Scope<'_, S>,
    links: &Links,
    seeks: &mut u64,
    mut emit: impl FnMut(TermId, &mut [Arm<'_>]) -> Option<()>,
) -> Option<()> {
    let mut subjects = cursors(scope, links, Perm::Pso)?;
    let mut objects = cursors(scope, links, Perm::Pos)?;
    // Zero denotes UNBOUND and cannot occur in a stored triple.
    let mut target = TermId(1);
    loop {
        scope.check();
        let Some(x) = minimum(&mut subjects.values, target, seeks) else {
            break;
        };
        let Some(y) = minimum(&mut objects.values, x, seeks) else {
            break;
        };
        if x == y {
            emit(x, &mut subjects.values)?;
            let Some(next) = x.0.checked_add(1) else {
                break;
            };
            target = TermId(next);
        } else {
            target = y;
        }
    }
    Some(())
}

fn adjacent(arms: &mut [Arm<'_>], node: TermId, from: TermId, seeks: &mut u64) -> Option<TermId> {
    let mut hit = None;
    for arm in arms {
        *seeks = seeks.saturating_add(1);
        if let Some(y) = arm
            .probe
            .seek(&[arm.predicate, node], from)
            .unwrap_or_else(|e| storage_failure(e))
        {
            if y == from {
                return Some(y);
            }
            hit = Some(hit.map_or(y, |z: TermId| y.min(z)));
        }
    }
    hit
}

// An active slot can carry a self-loop flag. All terminal sentinels
// are strictly larger than every such flagged stack position.
const SELF: u32 = 1 << 31;
const MAX_ACTIVE: usize = SELF as usize - 3;
const FRESH: u32 = u32::MAX;
const YES: u32 = u32::MAX - 1;
const NO: u32 = u32::MAX - 2;

/// Cycle membership alone needs neither a component label nor a successor
/// index. The cost is that edges to finished ranks may be probed again.
fn compact(
    ids: &mut Vec<TermId>,
    seek: &mut impl FnMut(TermId, TermId) -> Option<TermId>,
    check: &impl Fn(),
) -> Option<()> {
    let n = ids.len();
    if n > MAX_ACTIVE {
        return None;
    }
    let mut state = slots(n)?;
    let mut active = slots(n)?;
    let mut frames = slots(n)?;
    while state.len() < n {
        check();
        state.resize((state.len() + 4096).min(n), FRESH);
    }
    let open = |v: usize,
                root: u32,
                state: &mut [u32],
                active: &mut Vec<u32>,
                frames: &mut Vec<Frame<u32>>| {
        let entry = active.len() as u32;
        state[v] = entry;
        active.push(v as u32);
        frames.push(Frame {
            entry,
            low: entry,
            next: root,
        });
    };
    for root in 0..n {
        if root.is_multiple_of(4096) {
            check()
        }
        if state[root] != FRESH {
            continue;
        }
        open(root, root as u32, &mut state, &mut active, &mut frames);
        while let Some(frame) = frames.last_mut() {
            let entry = frame.entry as usize;
            let x = active[entry] as usize;
            if let Some(y) = next_candidate(
                ids.as_slice(),
                ids[x],
                frame.next as usize,
                seek,
                check,
                |i| i,
            ) {
                frame.next = y as u32 + 1;
                match state[y] {
                    FRESH => open(y, root as u32, &mut state, &mut active, &mut frames),
                    YES | NO => {}
                    _ if x == y => state[x] |= SELF,
                    slot => frame.low = frame.low.min(slot & !SELF),
                }
                continue;
            }
            let done = frames.pop()?;
            if done.entry == done.low {
                let cyclic = active.len() > entry + 1 || state[x] & SELF != 0;
                for (i, rank) in active.drain(entry..).enumerate() {
                    if i.is_multiple_of(4096) {
                        check()
                    }
                    state[rank as usize] = if cyclic { YES } else { NO };
                }
            } else {
                let parent = frames.last_mut()?;
                parent.low = parent.low.min(done.low);
            }
        }
    }
    let mut verdicts = state.into_iter().enumerate();
    ids.retain(|_| {
        let (i, status) = verdicts.next().unwrap();
        if i.is_multiple_of(4096) {
            check()
        }
        status == YES
    });
    Some(())
}

/// A materializer consumes the remaining members in rank order on
/// each arm. A member is removed exactly when its row was emitted.
trait Members {
    fn count(&self) -> usize;
    fn take(&mut self, check: &impl Fn(), emit: impl FnMut(TermId) -> Option<bool>) -> Option<()>;
}

impl Members for [TermId] {
    fn count(&self) -> usize {
        self.len()
    }

    fn take(
        &mut self,
        check: &impl Fn(),
        mut emit: impl FnMut(TermId) -> Option<bool>,
    ) -> Option<()> {
        for (i, id) in self.iter_mut().enumerate() {
            if i.is_multiple_of(4096) {
                check()
            }
            if *id != UNBOUND && emit(*id)? {
                *id = UNBOUND;
            }
        }
        Some(())
    }
}

/// The ordinary closure visits subjects of each alternative in PSO
/// order. A subject belongs to the first arm on which it has *any*
/// outgoing edge, even when that edge goes to a noncandidate sink.
fn materialize<S: Snapshot + ?Sized>(
    scope: &Scope<'_, S>,
    links: &Links,
    members: &mut (impl Members + ?Sized),
    input: &[TermId],
    slot: usize,
    stats: &mut Stats,
) -> Option<Vec<Row>> {
    let count = members.count();
    if count == 0 {
        return Some(Vec::new());
    }
    let mut arms = cursors(scope, links, Perm::Pso)?;
    let width = size_of::<Row>().checked_add(std::mem::size_of_val(input))?;
    let bytes = (count as u64).checked_mul(width as u64)?;
    let _output = scope.budget.map(|b| b.try_charge(bytes)).transpose().ok()?;
    stats.output_bytes = bytes;
    let mut out = slots(count)?;
    let last = arms.len().checked_sub(1)?;
    for (arm, cursor) in arms.values.iter_mut().enumerate() {
        members.take(&|| scope.check(), |id| {
            if arm != last && cursor.endpoint(id, &mut stats.order_seeks) != Some(id) {
                return Some(false);
            }
            if out.len() >= count {
                return None;
            }
            let mut row = slots(input.len())?;
            row.extend_from_slice(input);
            row[slot] = id;
            out.push(row);
            Some(true)
        })?;
    }
    scope.check();
    (out.len() == count).then_some(out)
}

#[derive(Default)]
struct Stats {
    // In one-pass layouts a refused scan can end on a prefix.
    candidates: usize,
    domain_complete: bool,
    count_seeks: u64,
    fill_seeks: u64,
    edge_seeks: u64,
    order_seeks: u64,
    scc_bytes: u64,
    id_capacity: usize,
    rank_bytes: usize,
    stack_capacity: usize,
    fresh_bytes: u64,
    stack_bytes: u64,
    id_bytes: u64,
    id_peak_bytes: u64,
    output_bytes: u64,
    survey_seeks: u64,
    directed: u64,
    singleton: u64,
    active_peak: usize,
    depth_peak: usize,
    bucket_peak: usize,
    stack_full: bool,
}

impl Stats {
    // Peak private column, search and result storage. Input and storage
    // cursors have separate reservations in each phase.
    fn component_peak_bytes(&self) -> u64 {
        let output = self.fresh_bytes.saturating_add(self.output_bytes);
        self.id_peak_bytes
            .max(self.id_bytes.saturating_add(self.scc_bytes.max(output)))
    }
}

fn two_pass<'a, S: Snapshot + ?Sized>(
    scope: &Scope<'a, S>,
    links: &Links,
    layout: Layout,
    stats: &mut Stats,
) -> Option<PathBuffer<'a, TermId>> {
    let mut n = 0usize;
    domain(scope, links, &mut stats.count_seeks, |_| {
        n = n.checked_add(1)?;
        Some(())
    })?;
    stats.candidates = n;
    stats.scc_bytes = layout.scratch(n)?;
    if n == 0 {
        return Some(scope.list(size_of::<TermId>() as u64));
    }
    let id_bytes = size_of::<TermId>() as u64;
    if let Some(b) = scope.budget {
        b.check_fit(stats.scc_bytes.checked_add(n as u64 * id_bytes)?)
            .ok()?;
    }
    let mut ids = fill(scope, links, n, &mut stats.fill_seeks)?;
    {
        let mut arms = cursors(scope, links, Perm::Pso)?;
        let _scratch = scope
            .budget
            .map(|b| b.try_charge(stats.scc_bytes))
            .transpose()
            .ok()?;
        let mut seek = |node, from| adjacent(&mut arms.values, node, from, &mut stats.edge_seeks);
        let check = || scope.check();
        match layout {
            Layout::Packed => Search::packed(&mut ids.values, &mut seek, &check)?,
            Layout::Compact => compact(&mut ids.values, &mut seek, &check)?,
            _ => return None,
        }
    }
    Some(ids)
}

fn fill<'a, S: Snapshot + ?Sized>(
    scope: &Scope<'a, S>,
    links: &Links,
    n: usize,
    seeks: &mut u64,
) -> Option<PathBuffer<'a, TermId>> {
    let mut ids = scope.list(size_of::<TermId>() as u64);
    ids.stage_capacity(n)?;
    domain(scope, links, seeks, |id| {
        if ids.len() >= n {
            return None;
        }
        ids.values.push(id);
        Some(())
    })?;
    (ids.len() == n).then_some(ids)
}

fn evaluate<S: Snapshot + ?Sized>(
    scope: &Scope<'_, S>,
    links: &Links,
    layout: Layout,
    input: &Row,
    slot: usize,
    spare: usize,
    stats: &mut Stats,
) -> Option<Vec<Row>> {
    scope.check();
    // expand_path already holds one full row including its outer header.
    // Account for any spare capacity in both input allocations.
    let spare = spare
        .checked_mul(size_of::<Row>())?
        .checked_add((input.capacity() - input.len()).checked_mul(size_of::<TermId>())?)?;
    let _input = scope
        .budget
        .map(|b| b.try_charge(spare as u64))
        .transpose()
        .ok()?;
    let mut ids = match layout {
        Layout::Sparse | Layout::Span | Layout::Route | Layout::Survey => {
            let mut live = match layout {
                Layout::Span | Layout::Sparse => {
                    membership::compressed::<false, _>(scope, links, layout, stats)?
                }
                _ => membership::compressed::<true, _>(scope, links, layout, stats)?,
            };
            scope.check();
            return materialize(scope, links, &mut live, input, slot, stats);
        }
        Layout::Packed | Layout::Compact => two_pass(scope, links, layout, stats)?,
        Layout::Single | Layout::Adaptive | Layout::Plain | Layout::Bits => {
            adaptive::search(scope, links, layout, stats)?
        }
    };
    scope.check();
    // Search scratch has been released. The entire ID capacity remains
    // charged until the last output slot has been written.
    materialize(scope, links, ids.values.as_mut_slice(), input, slot, stats)
}

fn forward(p: &P) -> bool {
    match p {
        P::Link(_) => true,
        P::Alt(a, b) => forward(a) && forward(b),
        _ => false,
    }
}

/// Admission is deliberately narrow. Any refusal discards the entire
/// private stage before ordinary evaluation starts on the original row.
pub(in crate::path) fn rows<S: Snapshot + ?Sized>(
    scope: &Scope<'_, S>,
    step: &P,
    input: &Row,
    slot: usize,
    spare: usize,
) -> Option<Vec<Row>> {
    let layout = Layout::selected()?;
    if !forward(step) || input.iter().any(|&id| id != UNBOUND) {
        return None;
    }
    let links = Links::compile(step, false)?;
    let mut stats = Stats::default();
    let trace = plan_trace::enabled().then(|| plan_trace::Trace::new(&[], 1));
    let answer = evaluate(scope, &links, layout, input, slot, spare, &mut stats);
    scope.check();
    let status = if answer.is_some() {
        "accepted"
    } else {
        "declined"
    };
    let strategy = layout.label();
    plan_trace::physical(|| format!("physical path-union mode={strategy} status={status}"));
    if std::env::var("TL_PATH_UNION_TRACE").as_deref() == Ok("1") {
        let mut extra = match layout {
            Layout::Single | Layout::Adaptive => format!(
                " id_capacity={} rank_bytes={} stack_capacity={} domain_complete={}",
                stats.id_capacity,
                stats.rank_bytes,
                stats.stack_capacity,
                u8::from(stats.domain_complete)
            ),
            Layout::Plain | Layout::Bits => format!(
                " id_capacity={} fresh_bytes={} stack_bytes={} domain_complete={}",
                stats.id_capacity,
                stats.fresh_bytes,
                stats.stack_bytes,
                u8::from(stats.domain_complete)
            ),
            Layout::Sparse | Layout::Span | Layout::Route | Layout::Survey => format!(
                " id_bytes={} id_peak_bytes={} fresh_bytes={} stack_bytes={} output_bytes={} component_peak_bytes={} domain_complete={}",
                stats.id_bytes,
                stats.id_peak_bytes,
                stats.fresh_bytes,
                stats.stack_bytes,
                stats.output_bytes,
                stats.component_peak_bytes(),
                u8::from(stats.domain_complete)
            ),
            _ => String::new(),
        };
        if matches!(layout, Layout::Route | Layout::Survey) {
            extra.push_str(&format!(
                " survey_seeks={} singleton={} directed={}",
                stats.survey_seeks, stats.singleton, stats.directed
            ));
        }
        if layout == Layout::Sparse {
            extra.push_str(&format!(
                " active_peak={} depth_peak={} bucket_peak={} stack_full={}",
                stats.active_peak,
                stats.depth_peak,
                stats.bucket_peak,
                u8::from(stats.stack_full)
            ));
        }
        eprintln!(
            "DIAGONAL342 mode={strategy} status={status} arms={} candidates={} scc_bytes={} count_seeks={} fill_seeks={} edge_seeks={} order_seeks={} rows={}{extra}",
            links.arms().len(),
            stats.candidates,
            stats.scc_bytes,
            stats.count_seeks,
            stats.fill_seeks,
            stats.edge_seeks,
            stats.order_seeks,
            answer.as_ref().map_or(0, Vec::len)
        );
    }
    let result = answer?;
    if let Some(t) = trace {
        t.finish("path-union", result.len())
    }
    Some(result)
}

#[cfg(test)]
mod tests;
