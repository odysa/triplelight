mod degree;
mod join;
#[path = "tests/paths.rs"]
mod paths;
mod screening;
use super::*;
use crate::{
    adaptive::{Policy, Strategy},
    contract::{Size, ORDERS},
};
use std::io::{Cursor, Write};

fn image(rows: &[Triple], cap: usize) -> (Vec<u8>, Size) {
    packed(rows, cap, None)
}

fn packed(rows: &[Triple], cap: usize, plan: Option<Plan>) -> (Vec<u8>, Size) {
    let mut bytes = Vec::new();
    let policy = Policy {
        strategy: Strategy::Anchors,
        ..Policy::default()
    };
    let source = rows.iter().copied().map(Ok);
    let size = if let Some(r) = plan {
        grid(source, &mut bytes, cap, r, policy, |_, _, _| 1)
    } else {
        write(source, &mut bytes, cap, policy, |_, _, _| 1)
    }
    .unwrap();
    assert_eq!(
        size.framing + size.navigation + size.payload + size.replicas,
        bytes.len() as u64
    );
    (bytes, size)
}

fn visit(data: &[u8], query: Query<'_>, cap: usize) -> io::Result<(Vec<Triple>, Traffic)> {
    let mut stats = Traffic::default();
    let mut archive = Archive::open(Cursor::new(data), &mut stats)?;
    let mut result = Vec::new();
    archive.visit(query, &mut stats, &mut |row| {
        result.push(row);
        result.len() < cap
    })?;
    Ok((result, stats))
}

#[test]
fn carry_boundaries_partial_subtrees_and_page_skips_are_exact() {
    let rows: Vec<_> = (0..4097u64).map(|i| [i, i % 113, u64::MAX - i]).collect();
    for n in [0, 1, 2, 63, 64, 65, 127, 128, 129, 4095, 4096, 4097] {
        let (data, _) = image(&rows[..n], 1);
        let range = Query::new(ORDERS[0], &[], 0, None).unwrap();
        let (got, t) = visit(&data, range, usize::MAX).unwrap();
        assert_eq!(got, rows[..n]);
        let mut directory = 28u64;
        let mut count = n as u64;
        while count > 1 {
            directory += count * 56;
            count = count.div_ceil(64);
            directory += 8 * count;
        }
        assert_eq!(t.leaves, n as u64);
        assert_eq!(t.directory, directory);
        assert_eq!(t.images + t.directory, data.len() as u64);
        if n > 0 {
            let (_, early) = visit(&data, range, 1).unwrap();
            assert_eq!(early.leaves, 1);
            for &r in &[rows[0], rows[n / 2], rows[n - 1]] {
                for order in [ORDERS[0], ORDERS[4], ORDERS[5]] {
                    let prefix = [r[order[0]], r[order[1]]];
                    let q = Query::new(order, &prefix, 0, None).unwrap();
                    let (answer, charged) = visit(&data, q, 1).unwrap();
                    assert_eq!(answer, vec![r]);
                    assert_eq!(charged.leaves, 1);
                }
            }
        }
    }
}

#[test]
fn ordered_prefixes_intervals_and_split_subjects_in_all_six_orders() {
    let mut rows = Vec::new();
    for s in [0, 1, 7, u64::MAX] {
        for p in [0, 9, u64::MAX] {
            for o in (0..23).chain([u64::MAX]) {
                if (s ^ p ^ o) % 7 != 2 {
                    rows.push([s, p, o]);
                }
            }
        }
    }
    for (cap, r) in [1, 5, 64, rows.len() + 1].into_iter().flat_map(|k| {
        [
            None,
            Some(Plan::Fixed(4)),
            Some(Plan::Online),
            Some(Plan::Known(rows.len() as u64)),
            Some(Plan::Bounded(None)),
            Some(Plan::Elastic(None)),
            Some(Plan::Overlap(None)),
            Some(Plan::Overlap(Some(rows.len() as u64))),
            Some(Plan::Elastic(Some(rows.len() as u64))),
            Some(Plan::Bounded(Some(rows.len() as u64))),
        ]
        .map(|r| (k, r))
    }) {
        let (data, _) = packed(&rows, cap, r);
        for order in ORDERS {
            for len in 0..=3 {
                for r in [[0, 0, 0], [7, 9, 4], [5, 3, 2], [u64::MAX; 3]] {
                    let key = order.map(|i| r[i]);
                    for (lo, hi) in [(0, None), (3, Some(3)), (0, Some(5)), (u64::MAX, None)] {
                        let query = Query::new(order, &key[..len], lo, hi).unwrap();
                        let mut expected: Vec<_> = rows
                            .iter()
                            .copied()
                            .filter(|r| {
                                let k = order.map(|i| r[i]);
                                k[..len] == key[..len]
                                    && (len == 3 || (k[len] >= lo && hi.is_none_or(|b| k[len] < b)))
                            })
                            .collect();
                        expected.sort_unstable_by_key(|row| order.map(|i| row[i]));
                        let (actual, _) = visit(&data, query, usize::MAX).unwrap();
                        assert_eq!(
                            actual, expected,
                            "{cap} {order:?} {key:?} {len} {lo} {hi:?}"
                        );
                    }
                }
            }
        }
    }
}

