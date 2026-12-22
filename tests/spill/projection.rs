//! Materialized unary intersections. These trials call the ordinary
//! query API with and without the independent projection-order switch.
use super::Scratch;
use triplelight::exec::{
    MemoryBudget, Options, ProjectionOrder as Order, QueryErrorKind, QueryResult, query_with,
};
use triplelight::rdf::Term;
use triplelight::storage::MemorySnapshot;

mod eligibility;
mod faults;
mod panel;

const ORDERS: [(Option<Order>, &str); 4] = [
    (None, "off"),
    (Some(Order::OuterFirst), "outer"),
    (Some(Order::InnerFirst), "inner"),
    (Some(Order::SmallerBottom), "count"),
];

struct Fixture {
    db: MemorySnapshot,
    query: String,
    expected: Vec<u32>,
}

fn leaf(i: usize) -> String {
    format!("SELECT ?x WHERE {{ ?x <urn:p:{i}> <urn:value> }}")
}

fn pair(a: &str, b: &str) -> String {
    format!("SELECT ?x WHERE {{ {{ {a} }} {{ {b} }} }}")
}

impl Fixture {
    fn new(ranges: &[(u32, u32)]) -> Self {
        let mut nt = String::new();
        for (i, &(lo, hi)) in ranges.iter().enumerate() {
            for x in lo..hi {
                nt.push_str(&format!("<urn:s:{x}> <urn:p:{i}> <urn:value> .\n"));
            }
        }
        let db = MemorySnapshot::from_ntriples(nt.as_bytes()).unwrap();
        let mut query = leaf(ranges.len() - 1);
        for i in (0..ranges.len() - 1).rev() {
            query = pair(&leaf(i), &query);
        }
        let lower = ranges.iter().map(|&(lo, _)| lo).max().unwrap();
        let upper = ranges.iter().map(|&(_, hi)| hi).min().unwrap();
        Self {
            db,
            query,
            expected: (lower..upper).collect(),
        }
    }

    fn run(&self, runtime: &MemoryBudget, ids: bool) -> Result<Vec<u32>, QueryErrorKind> {
        let options = Options {
            memory_budget: Some(runtime),
            raw_ids: ids,
            ..Options::default()
        };
        let answer = query_with(&self.db, &self.query, &options).map_err(|e| e.kind)?;
        assert_eq!(matches!(answer, QueryResult::Ids(_)), ids);
        Ok(self.subjects(answer))
    }

    fn subjects(&self, result: QueryResult) -> Vec<u32> {
        let answer = match result {
            QueryResult::Ids(ids) => ids.decode(&self.db),
            rows => rows,
        };
        let QueryResult::Solutions { vars, rows } = answer else {
            panic!("expected SELECT");
        };
        assert_eq!(vars.len(), 1);
        assert_eq!(vars[0].as_str(), "x");
        rows.into_iter()
            .map(|r| {
                let [Some(Term::NamedNode(x))] = r.as_slice() else {
                    panic!("expected one bound IRI")
                };
                x.as_str().strip_prefix("urn:s:").unwrap().parse().unwrap()
            })
            .collect()
    }
}

fn ordered(budget: MemoryBudget, order: Option<Order>) -> MemoryBudget {
    match order {
        Some(policy) => budget.with_projection_order(policy),
        None => budget,
    }
}

