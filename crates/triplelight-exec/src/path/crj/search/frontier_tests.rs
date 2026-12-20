use super::*;
use crate::bgp::sorted_probe_tests::Triples;

#[test]
fn an_interruption_cannot_supply_a_penultimate_member() {
    let g = Triples::new(&[[1, 8, 3], [1, 8, 9], [2, 8, 6], [1, 8, 12]]);
    let mut side = Side::new(g.probe(Perm::Pso));
    let mut meter = Meter::default();
    let mut space = Space::new(None, 0, None).unwrap();
    let a = side.open(TermId(1), false, &mut space).unwrap();
    let b = side.open(TermId(2), false, &mut space).unwrap();
    let mut advance = |side: &mut Side<'_>, id| {
        let pair = (side.roots.get(id).root, TermId(4));
        side.step(id, TermId(8), pair, false, &mut meter, &mut space)
            .unwrap()
            .unwrap()
    };
    assert_eq!(advance(&mut side, a), TermId(3));
    assert_eq!(advance(&mut side, b), TermId(6));
    assert_eq!(advance(&mut side, a), TermId(9));
    assert_eq!(side.bracket(a, TermId(6)), None);
    assert_eq!(side.rank(a, TermId(6)), None);
    assert!(!side.has(a, TermId(6)));
    assert!(side.has(b, TermId(6)));
    assert_eq!(advance(&mut side, a), TermId(12));
    assert_eq!(side.bracket(a, TermId(9)), Some(true));
    assert_eq!(side.bracket(a, TermId(10)), Some(false));
    assert_eq!(side.bracket(a, TermId(4)), None);
}

#[test]
fn every_certificate_matches_every_small_gappy_prefix_at_both_id_extremes() {
    for base in [1, u64::MAX - 7] {
        for subset in 1u32..256 {
            let edges = (0..8)
                .filter(|j| subset & (1 << j) != 0)
                .map(|j| [1, 8, base + j])
                .collect::<Vec<_>>();
            let g = Triples::new(&edges);
            let mut side = Side::new(g.probe(Perm::Pso));
            let mut meter = Meter::default();
            let mut space = Space::new(None, 0, None).unwrap();
            let a = side.open(TermId(1), false, &mut space).unwrap();
            for [_, _, last] in edges {
                let pair = (TermId(1), TermId(4));
                assert_eq!(
                    side.step(a, TermId(8), pair, false, &mut meter, &mut space),
                    Some(Some(TermId(last)))
                );
                for key in base..last {
                    let answer = side
                        .bracket(a, TermId(key))
                        .or_else(|| side.rank(a, TermId(key)));
                    if let Some(hit) = answer {
                        assert_eq!(hit, (subset >> (key - base)) & 1 != 0);
                    }
                }
            }
        }
    }
}

#[test]
fn overflow_or_a_bad_prediction_requires_a_real_lookup() {
    let g = Triples::new(&[[1, 8, 1], [1, 8, 2], [1, 8, 3], [1, 8, 4], [1, 8, u64::MAX]]);
    let mut side = Side::new(g.probe(Perm::Pso));
    let mut meter = Meter::default();
    let mut space = Space::new(None, 0, None).unwrap();
    let a = side.open(TermId(1), false, &mut space).unwrap();
    for _ in 0..5 {
        side.step(
            a,
            TermId(8),
            (TermId(1), TermId(4)),
            false,
            &mut meter,
            &mut space,
        )
        .unwrap()
        .unwrap();
    }
    assert_eq!(side.rank(a, TermId(3)), None);
    assert!(side.has(a, TermId(3)));
    assert_eq!(side.rank(a, TermId(u64::MAX - 1)), None);
}
