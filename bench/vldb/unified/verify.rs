//! Independent row oracle. Expected answers come from the generated SPO set,
//! never from another index, its directory or an alternative query plan.
use crate::contract::{Index, Order, Triple, Work, ORDERS};
use crate::operations::{
    aggregate, contains, forward, neighbors, predicates, reverse, scan, triangles,
};
use std::collections::BTreeSet;

fn cases(domain: &[u64]) -> Vec<Triple> {
    let mut rows = Vec::new();
    for &s in domain {
        for &p in domain {
            for &o in domain {
                rows.push([s, p, o]);
            }
        }
    }
    rows
}

fn filtered(
    rows: &[Triple],
    order: Order,
    prefix: &[u64],
    low: u64,
    high: Option<u64>,
) -> Vec<Triple> {
    let mut result: Vec<_> = rows
        .iter()
        .copied()
        .filter(|t| {
            let key = order.map(|i| t[i]);
            key.starts_with(prefix)
                && key
                    .get(prefix.len())
                    .is_none_or(|&x| x >= low && high.is_none_or(|hi| x < hi))
        })
        .collect();
    result.sort_by_key(|row| order.map(|i| row[i]));
    result
}

fn check<T: Index>(index: &T, rows: &[Triple], probes: &[Triple]) {
    let mut work = Work::default();
    for order in ORDERS {
        let mut keys = BTreeSet::from([Vec::new()]);
        for row in probes {
            let key = order.map(|j| row[j]);
            for n in 1..=3 {
                keys.insert(key[..n].to_vec());
            }
        }
        for prefix in keys {
            let initial = filtered(rows, order, &prefix, 0, None);
            assert_eq!(
                index.count(order, &prefix, &mut work),
                initial.len() as u64,
                "{} {order:?} {prefix:?}",
                T::NAME
            );
            for (lo, hi) in [
                (0, None),
                (0, Some(0)),
                (0, Some(1)),
                (1, None),
                (2, Some(1)),
                (u64::MAX, None),
                (1, Some(u64::MAX)),
            ] {
                if prefix.len() == 3 && (lo, hi) != (0, None) {
                    continue;
                }
                let want = filtered(rows, order, &prefix, lo, hi);
                let mut got = Vec::new();
                index.visit(order, &prefix, lo, hi, &mut work, &mut |row| {
                    got.push(row);
                    true
                });
                assert_eq!(got, want, "{} {order:?} {prefix:?} {lo} {hi:?}", T::NAME);
                if hi.is_none() {
                    let row = index.seek(order, &prefix, lo, &mut work);
                    assert_eq!(row, want.first().copied(), "{} seek", T::NAME);
                    let mut early = Vec::new();
                    index.visit(order, &prefix, lo, None, &mut work, &mut |r| {
                        early.push(r);
                        false
                    });
                    assert_eq!(
                        early,
                        &want[..1.min(want.len())],
                        "{} stopped late",
                        T::NAME
                    );
                }
            }
        }
    }
    for &row in probes {
        assert_eq!(contains(index, row, &mut work), rows.contains(&row));
        for mask in 0..8 {
            let pattern = std::array::from_fn(|i| (mask & (1 << i) != 0).then_some(row[i]));
            let want: Vec<_> = rows
                .iter()
                .copied()
                .filter(|t| (0..3).all(|i| mask & (1 << i) == 0 || row[i] == t[i]))
                .collect();
            let mut got = Vec::new();
            scan(index, pattern, &mut work, &mut |t| {
                got.push(t);
                true
            });
            got.sort_unstable();
            assert_eq!(got, want, "{} {pattern:?}", T::NAME);
        }
        let [s, p, o] = row;
        for left in [forward(s, p), reverse(o, p), predicates(s, o)] {
            let tail = |posting: (Order, [u64; 2])| -> Vec<u64> {
                let (ord, [x, y]) = posting;
                let mut v: Vec<_> = rows
                    .iter()
                    .filter(|t| t[ord[0]] == x && t[ord[1]] == y)
                    .map(|t| t[ord[2]])
                    .collect();
                v.sort_unstable();
                v
            };
            let lhs = tail(left);
            let mut actual = Vec::new();
            neighbors(index, left, &mut work, &mut |id| {
                actual.push(id);
                true
            });
            assert_eq!(actual, lhs);
            for right in [left, reverse(s, p), forward(o, s), predicates(o, s)] {
                let rhs = tail(right);
                let want: Vec<_> = lhs
                    .iter()
                    .copied()
                    .filter(|x| rhs.binary_search(x).is_ok())
                    .collect();
                let mut got = Vec::new();
                index.intersect(left, right, &mut work, &mut |v| {
                    got.push(v);
                    true
                });
                assert_eq!(want, got, "{} intersection", T::NAME);
                assert_eq!(
                    index.intersect_count(left, right, &mut work),
                    got.len() as u64
                );
                let mut early = Vec::new();
                index.intersect(left, right, &mut work, &mut |v| {
                    early.push(v);
                    false
                });
                assert_eq!(
                    early,
                    &want[..1.min(want.len())],
                    "{} intersection short circuit",
                    T::NAME
                );
            }
        }
        for &start in &[s, p, o] {
            let mut expected = Vec::new();
            for &[a, b, x] in rows {
                if a != start || b != s {
                    continue;
                }
                for &[c, d, y] in rows {
                    if c == x && d == p && rows.binary_search(&[start, o, y]).is_ok() {
                        expected.push((x, y));
                    }
                }
            }
            let mut got = Vec::new();
            triangles(index, start, row, &mut work, &mut |x, y| {
                got.push((x, y));
                true
            });
            assert_eq!(got, expected, "{} triangle", T::NAME);
            assert_eq!(
                aggregate(index, start, row, &mut work),
                expected.len() as u128
            );
        }
    }
}

