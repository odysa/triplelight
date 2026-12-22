//! Cursor owner retention is orthogonal to visited-set membership.
use super::{BODY, Stop, chain, evaluate, flow, query, report, store};
use triplelight::exec::{ComponentFlow as Mode, MemoryBudget};

fn policy(
    bytes: u64,
    vertices: usize,
    work: u64,
    lanes: usize,
    mode: Mode,
    linear: bool,
    window: bool,
) -> MemoryBudget {
    let b = MemoryBudget::new(bytes)
        .with_accounting()
        .with_component_flow(vertices, work, lanes, mode);
    let b = if linear {
        b.with_component_linear_frontier()
    } else {
        b
    };
    if window { b.with_component_window() } else { b }
}

#[test]
fn every_lane_capacity_and_one_byte_short_after_clipping() {
    for linear in [false, true] {
        let width = if linear { 16 } else { 24 };
        for depth in [1, 2, 3, 8, 9, 16, 17, 18, 33] {
            let db = store(&chain(depth, false));
            for lanes in [0, 1, 2, 7, 8, 15, 16, usize::MAX] {
                let scratch = 8 * lanes.clamp(1, 16).min(depth) as u64;
                let exact = width * (depth - 1) as u64 + scratch;
                for quota in [0, 7, scratch - 1, scratch, exact - 1, exact] {
                    let text = query(BODY);
                    let b = policy(quota, depth, 1 << 20, lanes, Mode::Omit, linear, true);
                    let actual = evaluate(&db, &text, &b, true);
                    let r = report(&b);
                    let ledger = b.report().unwrap();
                    assert_eq!(r.flow_bytes, if quota >= scratch { scratch } else { 0 });
                    assert!(ledger.peak_reserved_bytes <= quota);
                    assert!(r.window_reads <= r.work);
                    if quota == exact {
                        assert_eq!(r.outcome, Stop::Empty);
                        assert_eq!(ledger.peak_reserved_bytes, exact);
                        assert_eq!(r.window_reads, 2 * (depth - 1) as u64);
                        assert!(actual.unwrap().1.is_empty());
                    } else {
                        assert_eq!(r.outcome, Stop::Workspace);
                        assert_eq!(
                            actual,
                            evaluate(&db, &text, &MemoryBudget::new(quota), false)
                        );
                    }
                }
            }
        }
    }
}

#[test]
fn random_owner_revisits_preserve_all_fallback_cuts() {
    // Independently interleaved repeated keys force non-contiguous
    // cursor advances over two tier boundaries.
    let primary: Vec<Vec<usize>> = (0..17)
        .map(|i| (0..10).map(|j| (17 * i + 13 * j) % 43).collect())
        .collect();
    let fixed = [(0..45).step_by(2).collect(), (1..45).step_by(2).collect()];
    let (db, q) = flow::fixture(&primary, &fixed);
    let expected = evaluate(&db, &q, &MemoryBudget::new(1 << 20), false);
    assert!(expected.as_ref().unwrap().1.is_empty());
    for linear in [false, true] {
        for mode in [
            Mode::Calibrated { seed: 0 },
            Mode::Scalar { width: 2 },
            Mode::Omit,
            Mode::Aligned { width: 1 },
        ] {
            let copied = policy(1 << 20, 18, u64::MAX, 16, mode, linear, false);
            let window = policy(1 << 20, 18, u64::MAX, 16, mode, linear, true);
            assert_eq!(evaluate(&db, &q, &copied, true), expected);
            assert_eq!(evaluate(&db, &q, &window, false), expected);
            let r = report(&window);
            assert_eq!(r.outcome, Stop::Empty);
            assert_eq!(r.window_reads, r.leading_seeks - 1 + 17);
            assert!(r.window_directory > 0);
            let mut control = report(&copied);
            assert_eq!(control.flow_bytes, 2 * r.flow_bytes);
            assert_eq!((control.window_reads, control.window_directory), (0, 0));
            control.flow_bytes = r.flow_bytes;
            control.window_reads = r.window_reads;
            control.window_directory = r.window_directory;
            assert_eq!(control, r);
            if matches!(mode, Mode::Omit) {
                for work in 0..r.work {
                    let b = policy(1 << 20, 18, work, 16, mode, linear, true);
                    assert_eq!(evaluate(&db, &q, &b, true), expected);
                    let cut = report(&b);
                    assert_eq!((cut.work, cut.outcome), (work, Stop::WorkLimit));
                    assert!(cut.window_reads <= cut.work);
                }
            }
        }
    }
}

#[test]
fn a_late_witness_requires_original_multiplicities_in_both_indexes() {
    let primary: Vec<Vec<usize>> = (0..32).map(|i| vec![i, i + 1]).collect();
    let (db, q) = flow::fixture(&primary, &[vec![31], vec![31]]);
    let old = flow::bag(evaluate(&db, &q, &MemoryBudget::new(1 << 20), false));
    assert_eq!(old.len(), 4);
    for linear in [false, true] {
        for width in 1..=16 {
            let b = policy(1 << 20, 33, 1 << 20, width, Mode::Omit, linear, true);
            assert_eq!(flow::bag(evaluate(&db, &q, &b, true)), old);
            let r = report(&b);
            assert_eq!(r.outcome, Stop::Witness);
            assert!(r.window_reads >= 32);
        }
    }
}
