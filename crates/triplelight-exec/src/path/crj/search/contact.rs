//! Weighted, positive-length products. A matching opens the entire
//! smaller shore. Immutable first arrivals can then certify every live
//! pair using only a histogram and two representative columns.
//!
//! On an inconclusive certificate the same cursors continue. A successful
//! unmatched probe has already paid for the anchor's first discovery of
//! that row, so that discovery cannot fund a second row event.
mod exceptions;
mod frontier;
mod history;
mod ledger;
mod reclaim;
mod rent;
mod retire;
mod saturation;
mod window;

use super::{END, Meter, Pair, Proof, Searches, Side, Space, TermId, UNBOUND};
use crate::id_hash::IdMap;
use std::fmt::Write;

#[derive(Clone, Copy, PartialEq, Eq)]
pub(in crate::path::crj) enum Plan {
    Sample,
    Live,
    Groups,
    Retire,
    Forecast,
    Rent,
    Paid,
    Replay,
    Full,
    Restore,
    Sorted,
    Window,
    Compact,
    Reclaim,
    Stream,
    Trim,
    Robin,
    Saturate,
    Points,
    Labels,
    Mixed,
    Park,
    Thread,
    Wide,
    Twin,
    Recover,
    Frontier,
    Pivot,
    Double,
    Prefix,
    Universal,
    Dense,
    Runs,
    Bits,
    Cache,
    Branch,
    Fold,
    Switch,
}

impl Plan {
    fn parking(self) -> bool {
        matches!(self, Self::Park | Self::Thread | Self::Wide | Self::Twin)
    }

    fn grouped_suffix(self) -> bool {
        matches!(self, Self::Points | Self::Labels | Self::Mixed) || self.parking()
    }

    fn suffix(self) -> bool {
        self == Self::Saturate || self.grouped_suffix()
    }

    fn streamed(self) -> bool {
        matches!(self, Self::Stream | Self::Trim | Self::Robin) || self.suffix()
    }

    fn collects(self) -> bool {
        matches!(self, Self::Reclaim | Self::Trim | Self::Robin) || self.suffix()
    }

    fn windowed(self) -> bool {
        self.streamed() || matches!(self, Self::Window | Self::Compact | Self::Reclaim | Self::Recover)
    }

    fn linked(self) -> bool {
        self.windowed() || matches!(self, Self::Retire | Self::Sorted)
    }

    fn deferred(self) -> bool {
        matches!(self, Self::Replay | Self::Restore | Self::Recover)
    }

    fn adaptive(self) -> bool {
        self.deferred() || matches!(self, Self::Forecast | Self::Rent)
    }

    fn masked(self) -> bool {
        matches!(
            self,
            Self::Cache | Self::Branch | Self::Fold | Self::Switch | Self::Paid | Self::Full
        )
    }

    fn packed(self) -> bool {
        self == Self::Bits || self.masked()
    }

    fn ranked(self) -> bool {
        self.packed()
            || matches!(
                self,
                Self::Prefix | Self::Universal | Self::Dense | Self::Runs
            )
    }

    fn dynamic(self) -> bool {
        self.ranked() || matches!(self, Self::Frontier | Self::Pivot | Self::Double)
    }

    fn name(self) -> &'static str {
        match self {
            Self::Sample => "sample",
            Self::Live => "live",
            Self::Groups => "groups",
            Self::Retire => "retire",
            Self::Forecast => "forecast",
            Self::Rent => "rent",
            Self::Paid => "paid",
            Self::Replay => "replay",
            Self::Full => "full",
            Self::Restore => "restore",
            Self::Sorted => "sorted",
            Self::Window => "window",
            Self::Compact => "compact",
            Self::Reclaim => "reclaim",
            Self::Stream => "stream",
            Self::Trim => "trim",
            Self::Robin => "robin",
            Self::Saturate => "saturate",
            Self::Points => "points",
            Self::Labels => "labels",
            Self::Mixed => "mixed",
            Self::Park => "park",
            Self::Thread => "thread",
            Self::Wide => "wide",
            Self::Twin => "twin",
            Self::Recover => "recover",
            Self::Frontier => "frontier",
            Self::Pivot => "pivot",
            Self::Double => "double",
            Self::Prefix => "prefix",
            Self::Universal => "universal",
            Self::Dense => "dense",
            Self::Runs => "runs",
            Self::Bits => "bits",
            Self::Cache => "cache",
            Self::Branch => "branch",
            Self::Fold => "fold",
            Self::Switch => "switch",
        }
    }
}