/// Repeated input, every Boolean 2×2×2 relation and sparse extreme IDs.
/// Exercise both the original index and a newly deserialized snapshot.
pub fn verify<T: Index>() -> usize {
    let atoms = cases(&[0, 1]);
    let mut datasets = 0;
    for mask in 0..256 {
        let data: Vec<_> = atoms
            .iter()
            .enumerate()
            .filter(|(i, _)| mask & (1 << *i) != 0)
            .map(|(_, r)| *r)
            .collect();
        fixture::<T>(&data, &atoms);
        datasets += 1;
    }
    let boundary = cases(&[0, 1, 257, 1 << 36, u64::MAX]);
    for n in [127, 128, 129, 255, 256, 257] {
        let mut rows = Vec::new();
        for i in 0..n - 2 {
            let j = i as u64;
            rows.push(if i % 2 == 0 {
                [u64::MAX, 1, j]
            } else {
                [j / 3, j % 5, u64::MAX - j]
            });
        }
        rows.extend([[0, 0, 0], [u64::MAX; 3]]);
        rows.sort_unstable();
        let mut probes = boundary.clone();
        probes.extend(rows.iter().step_by(9));
        fixture::<T>(&rows, &probes);
        datasets += 1;
    }
    datasets
}

fn fixture<T: Index>(rows: &[Triple], probes: &[Triple]) {
    let repeated: Vec<_> = rows.iter().flat_map(|t| [*t, *t]).collect();
    let index = T::build(&repeated);
    check(&index, rows, probes);
    let mut image = Vec::new();
    index.write(&mut image).unwrap();
    let bytes = index.size();
    assert_eq!(
        image.len() as u64,
        bytes.payload + bytes.navigation + bytes.replicas + bytes.framing,
        "{} image",
        T::NAME
    );
    drop(index);
    let restored = T::open(&image).unwrap();
    drop(image);
    assert_eq!(restored.size(), bytes);
    check(&restored, rows, probes);
}
