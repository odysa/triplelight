//! Terminal independent products. Discover component sizes using
//! witness degrees. A scalar stops there. A projected bag revisits
//! each component once and scatters its IDs down the final columns.
mod placement;
mod proof;

use super::{Demand, Scope, Walk};
use crate::{
    Ctx, IdSolutions, UNBOUND,
    model::{Perm, TermId},
    phase, plan_trace,
    sparql::GraphPattern,
    storage::Snapshot,
    storage_failure,
};
use placement::Columns;
use triplelight_rdf::Variable;

const ARMS: usize = 4;
const EDGES: usize = 16;

#[derive(Default)]
struct Plan {
    parts: [Option<Component>; ARMS],
    spokes: [Option<Spoke>; EDGES],
    width: usize,
}

struct Component {
    anchor: Option<TermId>,
    // Plain components read the fixed endpoint once. A closure
    // contributes one prefix scan for each distinct hidden witness.
    walk: Option<Walk>,
    prefix: Link,
    column: usize,
}

struct Link {
    perm: Perm,
    predicate: Option<TermId>,
}

struct Spoke {
    owner: usize,
    target: Target,
    link: Link,
}

#[derive(Clone, Copy)]
enum Target {
    Leaf(usize),
    Guard(Option<TermId>),
}

#[derive(Default)]
struct Work {
    passes: u8,
    keys: u128,
    links: u128,
    witnesses: u128,
    counts: u128,
    leaf_ids: u128,
    cells: u128,
    bits: u32,
}

enum Refusal {
    Budget,
    Frontier,
    Overflow,
}

fn cardinality<S: Snapshot + ?Sized>(scope: &Scope<'_, S>, perm: Perm, prefix: &[TermId]) -> u64 {
    scope
        .graph
        .count(perm, prefix)
        .unwrap_or_else(|error| storage_failure(error))
}

fn invalid() -> ! {
    storage_failure(std::io::Error::new(
        std::io::ErrorKind::InvalidData,
        "inconsistent anchored product replay",
    ))
}

// A later empty factor can still annihilate a positive overflow, both
// for leaves within one witness and for independent components.
fn multiply(a: Option<u128>, b: Option<u128>) -> Option<u128> {
    if a == Some(0) || b == Some(0) {
        Some(0)
    } else {
        a?.checked_mul(b?)
    }
}

impl Plan {
    fn extra(&self, index: usize) -> impl Iterator<Item = &Spoke> {
        self.spokes
            .iter()
            .flatten()
            .filter(move |s| s.owner == index)
    }

    fn degree<S: Snapshot + ?Sized>(
        &self,
        scope: &Scope<'_, S>,
        index: usize,
        root: TermId,
        work: &mut Work,
        degrees: &mut [u64; EDGES],
    ) -> Option<u128> {
        let mut mass = Some(1);
        for (slot, spoke) in degrees.iter_mut().zip(self.extra(index)) {
            let Some(p) = spoke.link.predicate else {
                return Some(0);
            };
            scope.check();
            let perm = spoke.link.perm;
            *slot = match spoke.target {
                Target::Leaf(_) => cardinality(scope, perm, &[p, root]),
                Target::Guard(Some(id)) => cardinality(scope, perm, &[p, root, id]),
                Target::Guard(None) => return Some(0),
            };
            work.counts += 1;
            if *slot == 0 {
                return Some(0);
            }
            mass = multiply(mass, Some(u128::from(*slot)));
        }
        mass
    }

    fn emit<S: Snapshot + ?Sized>(
        &self,
        scope: &Scope<'_, S>,
        index: usize,
        root: TermId,
        degrees: &[u64; EDGES],
        work: &mut Work,
        mut interval: placement::Interval<'_, '_>,
    ) {
        let column = self.parts[index].as_ref().unwrap().column;
        work.cells += interval.bind(column, 0, root) as u128;
        for (&degree, spoke) in degrees.iter().zip(self.extra(index)) {
            let Target::Leaf(column) = spoke.target else {
                continue;
            };
            let p = spoke.link.predicate.unwrap();
            interval.split(degree);
            let mut j = 0u64;
            for batch in scope.graph.scan(spoke.link.perm, &[p, root]) {
                scope.check();
                let batch = batch.unwrap_or_else(|e| storage_failure(e));
                for &id in &batch.cols[2] {
                    work.cells += interval.bind(column, j, id) as u128;
                    work.leaf_ids += 1;
                    j += 1;
                }
            }
            if j != degree {
                invalid();
            }
        }
    }

