//! Standalone executable and test entry point. No production dependencies.
#[path = "mod.rs"]
mod adaptive;
#[path = "../contract.rs"]
mod contract;
#[path = "diagnostics/sweep_check.rs"]
mod sweep_check;
use adaptive::Relation;
use contract::{Index, Work, ORDERS};

fn main() {
    let rows = [[0, 0, u64::MAX], [0, 0, u64::MAX], [1, 0, 3], [1, 1, 4]];
    assert!(sweep_check::verify(&rows));
    let pure = [[0, 0, 0], [0, 0, 7], [1, 0, u64::MAX]];
    let proposal = adaptive::Projection::prepare(&pure, adaptive::Strategy::Occurrences).unwrap();
    assert_eq!(proposal.offer(1).0, [0, 7, u64::MAX]);
    let local = proposal.finish(Some(1));
    assert_eq!(local.count(ORDERS[0], &[1, 0, 2], &mut Work::default()), 1);
    // A pattern without a profitable repair must keep its exact image.
    let [plain, priced, weighted, joint, late, unpacked, minimum, maximal, held] = [
        adaptive::Strategy::Occurrences,
        adaptive::Strategy::Turned(256),
        adaptive::Strategy::Prefixes {
            prices: [1; 4],
            cyclic_only: false,
        },
        adaptive::Strategy::Coalesced {
            prices: [1; 4],
            fee: 1,
            mode: adaptive::Coalescing::Joint,
        },
        adaptive::Strategy::Coalesced {
            prices: [1; 4],
            fee: 1,
            mode: adaptive::Coalescing::AfterPlacement,
        },
        adaptive::Strategy::Coalesced {
            prices: [1; 4],
            fee: 1,
            mode: adaptive::Coalescing::Unpacked,
        },
        adaptive::Strategy::Minimum {
            prices: [1; 4],
            policy: adaptive::Compression::MinBytes,
        },
        adaptive::Strategy::Minimum {
            prices: [1; 4],
            policy: adaptive::Compression::MaxRepeats,
        },
        adaptive::Strategy::Minimum {
            prices: [1; 4],
            policy: adaptive::Compression::KeepOwner,
        },
    ]
    .map(|strategy| {
        let policy = adaptive::Policy {
            strategy,
            ..Default::default()
        };
        let candidate = Relation::with_policy(&pure, policy, |_, _, _| 1);
        assert_eq!(candidate.count(ORDERS[0], &[1], &mut Work::default()), 1);
        let mut image = Vec::new();
        candidate.write(&mut image).unwrap();
        image
    });
    assert_eq!(plain, priced);
    assert_eq!(plain, weighted);
    assert_eq!(plain, joint);
    assert_eq!(plain, late);
    assert_eq!(plain, unpacked);
    assert_eq!(plain, minimum);
    assert_eq!(plain, maximal);
    assert_eq!(plain, held);
    for policy in [
        adaptive::Compression::PrivateLabels,
        adaptive::Compression::PrivateEvents,
        adaptive::Compression::PrivateBoth,
    ] {
        let local = adaptive::Policy {
            strategy: adaptive::Strategy::Minimum {
                prices: [1; 4],
                policy,
            },
            ..Default::default()
        };
        let candidate = Relation::with_policy(&pure, local, |_, _, _| 1);
        let mut image = vec![];
        candidate.write(&mut image).unwrap();
        assert!(image.len() <= minimum.len());
        let reopened = Relation::open(&image).unwrap();
        assert_eq!(reopened.count(ORDERS[0], &[0], &mut Work::default()), 2);
    }
    let relation = Relation::build(&rows);
    let mut bytes = Vec::new();
    relation.write(&mut bytes).unwrap();
    let loaded = Relation::open(&bytes).unwrap();
    for order in [
        adaptive::RunOrder::Stored,
        adaptive::RunOrder::Rotated,
        adaptive::RunOrder::Minimum,
        adaptive::RunOrder::Forward,
        adaptive::RunOrder::Physical,
    ] {
        let mut suffix = Vec::new();
        adaptive::OrderedRequest::new(ORDERS[0], &[], 0, None, Some([0, 0, u64::MAX]))
            .unwrap()
            .visit(
                &bytes,
                &mut Work::default(),
                &mut adaptive::Traversal {
                    order,
                    ..Default::default()
                },
                &mut |row| {
                    suffix.push(row);
                    true
                },
            )
            .unwrap();
        assert_eq!(suffix, rows[2..]);
    }
    for grouping in [
        adaptive::Grouping::Runs,
        adaptive::Grouping::Histogram,
        adaptive::Grouping::Static,
        adaptive::Grouping::Adaptive,
    ] {
        let mut native = adaptive::Natural {
            grouping,
            ..Default::default()
        };
        let margins = Relation::natural_degrees(
            &bytes,
            [Some((0, false)), Some((0, true))],
            &mut Work::default(),
            &mut native,
        )
        .unwrap();
        assert_eq!(margins, [vec![(0, 1), (1, 1)], vec![(3, 1), (u64::MAX, 1)]]);
    }
    let mut work = Work::default();
    println!(
        "{} metered={} bytes={:?}",
        Relation::NAME,
        Relation::METERED,
        loaded.size()
    );
    for order in ORDERS {
        let n = loaded.count(order, &[], &mut work);
        let first = loaded.seek(order, &[], 0, &mut work);
        println!("{order:?} {n} {first:?}");
    }
    let left = (ORDERS[0], [1, 0]);
    let right = (ORDERS[2], [0, 1]);
    loaded.intersect(left, right, &mut work, &mut |_| true);
    assert_eq!(loaded.intersect_count(left, right, &mut work), 1);
    assert_eq!(loaded.aggregate(1, [0, 0, 0], &mut work), 0);
    let owners = adaptive::Owners::new(
        [(0, &[0, 1][..], &[3, u64::MAX][..])].into_iter(),
        &mut work,
    );
    let view = loaded.rectangle(0, &mut work).unwrap();
    let mut marginal = Vec::new();
    view.degrees(true, &mut work, |label, n| marginal.push((label, n)));
    assert_eq!(marginal, [(3, 1), (u64::MAX, 1)]);
    let mut found = 0;
    let projected = owners.project(&view, true, view.can_sweep(), &mut work, |_, mask, n| {
        assert_eq!(mask, 1);
        found += n;
    });
    assert_eq!(found, 2);
    assert_eq!(
        (projected.calls, projected.rows, projected.columns),
        (1, 2, 2)
    );
    assert_eq!(
        (projected.terminals, projected.planes, projected.budget),
        (0, 0, 0)
    );
    let mut repeated = 0;
    let shared = owners.bounded(
        &view,
        1,
        [0, u64::MAX],
        Some(bytes.len() as u64),
        &mut work,
        |_, m, n| {
            assert_eq!(m, 1);
            repeated += n;
        },
    );
    assert_eq!(found, repeated);
    assert!(shared.axis_charge + shared.leaf_charge <= shared.axis_floor);
    let frontier = [[(0, 1)].into(), [(3, 2)].into()];
    for mode in [
        adaptive::Expansion::Neighbors,
        adaptive::Expansion::Split,
        adaptive::Expansion::Exact,
        adaptive::Expansion::Density,
    ] {
        let mut discovered = Default::default();
        let mut cost = adaptive::Flow::default();
        loaded.expand(0, &frontier, mode, &mut work, &mut cost, &mut discovered);
        assert_eq!(discovered, [[(u64::MAX, 1)].into(), [(1, 2)].into()]);
    }
    for plan in [
        adaptive::Delivery::Events,
        adaptive::Delivery::Segments,
        adaptive::Delivery::Compact,
        adaptive::Delivery::Funded,
        adaptive::Delivery::Classes,
        adaptive::Delivery::Lanes,
        adaptive::Delivery::Cover,
    ] {
        let mut out = Default::default();
        let request = adaptive::Exchange {
            plan,
            predicate: 0,
            front: &frontier,
            active: [1, 2],
            out: &mut out,
        };
        Relation::transmit(&bytes, request, &mut work, &mut adaptive::Totals::default()).unwrap();
        assert_eq!(out, [[(u64::MAX, 1)].into(), [(1, 2)].into()]);
    }
    for access in [
        adaptive::Access::Local,
        adaptive::Access::Handles,
        adaptive::Access::Links,
        adaptive::Access::Paid(80),
    ] {
        let mut registry = adaptive::Registry::new(0, adaptive::Expansion::Neighbors, access);
        let leaf: adaptive::Stored = registry
            .store(Relation::open(&bytes).unwrap(), &mut work)
            .unwrap();
        let mut out = Default::default();
        let mut cost = adaptive::Flow::default();
        registry
            .expand(
                std::iter::once(&leaf),
                &frontier,
                &mut work,
                &mut cost,
                &mut out,
            )
            .unwrap();
        assert_eq!(out, [[(u64::MAX, 1)].into(), [(1, 2)].into()]);
        let receipt: adaptive::Residency = registry.receipt();
        assert_eq!(
            receipt.retained,
            if matches!(access, adaptive::Access::Local | adaptive::Access::Paid(_)) {
                0
            } else {
                2
            }
        );
    }
    loaded.endpoint_counts(1, [0, 0, 0], &mut work, |_, _, _| {
        panic!("expected no endpoint")
    });
    assert_eq!(
        loaded.weighted_aggregate(1, [0, 0, 0], &mut work, |_, _| u64::MAX),
        0
    );
    println!("{work:?}");
}
#[cfg(test)]
#[path = "diagnostics/relation.rs"]
mod tests;

#[cfg(test)]
#[path = "../operations.rs"]
mod operations;
#[cfg(test)]
#[path = "../verify.rs"]
mod verify;
#[test]
fn common_relational_oracle() {
    assert_eq!(verify::verify::<Relation>(), 262);
}
