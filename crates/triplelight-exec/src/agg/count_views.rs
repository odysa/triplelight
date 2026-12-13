//! Build witness-count tables for declared aggregate views.

use std::{collections::HashMap, io};

use crate::bgp::Bgp;
use crate::id_hash::FastMap;
use crate::opt::{plan, planner};
use crate::model::{TermId, id_tag};
use crate::pattern::{Slot, no_repeated_var};
use crate::sparql::{GraphPattern, NamedNodePattern, Query, TermPattern, TriplePattern};
use crate::storage::Snapshot;
use crate::{Entailment, MemoryBudget, Options, QueryError, QueryErrorKind, Reservation, UNBOUND};
use triplelight_rdf::Variable;

/// Positive counts in ascending base-generation key order, with whole-view counts.
#[derive(Debug)]
pub struct CountViewTable<'budget> {
    pub rows: Vec<(TermId, u64)>,
    pub total_witnesses: u64,
    pub positive_key_count: u64,
    reservation: Option<Reservation<'budget>>,
}

/// Build from one validated declaration algebra, keeping the BGP and grouping key paired.
/// The declaration is validated again at this public boundary before invoking the streaming kernel.
pub fn build_count_view_query<'budget>(
    base: &dyn Snapshot,
    query: &Query,
    union_default_graph: bool,
    options: &Options<'budget>,
) -> Result<CountViewTable<'budget>, QueryError> {
    if crate::sparql::count_view::CountViewDefinition::from_query(query).is_none() {
        return Err(unsupported("count-view build query is not a validated grouped BGP"));
    }
    let Query::Select { pattern: GraphPattern::Project { inner, .. }, .. } = query else {
        return Err(unsupported("count-view build query is not a SELECT projection"));
    };
    let group = match inner.as_ref() {
        GraphPattern::Extend { inner, .. } => inner.as_ref(),
        other => other,
    };
    let GraphPattern::Group { inner, variables, .. } = group else {
        return Err(unsupported("count-view build query has no group"));
    };
    let GraphPattern::Bgp { patterns } = inner.as_ref() else {
        return Err(unsupported("count-view build query has no BGP"));
    };
    let [key] = variables.as_slice() else {
        return Err(unsupported("count-view build query needs one group key"));
    };
    build_count_view(base, patterns, key, union_default_graph, options)
}

/// Execute a registered declaration's BGP grouped by `key`, without storing its
/// witness rows. Use the mode from the registry and the raw base from the store hook.
pub fn build_count_view<'budget>(
    base: &dyn Snapshot,
    patterns: &[TriplePattern],
    key: &Variable,
    union_default_graph: bool,
    options: &Options<'budget>,
) -> Result<CountViewTable<'budget>, QueryError> {
    if !base.is_immutable_default_base()
        || union_default_graph
        || options.entailment != Entailment::Simple
    {
        return Err(unsupported("count views require an immutable simple default graph"));
    }
    crate::catching_query_failure(|| {
        let (vars, slots) = declared_slots(base, patterns)?;
        let Some(&group) = vars.get(&key.to_string()) else {
            return Err(unsupported("count-view key must occur in the basic graph pattern"));
        };
        if slots.iter().any(|pattern| !no_repeated_var(pattern)) {
            return Err(unsupported("count-view build does not support repeated slots in one triple pattern"));
        }

        let budget = options.memory_budget;
        let mut rows = CountViewTable {
            rows: Vec::new(),
            total_witnesses: 0,
            positive_key_count: 0,
            reservation: reserve(budget),
        };
        let join = Bgp {
            snap: base,
            w: vars.len(),
            ranges: None,
            sorted_probe: options.sorted_probe,
            order_free: false,
            density_rows: Default::default(), whole_plan: false,
            interrupt: options.interrupt,
            budget,
        };
        let mut counts: FastMap<TermId, u64> = FastMap::default();
        let mut hash_bytes = reserve(budget);
        join.visit_key_counts(&slots, group, chosen_order(&slots, options), |key, count| {
            if let Some(total) = counts.get_mut(&key) {
                *total = checked_add(*total, count);
            } else {
                if counts.len() == counts.capacity() {
                    // Budget room for both bucket arrays while the table grows.
                    const BYTES_PER_GROUP_CAPACITY: u64 = 64;
                    let expected = counts.capacity().saturating_mul(2).max(4);
                    resize(&mut hash_bytes, expected as u64 * BYTES_PER_GROUP_CAPACITY);
                    counts.try_reserve(1)
                        .unwrap_or_else(|error| crate::storage_failure(io::Error::other(error)));
                    resize(&mut hash_bytes, counts.capacity() as u64 * BYTES_PER_GROUP_CAPACITY);
                }
                counts.insert(key, count);
            }
        });
        for (key, count) in counts {
            rows.push(key, count);
        }
        rows.rows.sort_unstable_by_key(|&(key, _)| key);
        rows.positive_key_count = rows.rows.len() as u64;
        Ok(rows)
    })
}