enum Anchor {
    Open,
    Hit,
    Exhausted,
}

/// A nonempty reverse cursor may later exhaust after a failed probe.
/// Each removed cursor costs one unlink, and each other skipped cursor
/// contains a distinct prior discovery of the row currently being probed.
#[derive(Default)]
struct Candidates {
    next: Vec<usize>,
    visits: u64,
    retired: usize,
}

impl Candidates {
    fn prepare(&mut self, n: usize) -> Option<()> {
        self.next.try_reserve_exact(n + 1).ok()?;
        self.next.extend(1..=n);
        self.next.push(0); // sentinel also holds the list head
        Some(())
    }

    fn choose(
        &mut self,
        space: &Space<'_>,
        inspect: impl Fn(usize) -> Option<Anchor>,
    ) -> Option<Option<usize>> {
        let end = self.next.len() - 1;
        let mut previous = end;
        while self.next[previous] != end {
            if self.visits.is_multiple_of(4096) {
                space.check()
            }
            let i = self.next[previous];
            self.visits += 1;
            match inspect(i)? {
                Anchor::Open => return Some(Some(i)),
                Anchor::Hit => previous = i,
                Anchor::Exhausted => {
                    self.next[previous] = self.next[i];
                    self.retired += 1;
                }
            }
        }
        Some(None)
    }

    fn work(&self) -> [u64; 2] {
        [self.visits, self.retired as u64]
    }
}

/// Borrow the producer's index. No sortedness assumption is needed beyond
/// its guarantee that every key occurs exactly once with positive mass.
#[derive(Clone, Copy)]
pub(in crate::path::crj) struct Shore<'a> {
    keys: &'a [TermId],
    mass: &'a [u64],
    rank: &'a IdMap<usize>,
}

impl<'a> Shore<'a> {
    pub(in crate::path::crj) fn new(
        keys: &'a [TermId],
        mass: &'a [u64],
        rank: &'a IdMap<usize>,
    ) -> Self {
        Self { keys, mass, rank }
    }

    fn len(self) -> usize {
        self.keys.len()
    }

    fn entries(self) -> impl ExactSizeIterator<Item = (usize, TermId)> + 'a {
        self.keys.iter().copied().enumerate()
    }

    fn key(self, i: usize) -> TermId {
        self.keys[i]
    }
    fn weight(self, i: usize) -> u64 {
        self.mass[i]
    }
    fn contribution(self, i: usize, other: u64) -> Option<u64> {
        self.mass[i].checked_mul(other)
    }

    /// A nonempty input without a hash directory is a validated
    /// increasing weighted sequence. Flat inputs build the directory.
    fn position(&self, key: TermId) -> Option<usize> {
        if self.rank.is_empty() {
            self.keys.binary_search(&key).ok()
        } else {
            self.rank.get(&key).copied()
        }
    }
}

/// The product caps both axes together at 2^24 IDs. The label order
/// and frequency therefore fit in the previous eight-byte value slot.
struct Frequency {
    ordinal: u32,
    count: u32,
}

#[derive(Default)]
struct Groups {
    first: Vec<TermId>,
    frequency: IdMap<Frequency>,
    representatives: [Option<usize>; 2],
    live: usize,
    weight: u64,
}

impl Groups {
    fn prepare(&mut self, n: usize) -> Option<()> {
        self.first.try_reserve_exact(n).ok()?;
        self.frequency.try_reserve(n).ok()
    }

    fn add(&mut self, first: Option<TermId>, weight: u64) -> Option<()> {
        let i = self.first.len();
        self.first.push(first.unwrap_or(UNBOUND));
        if let Some(v) = first {
            let index = self.frequency.len();
            let label = self.frequency.entry(v).or_insert(Frequency {
                ordinal: index as u32,
                count: 0,
            });
            if label.count == 0 && index < 2 {
                self.representatives[index] = Some(i);
            }
            label.count += 1;
            self.live += 1;
            self.weight = self.weight.checked_add(weight)?;
        }
        Some(())
    }

    /// With +, only the row ID can disqualify an entire group. Thus
    /// these two representatives choose exactly the same first eligible
    /// anchor as scanning all live columns in factor order.
    fn anchor(&self, row: TermId) -> Option<usize> {
        self.representatives
            .into_iter()
            .flatten()
            .find(|&i| self.first[i] != row)
    }