    fn visit<S: Snapshot + ?Sized>(
        &self,
        scope: &Scope<'_, S>,
        index: usize,
        part: &Component,
        work: &mut Work,
        mut columns: Option<Columns<'_>>,
    ) -> Result<Option<u128>, Refusal> {
        scope.check();
        let (Some(start), Some(p)) = (part.anchor, part.prefix.predicate) else {
            // A zero-step identity at an absent term has no prefix edge.
            return Ok(Some(0));
        };

        let _held;
        let reached;
        let keys = if let Some(walk) = &part.walk {
            // Allow for a queue and a visited set, including both arrays
            // during growth and the insertion that detects the cap. Hold
            // the charge across prefix reads and nested leaf scans. As in
            // other path operators the scratch of Snapshot itself is
            // separate from the owned frontier and final projection.
            let budget = scope.budget.ok_or(Refusal::Budget)?;
            let cap = (budget.available() / 128).saturating_sub(8).min(65_536);
            _held = budget
                .try_charge(128 * (cap.max(1) + 8))
                .map_err(|_| Refusal::Budget)?;
            (reached, _) = walk
                .reachable(
                    scope.graph,
                    start,
                    Demand::Complete(cap.max(1) as usize),
                    || scope.check(),
                )
                .ok_or(Refusal::Frontier)?;
            reached.as_slice()
        } else {
            std::slice::from_ref(&start)
        };
        work.keys += keys.len() as u128;

        let bare = self.extra(index).next().is_none();
        let mut total = Some(0u128);
        let perm = part.prefix.perm;
        let mut degrees = [0; EDGES];
        for &key in keys {
            scope.check();
            work.links += 1;
            if columns.is_none() && bare {
                let n = u128::from(cardinality(scope, perm, &[p, key]));
                work.counts += 1;
                work.witnesses += n;
                total = total.and_then(|t| t.checked_add(n));
                continue;
            }
            for batch in scope.graph.scan(perm, &[p, key]) {
                scope.check();
                let batch = batch.unwrap_or_else(|e| storage_failure(e));
                for &root in &batch.cols[2] {
                    scope.check();
                    work.witnesses += 1;
                    let mass = self.degree(scope, index, root, work, &mut degrees);
                    if mass == Some(0) {
                        continue;
                    }
                    if let Some(c) = &mut columns {
                        let (Some(rank), Some(w)) = (total, mass) else {
                            invalid()
                        };
                        self.emit(scope, index, root, &degrees, work, c.witness(rank, w));
                    }
                    total = total.and_then(|t| t.checked_add(mass?));
                }
            }
        }
        Ok(total)
    }

    fn evaluate<S: Snapshot + ?Sized>(
        &self,
        scope: &Scope<'_, S>,
        vars: &[Variable],
        count: Option<&dyn Fn(u128) -> TermId>,
        work: &mut Work,
    ) -> Result<IdSolutions, Refusal> {
        work.passes = 1;
        let mut sizes = [None; ARMS];
        let mut product = Some(1);
        for (i, part) in self.parts.iter().flatten().enumerate() {
            sizes[i] = self.visit(scope, i, part, work, None)?;
            product = multiply(product, sizes[i]);
            if product == Some(0) {
                break;
            }
        }
        scope.check();
        let n = product.ok_or(Refusal::Overflow)?;
        work.bits = u128::BITS - n.leading_zeros();
        let mut ids = scope.list::<TermId>(size_of::<TermId>() as u64);
        if let Some(intern) = count {
            ids.stage_capacity(1).ok_or(Refusal::Budget)?;
            ids.push(intern(n));
            return Ok(IdSolutions {
                vars: vars.to_vec(),
                scratch: Default::default(),
                ids: ids.values,
                rows: 1,
            });
        }
        let rows = usize::try_from(n).map_err(|_| Refusal::Budget)?;
        let cells = self.width.checked_mul(rows).ok_or(Refusal::Budget)?;
        if cells != 0 {
            ids.stage_capacity(cells).ok_or(Refusal::Budget)?;
            while ids.len() < cells {
                scope.check();
                let next = cells.min(ids.len().saturating_add(1024));
                ids.values.resize(next, UNBOUND);
            }
            work.passes += 1;
            let mut stride = rows;
            for (i, part) in self.parts.iter().flatten().enumerate() {
                // Nonzero component sizes divide the materialized
                // product, hence all fit into usize on this arm.
                let size = sizes[i].unwrap() as usize;
                stride /= size;
                let poll = || scope.check();
                let columns = Columns::new(&mut ids.values, self.width, size, stride, &poll);
                if self.visit(scope, i, part, work, Some(columns))? != sizes[i] {
                    invalid();
                }
            }
            if work.cells != cells as u128 {
                invalid();
            }
        }
        Ok(IdSolutions {
            vars: vars.to_vec(),
            scratch: Default::default(),
            ids: ids.values,
            rows,
        })
    }

