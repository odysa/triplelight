//! Mandatory component proofs can remove work only when empty. Every
//! incomplete or supported component returns to the ordinary evaluator.
mod faults;
mod flow;
mod linear;
mod oracle;
mod scope;
mod window;

use triplelight::exec::{
    ComponentOutcome as Stop, ComponentReport, MemoryBudget, Options, QueryErrorKind, QueryResult,
    query_with,
};
use triplelight::rdf::Term;
use triplelight::storage::MemorySnapshot;

const BODY: &str = "?x <urn:tag> ?leaf . <urn:pass> <urn:g> ?z . ?x (<urn:p>/(<urn:q>)*) <urn:t>";
const BASE: &str = "<urn:pass> <urn:g> <urn:a> .
<urn:pass> <urn:g> <urn:b> .
<urn:c> <urn:tag> <urn:label> .
<urn:c> <urn:p> <urn:outside> .
<urn:t> <urn:q> <urn:t> .\n";

fn query(body: &str) -> String {
    format!("SELECT * WHERE {{ {body} }}")
}

fn store(input: &str) -> MemorySnapshot {
    MemorySnapshot::from_ntriples(input.as_bytes()).unwrap()
}

type Answer = Result<(Vec<String>, Vec<Vec<Option<Term>>>), QueryErrorKind>;

fn decode(db: &MemorySnapshot, result: QueryResult, raw: bool) -> Answer {
    assert_eq!(matches!(result, QueryResult::Ids(_)), raw);
    let result = match result {
        QueryResult::Ids(ids) => ids.decode(db),
        other => other,
    };
    let QueryResult::Solutions { vars, rows } = result else {
        panic!("SELECT expected")
    };
    Ok((vars.iter().map(|v| v.as_str().to_string()).collect(), rows))
}

fn evaluate(db: &MemorySnapshot, q: &str, b: &MemoryBudget, raw: bool) -> Answer {
    let options = Options {
        memory_budget: Some(b),
        raw_ids: raw,
        ..Options::default()
    };
    let r = query_with(db, q, &options).map_err(|e| e.kind);
    assert_eq!(b.used(), 0);
    if let Some(rep) = b.report() {
        assert!(!rep.saturated);
        assert_eq!(
            (
                rep.reserved_bytes,
                rep.live_spill_bytes,
                rep.cleanup_failures
            ),
            (0, 0, 0)
        );
    }
    r.and_then(|r| decode(db, r, raw))
}

fn report(b: &MemoryBudget) -> ComponentReport {
    let r = b.component_report().expect("guard should be active");
    assert_eq!(
        r.work,
        r.lookups
            + r.closure_seeks
            + r.leading_seeks
            + r.spoke_seeks
            + r.counts
            + r.probes
            + r.initialization
    );
    r
}

fn guarded(bytes: u64, vertices: usize, work: u64, align: bool) -> MemoryBudget {
    MemoryBudget::new(bytes)
        .with_accounting()
        .with_component_guard(vertices, work, align)
}

fn chain(n: usize, hit: bool) -> String {
    let mut input = BASE.to_owned();
    let mut last = "t".to_string();
    for i in 1..n {
        input.push_str(&format!("<urn:v{i}> <urn:q> <urn:{last}> .\n"));
        last = format!("v{i}");
    }
    // Repeated arrival at a full frontier is still a duplicate.
    input.push_str(&format!("<urn:t> <urn:q> <urn:{last}> .\n"));
    if hit {
        input.push_str(&format!("<urn:c> <urn:p> <urn:{last}> .\n"));
    }
    input
}