/// The declared BGP as leapfrog slots over `base`, with its variables numbered by name. A variable predicate, or a
/// predicate the base dictionary lacks, refuses the declaration.
#[allow(clippy::type_complexity)]
fn declared_slots(base: &dyn Snapshot, patterns: &[TriplePattern]) -> Result<(HashMap<String, usize>, Vec<[Slot; 3]>), QueryError> {
    let mut vars = HashMap::new();
    let mut slots = Vec::with_capacity(patterns.len());
    for pattern in patterns {
        let subject = term_slot(base, &mut vars, &pattern.subject)?;
        let predicate = match &pattern.predicate {
            NamedNodePattern::Variable(_) => {
                return Err(unsupported("count-view predicates must be IRIs"));
            }
            NamedNodePattern::NamedNode(node) => {
                let Slot::Const(Some(id)) = constant_slot(base, node.clone().into()) else {
                    return Err(QueryError::new(
                        QueryErrorKind::Unsupported,
                        format!("count-view predicate {node} is absent from the base dictionary"),
                    ));
                };
                Slot::Const(Some(id))
            }
        };
        let object = term_slot(base, &mut vars, &pattern.object)?;
        slots.push([subject, predicate, object]);
    }
    Ok((vars, slots))
}

/// `build_range_count_view` for a registered range declaration's build query (`SELECT ?R ?X (COUNT(*) AS ?n) WHERE
/// { BGP } GROUP BY ?R ?X`; the registry has validated it): R is the first group key, X the second.
pub fn build_range_count_view_query(
    base: &dyn Snapshot,
    query: &Query,
    union_default_graph: bool,
    options: &Options<'_>,
    emit: impl FnMut(TermId, TermId, u64) -> io::Result<()>,
) -> Result<u64, QueryError> {
    let Query::Select { pattern: GraphPattern::Project { inner, .. }, .. } = query else {
        return Err(unsupported("range-view build query is not a SELECT projection"));
    };
    let group = match inner.as_ref() {
        GraphPattern::Extend { inner, .. } => inner.as_ref(),
        other => other,
    };
    let GraphPattern::Group { inner, variables, .. } = group else {
        return Err(unsupported("range-view build query has no group"));
    };
    let GraphPattern::Bgp { patterns } = inner.as_ref() else {
        return Err(unsupported("range-view build query has no BGP"));
    };
    let [r, x] = variables.as_slice() else {
        return Err(unsupported("range-view build query needs two group keys"));
    };
    build_range_count_view(base, patterns, r, x, union_default_graph, options, emit)
}

/// A range-count view's rows (views v2): the declared BGP's solutions over the immutable `base`, counted per
/// `(r, x)` binding and handed to `emit(r, x, witnesses)` as the join produces them, unsorted and with no table held
/// here (the caller's builder groups and spills). Returns the number of solutions.
pub fn build_range_count_view(
    base: &dyn Snapshot,
    patterns: &[TriplePattern],
    r: &Variable,
    x: &Variable,
    union_default_graph: bool,
    options: &Options<'_>,
    mut emit: impl FnMut(TermId, TermId, u64) -> io::Result<()>,
) -> Result<u64, QueryError> {
    if !base.is_immutable_default_base()
        || union_default_graph
        || options.entailment != Entailment::Simple
    {
        return Err(unsupported("count views require an immutable simple default graph"));
    }
    crate::catching_query_failure(|| {
        let (vars, slots) = declared_slots(base, patterns)?;
        let (Some(&r), Some(&x)) = (vars.get(&r.to_string()), vars.get(&x.to_string())) else {
            return Err(unsupported("range-view keys must occur in the basic graph pattern"));
        };
        if r == x {
            return Err(unsupported("range-view range and group keys must differ"));
        }
        if slots.iter().any(|pattern| !no_repeated_var(pattern)) {
            return Err(unsupported("count-view build does not support repeated slots in one triple pattern"));
        }
        let join = Bgp {
            snap: base,
            w: vars.len(),
            ranges: None,
            sorted_probe: options.sorted_probe,
            order_free: false,
            density_rows: Default::default(), whole_plan: false,
            interrupt: options.interrupt,
            budget: options.memory_budget,
        };
        let mut solutions = 0u64;
        join.visit_keys_counts(&slots, &[r, x], chosen_order(&slots, options), |key, count| {
            if key.iter().any(|&k| k == UNBOUND || matches!(id_tag::of(k), id_tag::DELTA | id_tag::SCRATCH)) {
                crate::storage_failure(io::Error::new(io::ErrorKind::InvalidData, "invalid range-view key"));
            }
            solutions = checked_add(solutions, count);
            emit(key[0], key[1], count).unwrap_or_else(|error| crate::storage_failure(error));
        });
        Ok(solutions)
    })
}

