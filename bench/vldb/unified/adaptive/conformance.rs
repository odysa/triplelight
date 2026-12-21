//! Standalone conformance with the same independent fixture oracle as the controls.
#[path = "mod.rs"]
pub mod adaptive;
#[path = "../contract.rs"]
pub mod contract;
#[path = "../operations.rs"]
pub mod operations;
#[path = "../verify.rs"]
pub mod verify;

mod leaf_check;

fn main() {
    let rows = [[0, 9, 0], [0, 9, 1], [2, 9, u64::MAX], [3, 10, 1]];
    assert_eq!(leaf_check::verify(&rows, 2).unwrap().0, 3);
    verify_grouped_projections();
    verify_bidirectional_routes();
    assert_eq!(verify::verify::<adaptive::Relation>(), 262);
}

fn verify_grouped_projections() {
    use adaptive::{Owners, Policy, Relation, Strategy};
    use contract::Work;
    let input = [[0, 9, 4], [0, 9, u64::MAX], [1, 9, 4]];
    let policy = Policy {
        strategy: Strategy::Anchors,
        ..Policy::default()
    };
    let index = Relation::with_policy(&input, policy, |_, _, _| 1);
    let mut w = Work::default();
    let view = index.rectangle(9, &mut w).unwrap();
    assert!(view.can_sweep());
    let tasks = [
        (0, &[0, 1][..], &[4, u64::MAX][..]),
        (1, &[0][..], &[4][..]),
    ];
    let owners = Owners::new(tasks.into_iter(), &mut w);
    for bounded in [false, true] {
        let mut totals = [[0u64; 2]; 2];
        let mut add = |id: u64, mask: u64, count: u64| {
            assert!(id == 4 || id == u64::MAX);
            for (i, row) in totals.iter_mut().enumerate() {
                if mask & (1 << i) != 0 {
                    row[usize::from(id == u64::MAX)] += count;
                }
            }
        };
        if bounded {
            let charge = owners.bounded(&view, 3, [0, u64::MAX], None, &mut w, &mut add);
            assert!(charge.axis_charge <= charge.axis_floor);
        } else {
            let scan = owners.project(&view, true, true, &mut w, &mut add);
            assert!(scan.planes <= scan.budget);
        }
        assert_eq!(totals, [[2, 1], [1, 0]]);
    }
    assert_eq!(w.decoded, 0);
}

fn verify_bidirectional_routes() {
    use adaptive::Relation;
    use contract::{Index, Work};
    let rows = [[0, 0, u64::MAX], [0, 0, u64::MAX], [1, 0, 3], [1, 1, 4]];
    let relation = Relation::build(&rows);
    let mut bytes = Vec::new();
    relation.write(&mut bytes).unwrap();
    let loaded = Relation::open(&bytes).unwrap();
    let mut work = Work::default();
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
}