#[test]
fn reject_truncation_corruption_invalid_limits_and_failed_streams() {
    let rows = [[0, 1, 2], [1, 0, 0], [1, 2, 3]];
    let (data, _) = image(&rows, 1);
    let scan = Query::new(ORDERS[0], &[], 0, None).unwrap();
    for n in 0..data.len() {
        assert!(visit(&data[..n], scan, usize::MAX).is_err());
        let mut bad = data.clone();
        bad[n] ^= 1;
        assert!(visit(&bad, scan, usize::MAX).is_err());
    }
    let attempt = |input: Vec<io::Result<Triple>>, cap| {
        let mut output = Vec::new();
        let result = write(input, &mut output, cap, Policy::default(), |_, _, _| 1);
        assert!(visit(&output, scan, usize::MAX).is_err());
        result.unwrap_err().kind()
    };
    for cap in [1, 2] {
        for b in [rows[0], rows[1]] {
            assert_eq!(
                attempt(vec![Ok(rows[1]), Ok(b)], cap),
                io::ErrorKind::InvalidData
            );
        }
        assert_eq!(
            attempt(vec![Ok(rows[0]), Err(io::Error::other("source"))], cap),
            io::ErrorKind::Other
        );
    }
    assert_eq!(attempt(vec![], 0), io::ErrorKind::InvalidInput);
    struct Fail;
    impl Write for Fail {
        fn write(&mut self, _: &[u8]) -> io::Result<usize> {
            Err(io::Error::other("destination"))
        }
        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }
    assert!(write(
        rows.into_iter().map(Ok),
        &mut Fail,
        2,
        Policy::default(),
        |_, _, _| 1
    )
    .is_err());
}

#[test]
fn every_resumption_capacity_and_limit_restores_global_order() {
    let mut rows = Vec::new();
    for s in (0..31).chain([u64::MAX]) {
        for p in [0, 7, u64::MAX] {
            for o in (0..8).chain([u64::MAX]) {
                if (s ^ p ^ o) % 5 != 3 {
                    rows.push([s, p, o]);
                }
            }
        }
    }
    for (cap, r) in [7, 23, 64].into_iter().flat_map(|k| {
        [
            None,
            Some(Plan::Fixed(4)),
            Some(Plan::Online),
            Some(Plan::Known(rows.len() as u64)),
            Some(Plan::Bounded(None)),
            Some(Plan::Elastic(None)),
            Some(Plan::Overlap(None)),
            Some(Plan::Overlap(Some(rows.len() as u64))),
            Some(Plan::Elastic(Some(rows.len() as u64))),
            Some(Plan::Bounded(Some(rows.len() as u64))),
        ]
        .map(|r| (k, r))
    }) {
        let (data, _) = packed(&rows, cap, r);
        let leaves = rows.len().div_ceil(cap);
        for order in ORDERS {
            let mut reference = rows.clone();
            reference.sort_unstable_by_key(|r| order.map(|i| r[i]));
            for batch in [1, 2, 3, 7, 16, 65] {
                for stop in [1, cap + 1, rows.len()] {
                    let mut t = Traffic::default();
                    let mut file = Archive::open(Cursor::new(&data), &mut t).unwrap();
                    let q = Query::new(order, &[], 0, None).unwrap();
                    let mut result = Vec::new();
                    file.buffered(q, batch, &mut t, &mut |row| {
                        result.push(row);
                        result.len() < stop
                    })
                    .unwrap();
                    assert_eq!(result, reference[..stop]);
                    assert!(t.schedule.peak_heads <= leaves);
                    assert!(t.schedule.peak_rows <= leaves * batch);
                    assert!(u128::from(t.images) <= t.schedule.upper_bytes);
                    if stop == rows.len() {
                        assert_eq!(t.leaves - t.schedule.reopened, leaves as u64);
                        assert_eq!(
                            t.directory + t.images - t.schedule.repeated_bytes,
                            data.len() as u64
                        );
                        assert_eq!(t.schedule.staged + t.schedule.direct, rows.len() as u64);
                        if batch >= cap {
                            assert_eq!(t.schedule.reopened, 0);
                        }
                    }
                }
            }
        }
    }
}