impl CountViewTable<'_> {
    fn push(&mut self, key: TermId, witnesses: u64) {
        if key == UNBOUND || matches!(id_tag::of(key), id_tag::DELTA | id_tag::SCRATCH) {
            crate::storage_failure(io::Error::new(io::ErrorKind::InvalidData, "invalid count-view key"));
        }
        if self.rows.len() == self.rows.capacity() {
            let extra = self.rows.capacity().max(1);
            let bytes = (self.rows.len() + extra) as u64 * size_of::<(TermId, u64)>() as u64;
            resize(&mut self.reservation, bytes);
            self.rows.try_reserve_exact(extra)
                .unwrap_or_else(|error| crate::storage_failure(io::Error::other(error)));
        }
        self.total_witnesses = checked_add(self.total_witnesses, witnesses);
        self.rows.push((key, witnesses));
    }
}

fn reserve(budget: Option<&MemoryBudget>) -> Option<Reservation<'_>> {
    budget.map(|budget| budget.try_charge(0).unwrap_or_else(|error| crate::limits::over_budget(error)))
}

fn resize(reservation: &mut Option<Reservation<'_>>, bytes: u64) {
    if let Some(held) = reservation {
        held.try_resize(bytes).unwrap_or_else(|error| crate::limits::over_budget(error));
    }
}

fn checked_add(left: u64, right: u64) -> u64 {
    left.checked_add(right).unwrap_or_else(|| {
        crate::storage_failure(io::Error::new(io::ErrorKind::InvalidData, "count view exceeds u64"))
    })
}

fn chosen_order(slots: &[[Slot; 3]], options: &Options<'_>) -> Option<Vec<usize>> {
    let stats = options.stats?;
    if slots.len() > planner::MAX_RUNTIME_DP_PATTERNS
        || slots.iter().flatten().any(|s| matches!(s, Slot::Const(None)))
    {
        return None;
    }
    let conv = |slot| match slot {
        Slot::Const(value) => plan::Slot::Const(value.unwrap()),
        Slot::Var(var) => plan::Slot::Var(var as u32),
    };
    let pats: Vec<_> = slots.iter().map(|p| plan::TriplePattern {
        s: conv(p[0]), p: conv(p[1]), o: conv(p[2]),
    }).collect();
    (planner::estimated_greedy_work(&pats, stats) >= planner::MIN_OPTIMIZER_WORK)
        .then(|| planner::choose_variable_order(&pats, stats).into_iter().map(|var| var as usize).collect())
}

fn unsupported(message: &'static str) -> QueryError {
    QueryError::new(QueryErrorKind::Unsupported, message)
}

fn variable_slot(vars: &mut HashMap<String, usize>, name: String) -> Slot {
    let next = vars.len();
    Slot::Var(*vars.entry(name).or_insert(next))
}

fn constant_slot(base: &dyn Snapshot, term: triplelight_rdf::Term) -> Slot {
    Slot::Const(base.lookup(&term).unwrap_or_else(|error| crate::storage_failure(error)))
}

fn term_slot(
    base: &dyn Snapshot,
    vars: &mut HashMap<String, usize>,
    term: &TermPattern,
) -> Result<Slot, QueryError> {
    Ok(match term {
        TermPattern::Variable(var) => variable_slot(vars, var.to_string()),
        TermPattern::BlankNode(node) => variable_slot(vars, node.to_string()),
        TermPattern::NamedNode(node) => constant_slot(base, node.clone().into()),
        TermPattern::Literal(literal) => constant_slot(base, literal.clone().into()),
        #[cfg(feature = "rdf-12")]
        TermPattern::Triple(_) => return Err(unsupported("count-view build does not support triple term patterns")),
    })
}
