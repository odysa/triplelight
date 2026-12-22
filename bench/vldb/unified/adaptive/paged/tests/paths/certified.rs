use super::{Archive, Cursor, Expansion, Plan, Proofs, Search, Traffic};
use crate::{
    adaptive::{Access, Compression, Delivery, Policy, Strategy},
    contract::Triple,
    paged::{proved, screened, Estimate, Propagation, Screening},
};

fn image(rows: &[Triple], k: usize, screen: Screening) -> Vec<u8> {
    let policy = Policy {
        strategy: Strategy::Minimum {
            prices: [1; 4],
            policy: Compression::PrivateBoth,
        },
        ..Default::default()
    };
    let mut image = vec![];
    screened(
        rows.iter().copied().map(Ok),
        &mut image,
        k,
        Plan::Known(rows.len() as u64),
        policy,
        screen,
        &mut Estimate::default(),
    )
    .unwrap();
    image
}

fn layers(data: &[u8], roots: &[[u64; 2]], star: bool, mode: Propagation) -> Proofs {
    let result = execute(data, roots, star, mode, None);
    for plan in [
        Delivery::Events,
        Delivery::Segments,
        Delivery::Compact,
        Delivery::Funded,
        Delivery::Classes,
        Delivery::Lanes,
        Delivery::Cover,
    ] {
        let direct = execute(data, roots, star, mode, Some(plan));
        compare(&result, &direct);
        compare(&direct, &result);
    }
    result
}

fn execute(
    data: &[u8],
    roots: &[[u64; 2]],
    star: bool,
    mode: Propagation,
    delivery: Option<Delivery>,
) -> Proofs {
    let request = Search {
        access: Access::Local,
        predicate: 7,
        star,
        serial: false,
        expansion: Expansion::Neighbors,
    };
    let mut t = Traffic::default();
    let mut archive = Archive::open(Cursor::new(data), &mut t).unwrap();
    proved(&mut archive, request, roots, mode, delivery, &mut t).unwrap()
}

fn compare(before: &Proofs, after: &Proofs) {
    assert_eq!(before.accepted, after.accepted);
    assert_eq!(before.claims.digest, after.claims.digest);
    assert_eq!(before.claims.arrivals, after.claims.arrivals);
    assert_eq!(before.rounds.len(), after.rounds.len());
    for (a, b) in before.rounds.iter().zip(&after.rounds) {
        assert_eq!(a.selected, b.selected);
        assert_eq!(a.frontier, b.frontier);
        assert_eq!(a.positions, b.positions);
        assert_eq!(a.reached, b.reached);
        assert_eq!(a.exhausted, b.exhausted);
        assert_eq!(a.inserted, b.inserted);
        assert!(b.bytes <= a.bytes && b.leaves <= a.leaves && b.blocks <= a.blocks);
    }
}

const MODES: [Propagation; 5] = [
    Propagation::Reject,
    Propagation::Occupied,
    Propagation::Cardinality,
    Propagation::Shared,
    Propagation::Siblings,
];

#[test]
fn every_three_vertex_relation_and_duplicate_demand_has_the_same_proof() {
    let ids = [0, 1, u64::MAX];
    let pairs: Vec<_> = (0..9)
        .map(|i| [ids[(i * 5 % 9) / 3], ids[(i * 5) % 3]])
        .chain([[0, 1], [1, 1], [u64::MAX, 0], [0, 1]])
        .collect();
    let mut skip = 0;
    for mask in 0..512 {
        let rows: Vec<_> = (0..9)
            .filter(|&j| mask & (1 << j) != 0)
            .map(|j| [ids[j / 3], 7, ids[j % 3]])
            .collect();
        let packed = image(&rows, 2, Screening::Best);
        for star in [true, false] {
            let mut reference = layers(&packed, &pairs, star, Propagation::Bounds);
            for mode in MODES {
                let next = layers(&packed, &pairs, star, mode);
                compare(&reference, &next);
                skip += next.claims.certain + next.claims.covered;
                reference = next;
            }
        }
    }
    assert!(skip > 0);
}

#[test]
fn mixed_predicate_join_does_not_lend_positive_edges() {
    let ids = [0u64, 2, 19, u64::MAX];
    let mut rows = vec![];
    let mut roots = vec![];
    for x in ids {
        for p in [0u64, 4, 7, 11, u64::MAX] {
            for y in ids {
                if (x ^ p ^ y) % 3 != 1 {
                    rows.push([x, p, y]);
                }
                if p == 7 {
                    roots.push([x, y]);
                }
            }
        }
    }
    for layout in [Screening::Best, Screening::Joint, Screening::Axes] {
        for k in [1, 3, 5, 7, 20] {
            let data = image(&rows, k, layout);
            let mut earlier = layers(&data, &roots, false, Propagation::Bounds);
            for mode in MODES {
                let next = layers(&data, &roots, false, mode);
                compare(&earlier, &next);
                earlier = next;
            }
        }
    }
}

#[test]
fn full_subtrees_can_close_without_any_leaf_read() {
    let rows: Vec<_> = (0..64u64)
        .flat_map(|x| (0..64).map(move |y| [x, 7, y]))
        .collect();
    let roots = [[0, 0], [1, 2], [1, 2], [0, 63], [3, 4], [7, 7], [29, 7]];
    let data = image(&rows, 16, Screening::Best);
    let base = layers(&data, &roots, false, Propagation::Reject);
    let proof = layers(&data, &roots, false, Propagation::Cardinality);
    compare(&base, &proof);
    assert_eq!(proof.accepted, (0..roots.len()).collect::<Vec<_>>());
    assert!(proof.claims.surplus > 0);
    assert!(proof.rounds.iter().all(|r| r.leaves == 0));
    assert!(base.rounds.iter().any(|r| r.leaves > 0));
}

#[test]
fn later_sibling_guarantees_the_only_uncertain_arrivals() {
    let mut rows = vec![[0, 7, 10], [0, 7, 20]];
    let filler = |s: u64, base: u64, n: u64| (0..n).map(move |i| [s, 7, base + i]);
    rows.extend(filler(1, 6000, 126));
    for i in 0..16 {
        rows.push([if i == 3 { 11 } else { 10 }, 7, 1024 + i]);
    }
    rows.extend(filler(12, 2000, 112));
    rows.extend(filler(20, 1024, 16));
    rows.extend(filler(22, 3000, 112));
    for s in 30..34 {
        rows.extend(filler(s, 8000 + 256 * s, 128));
    }
    rows.extend([[80, 7, 5000], [81, 7, 80]]);
    rows.extend(filler(82, 9500, 126));
    rows.sort_unstable();
    assert_eq!(rows.len(), 1024);
    for layout in [Screening::Best, Screening::Axes, Screening::Joint] {
        let data = image(&rows, 16, layout);
        let roots = [[0, 5000]; 3];
        let earlier = layers(&data, &roots, false, Propagation::Shared);
        let lookahead = layers(&data, &roots, false, Propagation::Siblings);
        compare(&earlier, &lookahead);
        assert!(lookahead.accepted.is_empty());
        assert!(lookahead.claims.covered > 0);
        assert!(lookahead.rounds[1].leaves < earlier.rounds[1].leaves);
    }
}