    /// Partition the union r[t] = s, r[t] = f[s] and t = f[s].
    /// A self-loop at the source collapses the first two buckets.
    /// The singleton contributes only if live and outside both.
    fn incidence(&self, s: TermId, first: Option<TermId>, columns: Shore<'_>) -> [usize; 3] {
        let count = |id| self.frequency.get(&id).map_or(0, |v| v.count as usize);
        let direct = count(s);
        let Some(f) = first else {
            return [direct, 0, 0];
        };
        let meet = if f == s { 0 } else { count(f) };
        let single = columns.position(f).is_some_and(|i| {
            let r = self.first[i];
            r != UNBOUND && r != s && r != f
        });
        [direct, meet, usize::from(single)]
    }

    fn cardinalities(&self) -> [usize; 2] {
        [self.frequency.len(), self.live]
    }

    fn covered(&self, incidence: [usize; 3]) -> bool {
        incidence.iter().sum::<usize>() == self.live
    }

    fn exceptions(
        self,
        weights: Shore<'_>,
        active_rows: Option<usize>,
        space: &mut Space<'_>,
    ) -> Option<Option<(exceptions::Index, u64)>> {
        let labels = self.frequency.len();
        let (layout, extra) = if let Some(rows) = active_rows {
            (
                exceptions::Layout::linked(self.first.len(), labels),
                retire::extra(rows, labels),
            )
        } else {
            (exceptions::Layout::choose(&self.first, labels, space), 0)
        };
        let bytes = layout.charge() + extra;
        // prepare reserved one first ID and at least one directory
        // slot per column. Reuse only that payload, never spare capacity,
        // hashing metadata, prepaid commitments or the retained searches.
        let retired = self.payload();
        space.exchange(self, retired, bytes, |old, space| {
            let index = layout.build(
                &old.first,
                weights,
                |v| old.frequency.get(&v).map(|entry| entry.ordinal as usize),
                space,
            )?;
            Some((index, bytes))
        })
    }

    fn payload(&self) -> u64 {
        let per = size_of::<TermId>() + size_of::<(TermId, Frequency)>();
        (self.first.len() * per) as u64
    }

    fn scalar(&self, weight: u64) -> Option<u64> {
        self.weight.checked_mul(weight)
    }
}

#[derive(Default)]
struct Trial {
    matched: usize,
    probes: usize,
    reserved: usize,
    redeemed: usize,
    included: usize,
    skipped: usize,
    incidence: [u64; 3],
    unopened: usize,
    reverse_pairs: u64,
    candidate_work: [u64; 2],
    index_bytes: u64,
    index_declined: bool,
    retired: retire::Totals,
    guard: rent::Decision,
    history: history::Ledger,
    window: window::Frozen,
    reclamation: reclaim::Garbage,
    suffix: saturation::Suffix,
    frontier: frontier::Stats,
    prelude: Option<[u64; 2]>,
    prelude_ns: u128,
}

