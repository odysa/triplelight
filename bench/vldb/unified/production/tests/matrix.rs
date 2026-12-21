//! Independent set/sort oracle. Never asks a second engine permutation for the expected order.
use production::{
    Independent, Production, Shared,
    contract::{Index, ORDERS, Order, Triple, Work},
};
use std::collections::BTreeSet;

fn matrix<I: Index>(index: &I, rows: &[Triple]) {
    let mut work = Work::default();
    let key = |order: Order, row: Triple| order.map(|i| row[i]);
    for order in ORDERS {
        let mut sorted: Vec<_> = rows.to_vec();
        sorted.sort_unstable_by_key(|r| key(order, *r));
        sorted.dedup();
        let mut prefixes = BTreeSet::new();
        for r in sorted
            .iter()
            .copied()
            .chain([[3, 2, 2], [0; 3], [u64::MAX; 3]])
        {
            for n in 0..=3 {
                prefixes.insert(key(order, r)[..n].to_vec());
            }
        }
        for prefix in prefixes {
            let n = prefix.len();
            let matches: Vec<_> = sorted
                .iter()
                .copied()
                .filter(|r| key(order, *r).starts_with(&prefix))
                .collect();
            assert_eq!(index.count(order, &prefix, &mut work), matches.len() as u64);
            for (lo, hi) in [
                (0, None),
                (1, None),
                (3, Some(4)),
                (4, Some(4)),
                (5, Some(0)),
                (0, Some(u64::MAX)),
                (u64::MAX, None),
                (u64::MAX - 1, None),
            ] {
                if n == 3 && (lo != 0 || hi.is_some()) {
                    continue;
                }
                let expected: Vec<_> = matches
                    .iter()
                    .copied()
                    .filter(|r| {
                        n == 3 || r[order[n]] >= lo && hi.is_none_or(|end| r[order[n]] < end)
                    })
                    .collect();
                let mut got = Vec::new();
                index.visit(order, &prefix, lo, hi, &mut work, &mut |row| {
                    got.push(row);
                    true
                });
                assert_eq!(
                    got,
                    expected,
                    "{} {order:?} {prefix:?} [{lo}, {hi:?})",
                    I::NAME
                );
                if hi.is_none() {
                    assert_eq!(
                        index.seek(order, &prefix, lo, &mut work),
                        expected.first().copied()
                    );
                    let mut first = None;
                    index.visit(order, &prefix, lo, hi, &mut work, &mut |r| {
                        assert!(first.replace(r).is_none());
                        false
                    });
                    assert_eq!(first, expected.first().copied());
                }
            }
        }
    }
    for lhs in ORDERS {
        for rhs in ORDERS {
            let (l, r) = sorted_pair(rows).unwrap_or(([0; 3], [1; 3]));
            let input = |order: Order, row| {
                let [p, q, _] = key(order, row);
                let ids: BTreeSet<_> = rows
                    .iter()
                    .map(|&r| key(order, r))
                    .filter(|a| a[..2] == [p, q])
                    .map(|a| a[2])
                    .collect();
                ((order, [p, q]), ids)
            };
            let (left, a) = input(lhs, l);
            let (right, b) = input(rhs, r);
            let expected: Vec<_> = a.intersection(&b).copied().collect();
            let mut got = Vec::new();
            index.intersect(left, right, &mut work, &mut |id| {
                got.push(id);
                true
            });
            assert_eq!(got, expected);
            assert_eq!(
                index.intersect_count(left, right, &mut work),
                expected.len() as u64
            );
        }
    }
}

fn sorted_pair(rows: &[Triple]) -> Option<(Triple, Triple)> {
    Some((*rows.first()?, *rows.last()?))
}

fn roundtrip<I: Index>(input: &[Triple]) {
    let mut sorted = input.to_vec();
    sorted.sort_unstable();
    let index = I::build(&sorted);
    matrix(&index, &sorted);
    let mut image = Vec::new();
    index.write(&mut image).unwrap();
    let size = index.size();
    assert_eq!(
        image.len() as u64,
        size.payload + size.navigation + size.replicas + size.framing
    );
    drop(index);
    let restored = I::open(&image).unwrap();
    assert_eq!(restored.size(), size);
    matrix(&restored, &sorted);
    assert!(I::open(&image[..image.len() - 1]).is_err());
    assert!(I::open(&image[..63]).is_err());
    image[8] ^= 1;
    assert!(I::open(&image).is_err());
    image[8] ^= 1;
    image.push(0);
    assert!(I::open(&image).is_err());
}

#[test]
fn every_subset_of_an_extreme_domain_roundtrips() {
    let max = u64::MAX;
    let domain = [
        [0, 0, 0],
        [0, 1, max],
        [0, 2, 4],
        [1, 1, 0],
        [1, 1, max],
        [max, max - 1, max],
    ];
    for mask in 0..1 << domain.len() {
        let mut rows = Vec::new();
        for (i, &row) in domain.iter().enumerate() {
            if mask & (1 << i) != 0 {
                rows.extend([row, row]);
            }
        }
        roundtrip::<Production>(&rows);
        roundtrip::<Independent>(&rows);
        roundtrip::<Shared>(&rows);
    }
}

fn check_long<I: Index>(index: &I) {
    let mut work = Work::default();
    for (order, force) in [(ORDERS[3], [1, 4]), (ORDERS[5], [4, 1])] {
        let left = (order, force);
        let right = (ORDERS[3], [2, 5]);
        let mut ids = Vec::new();
        index.intersect(left, right, &mut work, &mut |id| {
            ids.push(id);
            true
        });
        assert_eq!(ids, (512..1536).collect::<Vec<_>>());
        assert_eq!(index.intersect_count(left, right, &mut work), 1024);
        let mut calls = 0;
        index.intersect(left, right, &mut work, &mut |id| {
            calls += 1;
            assert_eq!(id, 512);
            false
        });
        assert_eq!(calls, 1);
    }
    assert!(work.buffered > 0);
}

#[test]
fn cross_frame_membership_and_permutation_twins() {
    let mut rows: Vec<_> = (0..1536)
        .map(|s| [s, 1, 4])
        .chain((512..2048).map(|s| [s, 2, 5]))
        .collect();
    rows.sort_unstable();
    let a = Production::build(&rows);
    let b = Independent::build(&rows);
    let c = Shared::build(&rows);
    assert_eq!(a.projection(), (false, 0));
    assert_eq!(b.projection(), (false, 0));
    assert_eq!(c.projection(), (true, 12));
    check_long(&a);
    check_long(&b);
    check_long(&c);
    if std::env::var("TL_PACKED_TAIL").as_deref() == Ok("full") {
        assert_eq!(a.packed_counts(), (2, 0));
        assert_eq!(b.packed_counts(), (2, 0));
        assert_eq!(c.packed_counts(), (2, 0));
    }
    let mut bytes = Vec::new();
    c.write(&mut bytes).unwrap();
    assert!(Production::open(&bytes).is_err());
    check_long(&Shared::open(&bytes).unwrap());
    assert!(Independent::from_sorted(&[[2, 3, 4], [1, 2, 3]]).is_err());
}