#[test]
fn grid_validates_input_order_before_repacking_and_checks_dimensions() {
    let attempt = |input: Vec<io::Result<Triple>>, k, r| {
        let mut output = Vec::new();
        grid(
            input,
            &mut output,
            k,
            Plan::Fixed(r),
            Policy::default(),
            |_, _, _| 1,
        )
        .unwrap_err()
        .kind()
    };
    for (k, r) in [
        (0, 1),
        (1, 0),
        (1, 3),
        (usize::MAX, 1),
        (2, 1usize << (usize::BITS - 1)),
    ] {
        assert_eq!(attempt(vec![], k, r), io::ErrorKind::InvalidInput);
    }
    for n in [1, 7, 8, 9, 16] {
        for tail in [[0, 0, 0], [n - 1, 0, 0]] {
            let mut rows: Vec<_> = (0..n).map(|i| Ok([i, 0, 0])).collect();
            rows.push(Ok(tail));
            assert_eq!(attempt(rows, 2, 2), io::ErrorKind::InvalidData);
        }
    }
    assert_eq!(
        attempt(vec![Ok([0; 3]), Err(io::Error::other("source"))], 2, 4),
        io::ErrorKind::Other
    );
    let (empty, _) = packed(&[], 64, Some(Plan::Fixed(8)));
    let q = Query::new(ORDERS[5], &[], 0, None).unwrap();
    let (result, t) = visit(&empty, q, 1).unwrap();
    assert!(result.is_empty() && t.directory == 28);
}

#[test]
fn validate_known_length_and_online_stream_failures() {
    for n in [0u64, 1, 3, 4, 15, 16, 17, 63, 64, 65, 97] {
        let rows = (0..n).map(|i| [i, i % 2, u64::MAX - i]).collect::<Vec<_>>();
        for plan in [
            Plan::Online,
            Plan::Known(n),
            Plan::Bounded(Some(n)),
            Plan::Bounded(None),
            Plan::Elastic(None),
            Plan::Elastic(Some(n)),
            Plan::Overlap(None),
            Plan::Overlap(Some(n)),
        ] {
            let (data, _) = packed(&rows, 4, Some(plan));
            let query = Query::new(ORDERS[0], &[], 0, None).unwrap();
            assert_eq!(visit(&data, query, usize::MAX).unwrap().0, rows);
            let mut input: Vec<_> = rows.iter().copied().map(Ok).collect();
            input.push(Err(io::Error::other("source")));
            assert_eq!(
                grid(
                    input,
                    &mut Vec::new(),
                    4,
                    plan,
                    Policy::default(),
                    |_, _, _| 1
                )
                .unwrap_err()
                .kind(),
                io::ErrorKind::Other
            );
        }
        for expected in [0, n / 2, n + 1, n + 4].into_iter().filter(|m| *m != n) {
            for plan in [
                Plan::Known(expected),
                Plan::Bounded(Some(expected)),
                Plan::Elastic(Some(expected)),
                Plan::Overlap(Some(expected)),
            ] {
                let input = rows.iter().copied().map(Ok);
                let result = grid(
                    input,
                    &mut Vec::new(),
                    4,
                    plan,
                    Policy::default(),
                    |_, _, _| 1,
                );
                assert_eq!(result.unwrap_err().kind(), io::ErrorKind::InvalidData);
            }
        }
    }
}

#[test]
fn vocabulary_boundaries_preserve_tied_point_and_pair_lookups() {
    let mut rows = vec![[u64::MAX; 3]];
    for i in 0..4089u64 {
        rows.push([
            i / 19,
            (i * 11) % 47,
            if i % 5 == 0 { u64::MAX } else { i % 23 },
        ]);
    }
    rows.sort_unstable();
    rows.dedup();
    for plan in [
        Plan::Bounded(None),
        Plan::Bounded(Some(rows.len() as u64)),
        Plan::Elastic(None),
        Plan::Elastic(Some(rows.len() as u64)),
        Plan::Overlap(None),
        Plan::Overlap(Some(rows.len() as u64)),
    ] {
        let (image, _) = packed(&rows, 7, Some(plan));
        for order in ORDERS {
            let mut reference = rows.clone();
            reference.sort_unstable_by_key(|r| order.map(|i| r[i]));
            for example in rows
                .iter()
                .step_by(389)
                .copied()
                .chain([[u64::MAX; 3], [0, u64::MAX, 1]])
            {
                let key = order.map(|i| example[i]);
                for len in [2, 3] {
                    let query = Query::new(order, &key[..len], 0, None).unwrap();
                    let (found, traffic) = visit(&image, query, usize::MAX).unwrap();
                    let expected: Vec<_> = reference
                        .iter()
                        .copied()
                        .filter(|r| order.map(|i| r[i])[..len] == key[..len])
                        .collect();
                    assert_eq!(found, expected);
                    assert_eq!(traffic.schedule.reopened, 0);
                    if len == 3 {
                        assert!(traffic.leaves <= 41)
                    }
                }
            }
        }
        let mut bad = rows.clone();
        bad[98] = bad[97];
        assert_eq!(
            grid(
                bad.into_iter().map(Ok),
                &mut Vec::new(),
                7,
                plan,
                Policy::default(),
                |_, _, _| 1
            )
            .unwrap_err()
            .kind(),
            io::ErrorKind::InvalidData
        );
    }
}

mod atlas;
