//! Views v2 range-sum operator: a grouped bag `COUNT` over a BGP, restricted by a range FILTER on one variable `R`,
//! answered from a declared view that stores the bag count of the BGP by exact `(R_id, X_id)`.
//!
//! # Why the answer is exact
//!
//! Every BGP solution binds `R` once. Grouping the same bag first by `(R, X)` and then by `X` keeps its multiplicity,
//! so summing the view's counts over the `R_id`s that pass the FILTER equals the base grouped count. The ID interval
//! from `Ctx::interval_proof` is only a superset (another datatype whose text sorts between the bounds lies inside
//! it), so the whole original FILTER is evaluated once per distinct `R_id` run through the base plan's `ebv`, and a run
//! whose FILTER is false or an error is skipped. All solutions in one run share their FILTER result. A key whose sum
//! is zero (every run skipped) is not emitted, as the base GROUP BY emits no empty group.
//!
//! Nothing is emitted before the whole interval has been read: a read error after any valid block drops the partial
//! sums, and the caller re-executes the whole subquery on the normal plan, so each group appears once.
//!
//! The operator does not plan. The caller swaps this node in for the matched subquery after the base planner has
//! chosen the surrounding order (the q1 dead-chain lesson: never replan around a removed subtree).
use crate::id_hash::IdMap;
use crate::model::TermId;
use triplelight_rdf::Variable;
use crate::sparql::{Expression, GraphPattern};
use crate::storage::{Snapshot, StorageError};
use crate::table::IdTable;
use crate::{Ctx, UNBOUND};

/// The serving side of a declared range-count view: rows `(r, x, count)` with `lo <= r < hi`, sorted by `(r, x)`,
/// every `count >= 1`. Implemented by storage over the view's `DiskIndex<3>` (block directory seek to the lower-bound
/// insertion point of `lo`; endpoints need not be view rows). An error may arrive after some rows were delivered.
/// Public so storage, which depends on this crate, can implement it for its view type.
pub trait RangeCountView {
    fn range_between(&self, lo: TermId, hi: TermId, row: &mut dyn FnMut(TermId, TermId, u64)) -> Result<(), StorageError>;
}

/// A route selected against one grouped subtree and one query snapshot. The
/// provider owns the loaded view; the expressions continue to borrow the
/// original parsed query, so fallback executes that exact subtree.
pub struct RangeCountCandidate<'q> {
    pub id: String,
    pub view: Box<dyn RangeCountView>,
    pub predicate: TermId,
    pub range: Variable,
    pub group: Variable,
    pub counts: Vec<Variable>,
    pub filter: Vec<&'q Expression>,
}

/// Implemented above the executor, where the declaration registry and store
/// are both available. `resolve` must check definition, base, overlay and
/// regime before returning a view. `record` is the per-request route receipt.
pub trait RangeCountProvider: Send + Sync {
    fn resolve<'q>(&self, group: &'q GraphPattern) -> Option<RangeCountCandidate<'q>>;
    fn record(&self, id: &str, route: &str);
}

/// How one matched subquery was answered, recorded per request outside the latency window.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum RangeRoute {
    /// Read from the view.
    Hit,
    /// The interval proof showed no `R_id` can pass: zero groups, no view read. Not a scored hit.
    ProvenEmpty,
    /// The caller must run the subquery on the normal plan.
    Refused(&'static str),
}

impl RangeRoute {
    pub(crate) fn receipt(self) -> &'static str {
        match self { RangeRoute::Hit => "hit", RangeRoute::ProvenEmpty => "proven_empty", RangeRoute::Refused(r) => r }
    }
}

/// One matched subquery, in the columns of the subquery's own `Ctx`.
pub(crate) struct RangeCount<'q> {
    /// The predicate binding `R` in the declared BGP (`?s <p> ?R`), for the interval proof.
    pub predicate: TermId,
    pub r_col: usize,
    pub x_col: usize,
    /// Where the count goes (the aggregate's output variable).
    pub count_col: usize,
    /// The subquery's whole pre-group FILTER, as conjuncts. Each must be a bound on `R` (the matcher checks; the
    /// interval proof refuses otherwise). Empty only in operator-level tests (a fully open interval).
    pub filter: &'q [&'q Expression],
}