impl Trial {
    fn report(
        &self,
        meter: &mut Meter,
        plan: Plan,
        reverse: bool,
        cardinalities: [usize; 2],
        result: Option<[u64; 3]>,
    ) {
        let [events, edges] = self.prelude.unwrap_or_else(|| meter.contact_work());
        let roles = self.window.roles(self.matched, self.probes, reverse);
        meter.contact_report(roles,|s| {
            let status = match result {
                None => "refused",
                Some([_, _, 0]) => "certified",
                Some(_) => "meeting",
            };
            let bulk = result.map_or(0, |out| out[1]);
            let [direct, meet, single] = self.incidence;
            let [buckets, live] = cardinalities;
            let [visits, retired] = self.candidate_work;
            let adaptive=plan.adaptive();
            if plan.deferred() {
                self.history.record(s);
            }
            if adaptive {
                self.guard.record(s);
            }
            if plan.dynamic() || self.guard.ranked() {
                self.frontier.record(s);
            }
            if plan.windowed() {self.window.record(s);}
            if plan.collects() {self.reclamation.record(s, plan == Plan::Robin);}
            if plan.suffix() {self.suffix.record(s, plan);}
            if plan.linked() || adaptive || plan.dynamic() {
                self.retired.record(s);
            }
            write!(s, r#","contact_index_bytes":{},"contact_index_declined":{}"#, self.index_bytes, self.index_declined).unwrap();
            write!(s, r#","contact_policy":"{}","contact_visits":{visits},"contact_retired":{retired},"contact_unopened":{},"contact_reverse_pairs":{}"#, plan.name(), self.unopened, self.reverse_pairs).unwrap();
            write!(s, r#","contact":"{status}","contact_transposed":{reverse},"contact_events":{events},"contact_edges":{edges},"contact_ns":{}"#, self.prelude_ns).unwrap();
            write!(s, r#","contact_matched":{},"contact_probes":{},"contact_reserved":{},"contact_redeemed":{}"#,
                   self.matched, self.probes, self.reserved, self.redeemed).unwrap();
            write!(s, r#","contact_groups":{},"contact_live_columns":{},"contact_included":{},"contact_skipped":{}"#,
                   buckets, live, self.included, self.skipped).unwrap();
            write!(s, r#","contact_direct":{direct},"contact_meet":{meet},"contact_single":{single},"contact_bulk":{bulk}"#).unwrap();
        });
    }
}

/// Stable handle to a retained private traversal. The order uses
/// these handles only to ask for proofs. It never owns a search.
#[derive(Clone, Copy)]
struct Role {
    reverse: bool,
    id: u32,
}

impl Side<'_> {
    fn tape_checkpoint(&self, id: u32) -> u32 {
        self.roots.get(id).tail
    }
    fn tape_usage(&self) -> (u32, u64) {
        self.seen.checkpoint()
    }
    fn after_checkpoint(&self, id: u32, mark: u32) -> Option<(u32, TermId)> {
        let index = if mark == END {
            self.roots.get(id).first
        } else {
            self.seen.get(mark).next
        };
        if index == END {
            return None;
        }
        let node = self.seen.get(index);
        debug_assert_eq!(node.origin, id);
        Some((index, node.value))
    }
    fn arrival_ordinal(&self, root: u32, vertex: TermId) -> Option<u32> {
        self.seen.find((root, vertex))
    }
    fn reaches_root(&self, root: u32, target: &Self, other: u32) -> bool {
        self.has(root, target.roots.get(other).root)
    }
}

impl Searches<'_> {
    /// Retain both discovery marks and estimate the room for one
    /// additional distinct discovery on each side of the next pivot.
    fn checkpoint(&self, row: Role, column: Role) -> ([u32; 2], u64) {
        let marks = [row, column].map(|role| self.side(role.reverse).tape_checkpoint(role.id));
        (marks, self.contact_growth())
    }
    fn after(&self, role: Role, mark: u32) -> Option<(u32, TermId)> {
        self.side(role.reverse).after_checkpoint(role.id, mark)
    }
    fn depth(&self, reverse: bool) -> u32 {
        self.side(reverse).tape_usage().0
    }

    fn contact_growth(&self) -> u64 {
        self.forward.tape_usage().1 + self.reverse.tape_usage().1
    }

    /// Ordinals are one based and global to a shore. The same
    /// traversal contributes a strictly increasing subsequence.
    fn chronology<'a>(
        &'a self,
        role: Role,
        space: &'a Space<'_>,
    ) -> impl Iterator<Item = (u32, TermId)> + 'a {
        self.side(role.reverse)
            .arrivals(Some(role.id), None, space)
            .map(|(i, v)| (i.get(), v))
    }

    fn deep(&self, (row, first): (Role, TermId), (column, last): (Role, TermId)) -> bool {
        !self.connected(row, column)
            && self.arrived(row, last).is_none()
            && self.arrived(column, first).is_none()
    }

    fn reverse_witness(&self, row: Role, column: Role, space: &Space<'_>) -> Option<TermId> {
        self.side(column.reverse)
            .arrivals(Some(column.id), None, space)
            .map(|(_, v)| v)
            .filter(|&v| self.arrived(row, v).is_some())
            .min()
    }
    fn retained(&self, reverse: bool, key: TermId) -> Option<Role> {
        Some(Role {
            reverse,
            id: self.side(reverse).lookup(key)?,
        })
    }
    fn arrived(&self, role: Role, value: TermId) -> Option<u32> {
        self.side(role.reverse).arrival_ordinal(role.id, value)
    }
    fn finished(&self, role: Role) -> bool {
        self.side(role.reverse).exhausted(role.id)
    }
    fn connected(&self, a: Role, b: Role) -> bool {
        let f = self.side(a.reverse);
        let r = self.side(b.reverse);
        f.reaches_root(a.id, r, b.id) || r.reaches_root(b.id, f, a.id)
    }
    fn first_witness(&self, a: Role, b: Role, space: &Space<'_>) -> Option<TermId> {
        self.side(a.reverse)
            .arrivals(Some(a.id), None, space)
            .map(|(_, v)| v)
            .find(|&v| self.arrived(b, v).is_some())
    }
}

