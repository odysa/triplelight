//! Evidence of a complete negative proof stays private until the
//! segmented queue and all of its links have been processed.
mod physical;

use super::{BODY, Stop, chain, evaluate, query, report, store};
use triplelight::exec::{ComponentFlow as Flow, MemoryBudget};

fn budget(bytes: u64, work: u64, flow: bool) -> MemoryBudget {
    let b = MemoryBudget::new(bytes).with_accounting();
    if flow {
        b.with_component_flow(17, work, 2, Flow::Calibrated { seed: 0 })
    } else {
        b.with_component_guard(17, work, true)
    }
    .with_component_linear_frontier()
}

#[test]
fn independent_flow_and_index_switches_have_exact_joint_byte_thresholds() {
    let text = query(BODY);
    let db = store(&chain(17, false));
    for flow in [false, true] {
        let target = if flow { 288 } else { 256 };
        for bytes in [
            0,
            7,
            8,
            15,
            16,
            31,
            32,
            47,
            48,
            127,
            128,
            target - 1,
            target,
            target + 1,
        ] {
            let b = budget(bytes, u64::MAX, flow);
            let actual = evaluate(&db, &text, &b, true);
            let r = report(&b);
            let ledger = b.report().unwrap();
            assert!(ledger.peak_reserved_bytes <= bytes);
            if bytes < target {
                assert_eq!(r.outcome, Stop::Workspace);
                assert_eq!(
                    actual,
                    evaluate(&db, &text, &MemoryBudget::new(bytes), false)
                );
            } else {
                assert!(actual.unwrap().1.is_empty());
                assert_eq!(
                    (r.outcome, r.vertices, r.frontier_bytes),
                    (Stop::Empty, 17, 256)
                );
                assert_eq!(r.frontier_bytes + r.flow_bytes, target);
                assert_eq!(ledger.peak_reserved_bytes, target);
                assert_eq!(ledger.materialized_rows, 0);
                assert!(r.relinks >= 15 && r.migrations <= r.relinks);
                assert_eq!(r.probes, 3 * 16 - 2 + r.candidates + r.relinks);
            }
        }
    }
}

#[test]
fn any_earlier_stop_preserves_the_original_bag_even_during_a_split() {
    let text = query(BODY);
    for hit in [true, false] {
        let db = store(&chain(17, hit));
        let control = MemoryBudget::new(1 << 20).with_component_linear_frontier();
        let expected = evaluate(&db, &text, &control, false);
        assert!(control.component_report().is_none());
        assert_eq!(expected.as_ref().unwrap().1.len(), if hit { 2 } else { 0 });
        for flow in [false, true] {
            let full = budget(1 << 20, u64::MAX, flow);
            assert_eq!(evaluate(&db, &text, &full, true), expected);
            let info = report(&full);
            assert_eq!(info.outcome, if hit { Stop::Witness } else { Stop::Empty });
            for work in 0..info.work {
                let b = budget(1 << 20, work, flow);
                assert_eq!(evaluate(&db, &text, &b, work % 2 == 0), expected);
                let cut = report(&b);
                assert_eq!((cut.outcome, cut.work), (Stop::WorkLimit, work));
            }
        }
    }
}

#[test]
fn a_wide_batch_and_repeated_vertices_match_the_tiered_control() {
    for n in [1, 2, 3, 4, 7, 8] {
        let rows: Vec<_> = (0..n).map(|i| vec![i, i + 2, 99]).collect();
        let (db, q) = super::flow::fixture(&rows, &[vec![99], vec![99]]);
        let expected = evaluate(&db, &q, &MemoryBudget::new(1 << 20), false);
        assert_eq!(expected.as_ref().unwrap().1.len(), 2 * n);
        for mode in [
            Flow::Omit,
            Flow::Aligned { width: 1 },
            Flow::Scalar { width: 2 },
        ] {
            let b = MemoryBudget::new(1 << 20)
                .with_component_flow(n + 1, 1 << 20, n, mode)
                .with_component_linear_frontier();
            assert_eq!(evaluate(&db, &q, &b, true), expected);
            let r = report(&b);
            assert_eq!(
                (r.outcome, r.vertices, r.batches),
                (Stop::Witness, (n + 1) as u64, 2)
            );
            assert_eq!(r.frontier_bytes, r.flow_bytes);
        }
    }
}