    /// A trace covers all work attempted by this plan, including
    /// previous columns of an abandoned replay.
    fn execute<S: Snapshot + ?Sized>(
        self,
        scope: &Scope<'_, S>,
        variables: &[Variable],
        count: Option<&dyn Fn(u128) -> TermId>,
    ) -> Result<IdSolutions, Refusal> {
        let scalar = count.is_some();
        let trace = plan_trace::enabled().then(|| plan_trace::Trace::new(&[], 1));
        let mut work = Work::default();
        let mut run = || self.evaluate(scope, variables, count, &mut work);
        let result = if scalar { phase::count(run) } else { run() };
        scope.check();
        if let Some(mut t) = trace {
            let parts = self.parts.iter().flatten().count();
            t.note("consumer", if scalar { "count" } else { "select" });
            t.note("components", parts);
            t.note("leaves", self.width - parts);
            t.note("passes", work.passes);
            t.note("keys", work.keys);
            t.note("links", work.links);
            t.note("witnesses", work.witnesses);
            t.note("counts", work.counts);
            t.note("leaf_ids", work.leaf_ids);
            t.note("cells", work.cells);
            t.note("bits", work.bits);
            t.note(
                "outcome",
                match &result {
                    Ok(_) => "accepted",
                    Err(Refusal::Budget) => "budget",
                    Err(Refusal::Frontier) => "frontier",
                    Err(Refusal::Overflow) => "overflow",
                },
            );
            t.finish("anchor-product", result.as_ref().map_or(0, |sol| sol.rows));
        }
        result
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// The caller establishes terminal demand and supplies the integer encoder.
    /// A row consumer receives only the final projected IDs, even if a frontier
    /// or allocation is refused after earlier columns have been filled.
    pub(crate) fn project_anchors(
        &self,
        pattern: &GraphPattern,
        body: &GraphPattern,
        count: Option<&dyn Fn(u128) -> TermId>,
        mixed: bool,
    ) -> Option<IdSolutions> {
        let GraphPattern::Project { variables, .. } = pattern else {
            return None;
        };
        let scalar = count.is_some();
        self.check();
        let plan = Plan::prove(
            body,
            (!scalar).then_some(variables),
            mixed,
            |t| self.slot_of(t),
            |t| self.slots(t)[1],
            |p, reverse| Walk::from_path(&self.resolve_path(p), reverse),
        )?;
        let scope = Scope {
            graph: self.snap,
            budget: self.budget,
            interrupt: self.interrupt,
        };
        let project = plan_trace::operator(pattern, 1);
        let result = plan.execute(&scope, variables, count);
        match result {
            Ok(mut sol) => {
                if scalar {
                    sol.scratch = self.collect_scratch(&sol.ids);
                }
                project.finish(sol.rows);
                Some(sol)
            }
            Err(Refusal::Overflow) if scalar => storage_failure(std::io::Error::new(
                std::io::ErrorKind::InvalidData,
                "aggregate count overflow",
            )),
            Err(_) => None,
        }
    }
}