#[derive(Clone, Copy)]
struct Pivot {
    pair: Pair,
    roots: (u32, u32),
    reverse: bool,
}

/// A pivot owns the orientation, cursor ordinals and logical demand
/// for one round. Only the search engine reads cursor internals or
/// chooses between a retained intersection and a delta test.
impl Searches<'_> {
    fn contact_pivot(&mut self, pair: Pair, reverse: bool, space: &mut Space<'_>) -> Option<Pivot> {
        let f = self.forward.open(pair.0, false, space)?;
        let r = self.reverse.open(pair.1, false, space)?;
        Some(Pivot {
            pair,
            roots: (f, r),
            reverse,
        })
    }

    fn contact_step(
        &mut self,
        pivot: Pivot,
        column: Option<&mut reclaim::Garbage>,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<Option<TermId>> {
        let reverse = pivot.reverse ^ column.is_some();
        let (side, id) = if reverse {
            (&mut self.reverse, pivot.roots.1)
        } else {
            (&mut self.forward, pivot.roots.0)
        };
        if let Some(column) = column {
            return column.step(side, id, self.p?, pivot.pair, reverse, meter, space);
        }
        side.step(id, self.p?, pivot.pair, reverse, meter, space)
    }

    fn contact_proof(
        &self,
        pivot: Pivot,
        recent: Option<[Option<TermId>; 2]>,
        space: &Space<'_>,
    ) -> Option<Proof> {
        let changed = recent.map(|[row, anchor]| {
            if pivot.reverse {
                [anchor, row]
            } else {
                [row, anchor]
            }
        });
        if let Some(proof) = self.known(pivot.pair, pivot.roots, changed, &mut None, space) {
            return Some(proof);
        }
        let (f, r) = pivot.roots;
        let met = if let Some([x, y]) = changed {
            x.is_some_and(|v| self.reverse.has(r, v)) || y.is_some_and(|v| self.forward.has(f, v))
        } else {
            self.forward.intersects(f, &self.reverse, r, space)
        };
        met.then_some(Proof::Meet)
    }

    fn anchor_state(&self, reverse: bool, root: TermId, goal: TermId) -> Option<Anchor> {
        let side = self.side(!reverse);
        let id = side.lookup(root)?;
        Some(if side.exhausted(id) {
            Anchor::Exhausted
        } else if side.has(id, goal) {
            Anchor::Hit
        } else {
            Anchor::Open
        })
    }

    /// Outer None means unopened. Some(None) is a negative from an
    /// empty list. A real self-loop is a valid positive first arrival.
    fn first_contact(
        &self,
        root: TermId,
        reverse: bool,
        space: &Space<'_>,
    ) -> Option<Option<TermId>> {
        let side = self.side(reverse);
        let id = side.lookup(root)?;
        Some(side.arrivals(Some(id), None, space).next().map(|(_, v)| v))
    }
}

pub(in crate::path::crj) struct Product<'a> {
    plan: Plan,
    rows: Shore<'a>,
    columns: Shore<'a>,
    reverse: bool,
    groups: Groups,
    prepaid: Vec<u32>,
    candidates: Candidates,
    trial: Trial,
}

