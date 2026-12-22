//! Batched snapshots are ordinary RDF stores with stable predeclared
//! center IDs. The support oracle uses the input sets directly.
mod physical;

use super::{Answer, Stop, chain, evaluate, query, report, store};
use triplelight::exec::{ComponentFlow as Mode, MemoryBudget};
use triplelight::rdf::Term;
use triplelight::storage::MemorySnapshot;

const MODES: [Mode; 6] = [
    Mode::Scalar { width: 2 },
    Mode::Aligned { width: 2 },
    Mode::Aligned { width: 1 },
    Mode::Aligned { width: usize::MAX },
    Mode::Omit,
    Mode::Calibrated { seed: 0 },
];

fn budget(bytes: u64, batch: usize, work: u64, mode: Mode) -> MemoryBudget {
    MemoryBudget::new(bytes)
        .with_accounting()
        .with_component_flow(1000, work, batch, mode)
}

pub(super) fn fixture(primary: &[Vec<usize>], fixed: &[Vec<usize>]) -> (MemorySnapshot, String) {
    let max = primary
        .iter()
        .chain(fixed)
        .flatten()
        .max()
        .copied()
        .unwrap_or(0);
    let mut src = "<urn:pass> <urn:g> <urn:y0> .
<urn:pass> <urn:g> <urn:y1> .
<urn:t> <urn:q> <urn:t> .
<urn:away> <urn:p> <urn:away> .\n"
        .to_string();
    for key in 0..=max {
        src.push_str(&format!("<urn:x{key}> <urn:leaf> <urn:l{key}> .\n"));
    }
    for (i, row) in primary.iter().enumerate() {
        src.push_str(&format!("<urn:v{i}> <urn:q> <urn:t> .\n"));
        for key in row {
            src.push_str(&format!("<urn:x{key}> <urn:p> <urn:v{i}> .\n"));
        }
    }
    let mut body = "?x <urn:leaf> ?leaf . <urn:pass> <urn:g> ?z . ".to_string();
    for (i, row) in fixed.iter().enumerate() {
        src.push_str(&format!("<urn:f{i}> <urn:known> <urn:set{i}> .\n"));
        let term = |x: &str| {
            if i % 2 == 0 {
                format!("{x} <urn:f{i}> <urn:set{i}> . ")
            } else {
                format!("<urn:set{i}> <urn:f{i}> {x} . ")
            }
        };
        body.push_str(&term("?x"));
        for key in row {
            src.push_str(&term(&format!("<urn:x{key}>")));
            src.push('\n');
        }
    }
    body.push_str("?x (<urn:p>/(<urn:q>)*) <urn:t>");
    (store(&src), query(&body))
}

pub(super) fn bag(result: Answer) -> Vec<[String; 3]> {
    let (vars, rows) = result.unwrap();
    let columns = ["x", "leaf", "z"].map(|v| vars.iter().position(|x| x == v).unwrap());
    let mut actual: Vec<_> = rows
        .into_iter()
        .map(|row| {
            columns.map(|i| {
                let Some(Term::NamedNode(x)) = &row[i] else {
                    panic!("IRI binding expected")
                };
                x.as_str().to_owned()
            })
        })
        .collect();
    actual.sort_unstable();
    actual
}

fn reference(primary: &[Vec<usize>], fixed: &[Vec<usize>]) -> Vec<[String; 3]> {
    let mut result = vec![];
    for x in primary.iter().flatten() {
        if fixed.iter().all(|row| row.contains(x)) {
            for i in 0..2 {
                result.push([
                    format!("urn:x{x}"),
                    format!("urn:l{x}"),
                    format!("urn:y{i}"),
                ]);
            }
        }
    }
    result.sort_unstable();
    result
}

#[test]
fn all_two_key_masks_preserve_primary_ownership_and_projected_bag() {
    for mask in 0..1024_usize {
        let postings: Vec<Vec<_>> = (0..5)
            .map(|i| (0..2).filter(|&j| mask >> (2 * i + j) & 1 == 1).collect())
            .collect();
        let (primary, fixed) = postings.split_at(2);
        let (db, q) = fixture(primary, fixed);
        let expected = reference(primary, fixed);
        let mut scalar = None;
        for (index, mode) in MODES.into_iter().enumerate() {
            let b = budget(1 << 20, 2, u64::MAX, mode);
            let actual = bag(evaluate(&db, &q, &b, (index + mask) % 2 == 0));
            assert_eq!(actual, expected, "mask {mask} {mode:?}");
            let r = report(&b);
            assert_eq!(
                r.outcome,
                if expected.is_empty() {
                    Stop::Empty
                } else {
                    Stop::Witness
                }
            );
            assert_eq!((r.batches, r.flow_bytes), (2, 32));
            let cost = r.leading_seeks + r.counts + r.spoke_seeks;
            if index == 0 {
                scalar = Some(cost);
            } else if index == 1 {
                assert!(cost <= scalar.unwrap());
            }
        }
    }
}