#[test]
fn every_shorter_work_or_vertex_limit_defers_to_the_original_bag() {
    let q = query(BODY);
    for hit in [false, true] {
        let db = store(&chain(10, hit));
        let old = evaluate(&db, &q, &MemoryBudget::new(1 << 20), false);
        assert_eq!(old.as_ref().unwrap().1.len(), if hit { 2 } else { 0 });
        for align in [false, true] {
            let reference = guarded(1 << 20, 10, u64::MAX, align);
            assert_eq!(evaluate(&db, &q, &reference, true), old);
            let full = report(&reference);
            assert_eq!(full.outcome, if hit { Stop::Witness } else { Stop::Empty });
            assert_eq!((full.vertices, full.frontier_bytes), (10, 9 * 24));
            for work in 0..=full.work {
                let b = guarded(1 << 20, 10, work, align);
                assert_eq!(evaluate(&db, &q, &b, work % 2 == 0), old);
                let r = report(&b);
                assert_eq!(r.work, work);
                assert_eq!(
                    r.outcome,
                    if work == full.work {
                        full.outcome
                    } else {
                        Stop::WorkLimit
                    }
                );
            }
            for cap in 0..10 {
                let b = guarded(1 << 20, cap, u64::MAX, align);
                assert_eq!(evaluate(&db, &q, &b, false), old);
                let r = report(&b);
                assert_eq!(r.outcome, Stop::VertexLimit);
                assert_eq!(r.vertices, cap as u64);
            }
        }
    }
}

#[test]
fn exact_workspace_boundary_and_quota_fallback_are_transactional() {
    let q = query(BODY);
    let db = store(&chain(17, false));
    for align in [false, true] {
        for quota in [0, 3, 8, 23, 24, 191, 192, 383, 384, 385, 4096] {
            let baseline = evaluate(&db, &q, &MemoryBudget::new(quota), false);
            let b = guarded(quota, 17, 10000, align);
            let actual = evaluate(&db, &q, &b, true);
            let r = report(&b);
            let bytes = b.report().unwrap();
            assert!(bytes.peak_reserved_bytes <= quota);
            if quota < 384 {
                assert_eq!(r.outcome, Stop::Workspace);
                assert_eq!(actual, baseline);
            } else {
                assert_eq!(r.outcome, Stop::Empty);
                assert_eq!(r.frontier_bytes, 384);
                assert_eq!(bytes.peak_reserved_bytes, 384);
                assert_eq!(bytes.materialized_rows, 0);
                assert!(actual.unwrap().1.is_empty());
            }
        }
    }
}

#[test]
fn an_unknown_iri_including_the_closure_predicate_is_no_absence_proof() {
    let input = format!("{BASE}<urn:c> <urn:p> <urn:t> .\n");
    let db = store(&input);
    for iri in ["q", "p", "tag", "t"] {
        let q = query(&BODY.replace(&format!("<urn:{iri}>"), "<urn:absent>"));
        let old = evaluate(&db, &q, &MemoryBudget::new(1 << 20), false);
        if iri == "q" {
            assert_eq!(old.as_ref().unwrap().1.len(), 2);
        }
        for align in [false, true] {
            let b = guarded(1 << 20, 10, 1000, align);
            assert_eq!(evaluate(&db, &q, &b, true), old);
            assert_eq!(report(&b).outcome, Stop::UnknownTerm);
        }
    }
}

/// Neither unsupported outer syntax nor speculative refusal may reach
/// the projection scheduler through a nested fallback evaluation.
#[test]
fn dual_policy_keeps_proofs_witnesses_and_quota_fallback_disjoint() {
    use triplelight::exec::{ComponentFlow, ProjectionOrder};

    for hit in [false, true] {
        let db = store(&chain(10, hit));
        for raw in [false, true] {
            let q = query(BODY);
            for (text, work, stop) in [
                (q.clone(), 0, Some(Stop::WorkLimit)),
                (
                    q.clone(),
                    u64::MAX,
                    Some(if hit { Stop::Witness } else { Stop::Empty }),
                ),
                (format!("{q} LIMIT 1"), u64::MAX, None),
            ] {
                let old = evaluate(&db, &text, &MemoryBudget::new(1 << 20), raw);
                assert!(old.is_ok());
                let budget = MemoryBudget::new(1 << 20)
                    .with_component_flow(10, work, 4, ComponentFlow::Omit)
                    .with_component_linear_frontier()
                    .with_component_window()
                    .with_projection_order(ProjectionOrder::SmallerBottom)
                    .with_accounting();
                assert_eq!(evaluate(&db, &text, &budget, raw), old);
                assert_eq!(budget.component_report().map(|r| r.outcome), stop);
                let r = budget.report().unwrap();
                assert_eq!((r.projection_counts, r.projection_joins), (0, 0));
                if stop == Some(Stop::Empty) {
                    assert_eq!(r.materialized_rows, 0);
                }
            }
        }
    }
}