impl<'a> Product<'a> {
    fn orient(plan: Plan, [left, right]: [Shore<'a>; 2]) -> Self {
        let reverse = left.len() < right.len();
        let (rows, columns) = if reverse {
            (right, left)
        } else {
            (left, right)
        };
        Self {
            plan,
            rows,
            columns,
            reverse,
            groups: Groups::default(),
            prepaid: Vec::new(),
            candidates: Candidates::default(),
            trial: Trial::default(),
        }
    }

    /// Keep all trace labels in physical post-sweep order, even when
    /// it is the reverse shore that supplies the unmatched rows.
    fn pair(&self, i: usize, j: usize) -> Pair {
        let row = self.rows.key(i);
        let column = self.columns.key(j);
        if self.reverse {
            (column, row)
        } else {
            (row, column)
        }
    }

    fn redeem(&mut self, j: usize, arrival: Option<TermId>) -> bool {
        if self.trial.reserved == self.trial.redeemed {
            return false;
        }
        let Some(i) = arrival.and_then(|v| self.rows.position(v)) else {
            return false;
        };
        let credit = &mut self.prepaid[i];
        if *credit != j as u32 {
            return false;
        }
        *credit = END;
        self.trial.redeemed += 1;
        true
    }

    /// Matched roles are always opened. The spare prepaid tag records
    /// extra rows skipped by the streamed opening, independently of
    /// whether a probe's first answer was a neighbor or an empty end.
    fn staged_key(&self, i: usize, s: TermId) -> Option<TermId> {
        let n = self.columns.len();
        if self.plan.streamed() && i >= n && self.prepaid.get(i).is_none_or(|&v| v as usize == n) {
            return None;
        }
        Some(s)
    }

    fn open(
        &mut self,
        walks: &mut Searches<'_>,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<()> {
        let n = self.columns.len();
        self.groups.prepare(n)?;
        if self.plan.streamed() {
            if n >= END as usize {
                return None;
            }
            self.trial.window.reserve_opening(self.rows.len(), space);
        }
        for i in 0..n {
            let pivot = walks.contact_pivot(self.pair(i, i), self.reverse, space)?;
            meter.round(space);
            walks.contact_step(pivot, None, meter, space)?;
            let first = walks.contact_step(pivot, Some(&mut self.trial.reclamation), meter, space)?;
            self.groups.add(first, self.columns.weight(i))?;
            self.trial.matched += 1;
            if self.plan.streamed() {
                self.trial.window.suspend(i, self.rows.key(i), self.reverse, walks, space)?;
            }
        }
        if n == self.rows.len() || self.groups.cardinalities()[1] == 0 {
            return Some(());
        }
        self.prepaid.try_reserve_exact(self.rows.len()).ok()?;
        // Column indices are below n. For a longer row shore, n is
        // itself below END. During streamed opening use that spare tag
        // to distinguish a skipped extra from a paid empty row.
        let vacant = if self.plan.streamed() { n as u32 } else { END };
        self.prepaid.resize(self.rows.len(), vacant);
        if self.plan != Plan::Sample {
            self.candidates.prepare(n)?;
        }
        for i in n..self.rows.len() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let s = self.rows.key(i);
            let inspect = |j: usize| walks.anchor_state(self.reverse, self.columns.key(j), s);
            let j = if self.plan == Plan::Sample {
                let Some(j) = self.groups.anchor(s) else {
                    continue;
                };
                // A previous failed probe may have advanced one column.
                // Knowing that cell alone cannot certify the entire row.
                if !matches!(inspect(j)?, Anchor::Open) {
                    self.trial.skipped += 1;
                    continue;
                }
                j
            } else {
                let Some(j) = self.candidates.choose(space, inspect)? else {
                    continue;
                };
                j
            };
            let pivot = walks.contact_pivot(self.pair(i, j), self.reverse, space)?;
            meter.round(space);
            let row = walks.contact_step(pivot, None, meter, space)?;
            self.trial.probes += 1;
            if self.plan.streamed() {
                self.prepaid[i] = END;
            }
            if walks
                .contact_proof(pivot, Some([row, None]), space)
                .is_some_and(Proof::yes)
            {
                self.prepaid[i] = j as u32;
                self.trial.reserved += 1;
            } else {
                // Even an empty row must buy a fresh partner. The final
                // end marker is never prepaid, so this loop terminates.
                loop {
                    let x = walks.contact_step(pivot, Some(&mut self.trial.reclamation), meter, space)?;
                    if !self.redeem(j, x) {
                        break;
                    }
                    meter.round(space);
                }
            }
            if self.plan.streamed() {
                self.trial.window.suspend(i, self.rows.key(i), self.reverse, walks, space)?;
            }
        }
        Some(())
    }

    /// Every unopened live-plan row has a reverse proof for every
    /// column. Count its positives by visiting the distinct arrivals
    /// once, including arrivals from now-exhausted reverse searches.
    fn reverse_count(&mut self, walks: &Searches<'_>, space: &Space<'_>) -> Option<u64> {
        if self.trial.unopened == 0 {
            return Some(0);
        }
        let mut weight = 0u64;
        for (j, column) in self.columns.entries() {
            if j.is_multiple_of(4096) {
                space.check()
            }
            for s in walks.arrivals(Some(column), !self.reverse, space) {
                let Some(i) = self.rows.position(s) else {
                    continue;
                };
                if self.trial.window.opening(i, self.staged_key(i, s), self.reverse, walks, space).is_none() {
                    weight = weight
                        .checked_add(self.rows.weight(i).checked_mul(self.columns.weight(j))?)?;
                    self.trial.reverse_pairs += 1;
                }
            }
        }
        Some(weight)
    }