#[test]
fn a_partially_drained_fifo_can_receive_a_late_witness_in_the_same_tier() {
    let text = query(super::BODY);
    for len in [2, 3, 8, 9, 17, 33] {
        let graph = store(&chain(len, true));
        let baseline = evaluate(&graph, &text, &MemoryBudget::new(1 << 20), false);
        assert_eq!(baseline.as_ref().unwrap().1.len(), 2);
        for lanes in [0, 2, 16, usize::MAX] {
            for mode in MODES {
                let b = budget(1 << 20, lanes, u64::MAX, mode);
                assert_eq!(evaluate(&graph, &text, &b, true), baseline);
                let r = report(&b);
                assert_eq!(r.outcome, Stop::Witness);
                assert_eq!((r.vertices, r.batches), (len as u64, len as u64));
                assert_eq!(r.flow_bytes, 16 * lanes.clamp(1, 16) as u64);
            }
        }
    }
}

#[test]
fn scratch_and_frontier_refusals_do_not_publish_a_partial_proof() {
    let text = query(super::BODY);
    let db = store(&chain(17, false));
    for quota in [
        0, 8, 23, 24, 191, 192, 255, 256, 257, 279, 280, 639, 640, 641, 4096,
    ] {
        let old = evaluate(&db, &text, &MemoryBudget::new(quota), false);
        for mode in MODES {
            let b = budget(quota, 16, u64::MAX, mode);
            let result = evaluate(&db, &text, &b, true);
            let r = report(&b);
            let a = b.report().unwrap();
            assert_eq!(r.flow_bytes, if quota >= 256 { 256 } else { 0 });
            assert!(a.peak_reserved_bytes <= quota);
            if quota < 640 {
                assert_eq!(result, old);
                assert_eq!(r.outcome, Stop::Workspace);
                if (8..256).contains(&quota) {
                    assert!(a.refused_bytes >= 256);
                }
            } else {
                assert_eq!(r.outcome, Stop::Empty);
                assert_eq!(r.frontier_bytes, 384);
                assert_eq!(a.peak_reserved_bytes, 640);
                assert_eq!(a.materialized_rows, 0);
                assert!(result.unwrap().1.is_empty());
            }
        }
    }
}

#[test]
fn every_partial_work_grant_falls_back_even_at_the_last_probe() {
    // Two successive gaps have distinct witnesses. The second call
    // may omit the first winner even though it contains the current key.
    let (graph, q) = fixture(&[vec![1, 7], vec![2, 4]], &[vec![3, 4, 8], vec![1, 6, 7]]);
    let old = evaluate(&graph, &q, &MemoryBudget::new(1 << 20), false);
    assert!(old.as_ref().unwrap().1.is_empty());
    for mode in MODES {
        let b = budget(1 << 20, 2, u64::MAX, mode);
        assert_eq!(evaluate(&graph, &q, &b, true), old);
        let r = report(&b);
        assert_eq!(r.outcome, Stop::Empty);
        assert_eq!(r.batches, 2);
        if matches!(mode, Mode::Omit | Mode::Calibrated { .. }) {
            assert!(r.omissions > 0);
        }
        for work in 0..r.work {
            let limit = budget(1 << 20, 2, work, mode);
            assert_eq!(evaluate(&graph, &q, &limit, false), old);
            let cut = report(&limit);
            assert_eq!((cut.work, cut.outcome), (work, Stop::WorkLimit));
        }
    }
}

#[test]
fn no_previous_winner_can_be_omitted_on_a_possible_positive_hit() {
    // The first move consumes 1 and 2. Only the previous winner
    // excludes the next minimum, so another test is mandatory.
    let (db, q) = fixture(&[vec![1, 5], vec![2]], &[vec![3, 6], vec![1, 5]]);
    let mode = Mode::Omit;
    let b = budget(1 << 20, 2, u64::MAX, mode);
    assert!(evaluate(&db, &q, &b, true).unwrap().1.is_empty());
    let r = report(&b);
    assert_eq!((r.outcome, r.omissions, r.spoke_seeks), (Stop::Empty, 0, 4));
}
