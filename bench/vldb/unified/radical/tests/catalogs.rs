use super::*;
use reach::ordered::paired::Policy;
use PredicateMode::*;

#[test]
fn all_small_opaque_keys_and_orders() {
    for mask in 0..256 {
        let mut rows = Vec::new();
        for bit in 0..8 {
            if mask & (1 << bit) != 0 {
                let r = [4, 2, 1].map(|x| if x & bit == 0 { 0 } else { u64::MAX });
                rows.extend([r, r]);
            }
        }
        for mode in [Cuts, Sampled, Guarded] {
            let db = Relation::catalogued(&rows, Shape::Runs, Routing::Reverse, mode);
            check_index(&rows, true, roundtrip(db));
        }
    }
}

#[test]
fn routing_and_funded_positive_paths() {
    let p = u64::MAX;
    let rows = [
        [0, 1, 2],
        [0, p, 1],
        [1, p, 0],
        [1, p, 1],
        [1, p, 2],
        [2, 0, p],
        [2, p, 3],
        [4, 13, 11],
    ];
    let endpoints = [(0, 2), (0, 1), (1, 1), (2, 3), (3, 4), (p, 7)];
    // Positive walks reach 0,1,2,3 from 0 or 1, and only 3 from 2.
    for routing in [
        Routing::Reverse,
        Routing::Mirrored,
        Routing::Forward,
        Routing::Grid,
    ] {
        for mode in [Flat, Cuts, Sampled, Guarded] {
            let db = roundtrip(Relation::catalogued(&rows, Shape::Runs, routing, mode));
            let mut w = Work::default();
            let (total, stats) = Policy::Funded
                .plan(true)
                .total(&db, p, &endpoints, &endpoints, 1 << 24, &mut w)
                .unwrap();
            assert_eq!(total, 56);
            if matches!(routing, Routing::Reverse) {
                assert!(stats.funded);
            }
            check_index(&rows, true, db);
        }
    }
}

#[test]
fn flat_images_match_and_guarded_sizes_are_exact() {
    let rows: Vec<_> = (0..3080)
        .map(|s| [s, if s % 11 == 0 { u64::MAX } else { 0 }, s])
        .collect();
    let old = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
    let mut wire = Vec::new();
    old.write(&mut wire).unwrap();
    let standard = Flat.quote(rows.len(), 2, u64::MAX).unwrap().1;
    for mode in [Flat, Cuts, Sampled, Guarded] {
        let db = Relation::catalogued(&rows, Shape::Runs, Routing::Reverse, mode);
        let mut bytes = Vec::new();
        db.write(&mut bytes).unwrap();
        let (choice, charge) = mode.quote(rows.len(), 2, u64::MAX).unwrap();
        assert_eq!(bytes.len() as u64 + standard, wire.len() as u64 + charge);
        if mode == Flat {
            assert_eq!(wire, bytes);
        }
        let parsed = roundtrip(db);
        assert_eq!(choice, parsed.predicate_mode());
        for order in ORDERS {
            assert_eq!(
                visit(&parsed, order, &[], 0, None),
                visit(&old, order, &[], 0, None)
            );
        }
        for marker in [b'A', b'B', b'C', b'Z'] {
            if marker != bytes[3] {
                let mut corrupt = bytes.clone();
                corrupt[3] = marker;
                assert!(Relation::open(&corrupt).is_err());
            }
        }
    }
}