    /// First arrivals remain valid even when a column advanced during
    /// the unmatched probes. Sampled unopened rows require direct first
    /// hits. Live-plan unopened rows have independent reverse proofs.
    fn certificate(&mut self, walks: &Searches<'_>, space: &Space<'_>) -> Option<u64> {
        let mut weight = 0u64;
        let mut complete = true;
        for (i, s) in self.rows.entries() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let first = match self.trial.window.opening(i, self.staged_key(i, s), self.reverse, walks, space) {
                Some(None) => continue,
                None if self.plan != Plan::Sample => {
                    self.trial.skipped += 1;
                    self.trial.unopened += 1;
                    continue;
                }
                contact => contact.flatten(),
            };
            let incidence = self.groups.incidence(s, first, self.columns);
            if !self.groups.covered(incidence) {
                if self.plan == Plan::Forecast {
                    self.trial
                        .guard
                        .exposure(self.groups.live - incidence.iter().sum::<usize>());
                }
                complete = false;
                continue;
            }
            for (total, count) in self.trial.incidence.iter_mut().zip(incidence) {
                *total += count as u64;
            }
            self.trial.included += 1;
            weight = weight.checked_add(self.rows.weight(i))?;
        }
        self.groups
            .scalar(complete.then_some(weight)?)?
            .checked_add(self.reverse_count(walks, space)?)
    }

    fn decide(
        &mut self,
        walks: &mut Searches<'_>,
        pivot: Pivot,
        column: usize,
        meter: &mut Meter,
        space: &mut Space<'_>,
        mut protect: impl FnMut(&Searches<'_>, u64, &mut frontier::Stats, &mut Space<'_>),
    ) -> Option<Proof> {
        let mut recent = None;
        loop {
            if let Some(proof) = walks.contact_proof(pivot, recent, space) {
                return Some(proof);
            }
            protect(
                walks,
                meter.contact_work()[0],
                &mut self.trial.frontier,
                space,
            );
            if self.trial.history.tracking()
                && !self
                    .trial
                    .history
                    .protect(walks, meter.contact_work()[0], space)
            {
                self.trial.guard.request(0);
            }
            meter.round(space);
            let anchor = walks.contact_step(pivot, Some(&mut self.trial.reclamation), meter, space)?;
            let row = if self.redeem(column, anchor) {
                None
            } else {
                walks.contact_step(pivot, None, meter, space)?
            };
            recent = Some([row, anchor]);
        }
    }

    fn visit(
        &mut self,
        walks: &mut Searches<'_>,
        i: usize,
        j: usize,
        calls: &mut usize,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<u64> {
        self.visit_with(walks, (i, j), calls, meter, space, |_, _, _, _| {})
    }

    fn visit_with(
        &mut self,
        walks: &mut Searches<'_>,
        (i, j): (usize, usize),
        calls: &mut usize,
        meter: &mut Meter,
        space: &mut Space<'_>,
        protect: impl FnMut(&Searches<'_>, u64, &mut frontier::Stats, &mut Space<'_>),
    ) -> Option<u64> {
        if calls.is_multiple_of(4096) {
            space.check()
        }
        let pivot = walks.contact_pivot(self.pair(i, j), self.reverse, space)?;
        meter.demand(pivot.pair);
        let proof = self.decide(walks, pivot, j, meter, space, protect)?;
        meter.decide(pivot.pair, proof, space)?;
        *calls += 1;
        Some(if proof.yes() {
            self.columns.weight(j)
        } else {
            0
        })
    }

    /// Credit the two first-contact buckets and at most one singleton
    /// per opened row. Other visits are exceptions to the immutable
    /// first-contact test, even when later progress has settled them.
    fn grouped(
        &mut self,
        index: exceptions::Index,
        walks: &mut Searches<'_>,
        calls: &mut usize,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<u64> {
        let (rows, columns) = (self.rows, self.columns);
        let mut sum = self.reverse_count(walks, space)?;
        for (i, s) in rows.entries() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let Some(Some(first)) = walks.first_contact(s, self.reverse, space) else {
                continue;
            };
            let mass = index.row(s, first, |j| {
                if columns.key(j) == first {
                    return Some(columns.weight(j));
                }
                self.visit(walks, i, j, calls, meter, space)
            })?;
            sum = sum.checked_add(rows.contribution(i, mass)?)?;
        }
        Some(sum)
    }

    /// Only the coordinator selects a new representation. A denied
    /// upgrade resumes the same linked roster from the same credit cut.
    fn retire(
        &mut self,
        index: exceptions::Index,
        walks: &mut Searches<'_>,
        calls: &mut usize,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<u64> {
        let mut active = index.activate(space)?;
        if let Some((policy, _)) = self.trial.guard.recall()
            && !self
                .trial
                .history
                .prepare(policy, self.columns.len(), self.reverse, space)
        {
            self.trial.guard.request(0);
        }
        let mut progress = self.account(walks, space)?;
        if self.plan.windowed() {
            self.trial
                .window
                .freeze(self.rows, self.reverse, walks, space)?;
        }
        loop {
            match self.linked(&mut active, progress, walks, calls, meter, space)? {
                retire::Linked::Complete(sum) => return Some(sum),
                retire::Linked::Boundary {
                    live,
                    progress: cut,
                } => match self.upgrade(active, live, walks, space)? {
                    Ok(order) => {
                        return self.finish_frontier(order, cut, walks, calls, meter, space);
                    }
                    Err(links) => {
                        active = links;
                        progress = cut;
                    }
                },
            }
        }
    }

    /// An optional index competes with retained traversals for memory.
    /// A denied charge continues directly with streaming decisions. Both
    /// paths retain the same cursor prefixes and outstanding reservations.
    fn resume(
        &mut self,
        walks: &mut Searches<'_>,
        calls: &mut usize,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<u64> {
        if self.plan.dynamic() {
            if let Some(order) = self.frontier_index(walks, space)? {
                return self.frontier_count(order, walks, calls, meter, space);
            }
            self.trial.index_declined = true;
        }
        if self.plan == Plan::Groups || self.plan.linked() {
            let active = self.plan.linked().then_some(self.rows.len());
            let labels = std::mem::take(&mut self.groups);
            if let Some((index, bytes)) = labels.exceptions(self.columns, active, space)? {
                self.trial.index_bytes = bytes;
                if active.is_some() {
                    return self.retire(index, walks, calls, meter, space);
                }
                return self.grouped(index, walks, calls, meter, space);
            }
            self.trial.index_declined = true;
        }
        let mut sum = 0u64;
        for i in 0..self.rows.len() {
            if self.plan.streamed() {
                let key = self.staged_key(i, self.rows.key(i));
                self.trial.window.resume_unindexed(i, key, self.reverse, walks, space)?;
            }
            for j in 0..self.columns.len() {
                let mass = self.visit(walks, i, j, calls, meter, space)?;
                sum = sum.checked_add(self.rows.contribution(i, mass)?)?;
            }
        }
        Some(sum)
    }
}

impl Product<'_> {
    pub(in crate::path::crj) fn count(
        plan: Plan,
        axes: [Shore<'_>; 2],
        walks: &mut Searches<'_>,
        calls: &mut usize,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<[u64; 3]> {
        let mut product = Product::orient(plan, axes);
        let start = meter.begin();
        if plan == Plan::Robin {
            product.trial.reclamation = walks.column_collector(!product.reverse, start.is_some());
        }
        let accepted = product
            .open(walks, meter, space)
            .map(|_| product.certificate(walks, space));
        let cardinalities = product.groups.cardinalities();
        product.trial.candidate_work = product.candidates.work();
        product.trial.prelude = Some(meter.contact_work());
        if let Some(t) = start {
            product.trial.prelude_ns = t.elapsed().as_nanos()
        }
        let result = accepted.and_then(|count| match count {
            Some(total) => {
                let bulk = product.rows.len() as u64 * product.columns.len() as u64;
                Some([total, bulk, 0])
            }
            None => {
                if plan.adaptive() {
                    product.plan = product.trial.guard.start(
                        plan,
                        product.rows.len(),
                        product.columns.len(),
                        cardinalities[1],
                        meter.contact_work()[0],
                    );
                }
                let total = product.resume(walks, calls, meter, space)?;
                let cells = product.rows.len() as u64 * product.columns.len() as u64;
                Some([total, cells.checked_sub(*calls as u64)?, *calls as u64])
            }
        });
        if plan == Plan::Robin {
            walks.finish_columns(!product.reverse, &mut product.trial.reclamation, space);
        }
        product
            .trial
            .report(meter, plan, product.reverse, cardinalities, result);
        result
    }
}