/// Estimated bytes per entry of the sum map: key, value and hash-table overhead.
const SUM_ENTRY_BYTES: u64 = 32;

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// Answers `m` from `view`: `(route, Some(rows))` on a hit or a proven empty interval, `(Refused, None)` otherwise.
    /// Rows carry `x_col` and `count_col` (an `xsd:integer` interned exactly as the base COUNT's), all else unbound.
    pub(crate) fn range_count(&self, view: &dyn RangeCountView, m: &RangeCount<'_>) -> (RangeRoute, Option<IdTable>) {
        let (lo, hi) = match self.interval_proof(m.predicate, m.r_col, m.filter) {
            Ok(i) => i,
            Err(reason) => return (RangeRoute::Refused(reason), None),
        };
        if lo >= hi { return (RangeRoute::ProvenEmpty, Some(IdTable::new(self.vars.len()))) }

        let mut sums: IdMap<u64> = IdMap::default();
        let mut held = self.reserve(0);
        let mut row = vec![UNBOUND; self.vars.len()];
        let mut run: Option<(TermId, bool)> = None;
        let read = view.range_between(lo, hi, &mut |r, x, count| {
            let pass = match run {
                Some((id, pass)) if id == r => pass,
                _ => {
                    self.check();
                    row[m.r_col] = r;
                    let pass = m.filter.iter().all(|e| self.ebv(e, &row));
                    run = Some((r, pass));
                    pass
                }
            };
            if !pass { return }
            let before = sums.len();
            *sums.entry(x).or_insert(0) += count;
            if sums.len() > before && sums.len().is_power_of_two() {
                Self::resize(&mut held, sums.len() as u64 * 2 * SUM_ENTRY_BYTES);
            }
        });
        if read.is_err() { return (RangeRoute::Refused("view_read_failed"), None) }

        // Key order, so a hit's rows do not depend on hash state (the matcher already declines an unordered Slice).
        let mut sums: Vec<(TermId, u64)> = sums.into_iter().collect();
        sums.sort_unstable_by_key(|&(x, _)| x);
        let mut out = IdTable::with_capacity(self.vars.len(), sums.len());
        let mut line = vec![UNBOUND; self.vars.len()];
        for (x, n) in sums {
            line[m.x_col] = x;
            line[m.count_col] = self.count_literal(n);
            out.push(&line);
        }
        (RangeRoute::Hit, Some(out))
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// A subquery Project evaluates its Group from the unbound unit. A group
    /// with incoming bindings keeps the ordinary plan, because those bindings
    /// would change the bag the view was built from.
    pub(crate) fn try_range_count_group(&self, group: &GraphPattern, input: &IdTable) -> Option<IdTable> {
        if !input.is_unbound_unit() { return None }
        let provider = self.range_count_provider?;
        let candidate = provider.resolve(group)?;
        let Some(count) = candidate.counts.first() else {
            provider.record(&candidate.id, "refused:no_count");
            return None;
        };
        let group_col = self.var(&candidate.group);
        // A slice can make the original GROUP BY's row order observable. The
        // view emits groups in key order, so allow that only when no slice can
        // observe it, or the enclosing ORDER BY includes the unique group key.
        match &*self.row_order.borrow() {
            crate::RowOrder::Free => {}
            crate::RowOrder::OrderedBy(keys) if keys.contains(&group_col) => {}
            crate::RowOrder::Sliced | crate::RowOrder::OrderedBy(_) => {
                provider.record(&candidate.id, "refused:unstable_slice");
                return None;
            }
        }
        let spec = RangeCount {
            predicate: candidate.predicate,
            r_col: self.var(&candidate.range),
            x_col: group_col,
            count_col: self.var(count),
            filter: &candidate.filter,
        };
        let (route, rows) = self.range_count(candidate.view.as_ref(), &spec);
        let receipt = match route {
            RangeRoute::Refused(reason) => format!("refused:{reason}"),
            _ => route.receipt().to_owned(),
        };
        provider.record(&candidate.id, &receipt);
        let mut rows = rows?;
        for extra in candidate.counts.iter().skip(1) {
            let col = self.var(extra);
            for row in rows.iter_mut() {
                let value = row[spec.count_col];
                row[col] = value;
            }
        }
        Some(rows)
    }
}