#[test]
fn a_count_can_shorten_the_wait_without_swapping_join_operands() {
    let f = Fixture::new(&[(0, 12), (8, 32), (0, 99), (10, 15)]);
    for raw_ids in [false, true] {
        let mut reference = None;
        for (order, _) in ORDERS {
            let budget = ordered(MemoryBudget::new(1 << 20), order).with_accounting();
            let rows = f.run(&budget, raw_ids).unwrap();
            assert_eq!(rows, *reference.get_or_insert_with(|| rows.clone()));
            let mut observed = rows;
            observed.sort_unstable();
            assert_eq!(observed, f.expected);
            let r = budget.report().unwrap();
            let counters = (
                r.projection_counts,
                r.projection_joins,
                r.peak_projection_held_rows,
                r.peak_projection_input_rows,
            );
            let expected = match order {
                None => (0, 0, 0, 0),
                Some(Order::OuterFirst) => (0, 3, 135, 140),
                Some(Order::InnerFirst) => (0, 3, 99, 104),
                Some(Order::SmallerBottom) => (2, 3, 5, 104),
            };
            assert_eq!(counters, expected);
            assert_eq!(r.reserved_bytes, 0);
            assert_eq!(
                r.materialized_rows,
                2 * (12 + 24 + 99) + 5 + 2 * (5 + 5 + 2) + 2
            );
            let quiet = ordered(MemoryBudget::new(1 << 20), order);
            assert_eq!(
                f.run(&quiet, raw_ids).unwrap(),
                *reference.as_ref().unwrap()
            );
            assert!(quiet.report().is_none());
        }
    }
}

#[test]
fn a_right_chain_never_holds_extra_ancestor_inputs_at_a_join() {
    let scratch = Scratch::new("schedule");
    let f = Fixture::new(&[(0, 128), (0, 128), (0, 128), (0, 64), (64, 128)]);
    for stream in [false, true] {
        for (order, _) in ORDERS {
            let budget = MemoryBudget::new(2 << 20)
                .with_accounting()
                .with_spill_rows(0)
                .with_scratch_dir(&scratch.0);
            let budget = if stream {
                budget.with_streaming_join_scratch(true, true)
            } else {
                budget
            };
            let budget = ordered(budget, order);
            assert_eq!(f.run(&budget, true).unwrap(), f.expected);
            let r = budget.report().unwrap();
            assert_eq!(
                (r.spill_bytes, r.live_spill_bytes, r.reserved_bytes),
                (16 * 128, 0, 0)
            );
            assert_eq!(scratch.entries(), 0);
            match order {
                Some(Order::OuterFirst) => {
                    assert_eq!(r.peak_projection_input_rows, 4 * 128);
                    assert!(r.peak_projection_input_bytes > r.peak_projection_pair_bytes);
                }
                Some(_) => {
                    assert_eq!(r.peak_projection_input_rows, 128);
                    assert_eq!(r.peak_projection_input_bytes, r.peak_projection_pair_bytes);
                    assert_eq!(r.peak_projection_held_rows, 64);
                }
                None => assert_eq!(r.projection_joins, 0),
            }
        }
    }
}

/// Both experimental selectors share the whole-query boundary. Activating
/// one must not spend any of the other selector's work or scratch quota.
#[test]
fn projection_preserves_spills_with_a_fully_configured_component_policy() {
    use triplelight::exec::ComponentFlow;

    let scratch = Scratch::new("projection-coexistence");
    let f = Fixture::new(&[(0, 128), (8, 120), (16, 96), (64, 72)]);
    for ids in [false, true] {
        let policy = || {
            MemoryBudget::new(2 << 20)
                .with_accounting()
                .with_scratch_dir(&scratch.0)
                .with_spill_rows(0)
                .with_streaming_join_scratch(true, true)
                .with_projection_order(Order::SmallerBottom)
        };
        let solo = policy();
        let both = policy()
            .with_component_flow(16, 1 << 16, 8, ComponentFlow::Omit)
            .with_component_linear_frontier()
            .with_component_window();
        let expected = f.run(&solo, ids).unwrap();
        assert_eq!(f.run(&both, ids).unwrap(), expected);
        assert!(both.component_report().is_none());
        let r = both.report().unwrap();
        assert_eq!((r.projection_counts, r.projection_joins), (2, 3));
        assert!(r.spill_bytes > 0);
        assert_eq!(r.spill_bytes, solo.report().unwrap().spill_bytes);
        assert_eq!(
            (r.reserved_bytes, r.live_spill_bytes, r.cleanup_failures),
            (0, 0, 0)
        );
        assert_eq!(scratch.entries(), 0);
        assert_eq!(both.used(), 0);
    }
}
