use super::{packed, Archive, Join, Plan, Traffic, Triple};
use std::{
    collections::{BTreeMap, BTreeSet},
    io::{self, Cursor, Read, Seek, SeekFrom},
};

struct Once<'a> {
    file: Cursor<&'a [u8]>,
    seen: Vec<bool>,
}

impl Read for Once<'_> {
    fn read(&mut self, out: &mut [u8]) -> io::Result<usize> {
        let first = self.file.position() as usize;
        let n = self.file.read(out)?;
        for flag in &mut self.seen[first..first + n] {
            assert!(!*flag, "byte read twice");
            *flag = true;
        }
        Ok(n)
    }
}
impl Seek for Once<'_> {
    fn seek(&mut self, pos: SeekFrom) -> io::Result<u64> {
        self.file.seek(pos)
    }
}

fn check(rows: &[Triple], image: &[u8], s: u64, [p, q, r]: Triple, limit: usize) -> Join {
    let star = |predicate| {
        rows.iter()
            .filter_map(|&[a, b, y]| (a == s && b == predicate).then_some(y))
            .collect::<BTreeSet<_>>()
    };
    let xs = star(p);
    let ys = star(r);
    let mut expected = BTreeMap::<u64, u64>::new();
    for &[x, b, y] in rows {
        if b == q && xs.contains(&x) && ys.contains(&y) {
            *expected.entry(y).or_default() += 1;
        }
    }
    let reference = expected.into_iter().take(limit).collect::<Vec<_>>();
    let run = |mode| {
        let mut source = Once {
            file: Cursor::new(image),
            seen: vec![false; image.len()],
        };
        let mut t = Traffic::default();
        let mut reader = Archive::open(&mut source, &mut t).unwrap();
        let mut got = Vec::new();
        let stats =
            crate::paged::endpoint_counts(&mut reader, s, [p, q, r], mode, &mut t, &mut |y, n| {
                got.push((y, n));
                got.len() < limit
            })
            .unwrap();
        assert_eq!(got, reference);
        assert_eq!(
            t.directory + t.images,
            source.seen.iter().filter(|&&b| b).count() as u64
        );
        assert_eq!(
            t.local.decoded,
            (xs.len() + if p == r { 0 } else { ys.len() }) as u64
        );
        assert!(stats.reused <= stats.saved_leaves && stats.saved_leaves <= stats.anchor_leaves);
        assert!(stats.saved_bytes <= t.images && stats.anchor_leaves <= t.leaves);
        (stats, source.seen)
    };
    let (stats, seen) = run(crate::paged::Witnesses::All);
    let (separate, again) = run(crate::paged::Witnesses::SeparateAnchor);
    assert_eq!(seen, again);
    assert!(separate.saved_bytes <= stats.saved_bytes);
    let self_hits = if !xs.contains(&s) {
        0
    } else if q == r {
        ys.len()
    } else if q == p {
        xs.intersection(&ys).count()
    } else {
        0
    };
    assert_eq!(separate.self_hits, self_hits as u64);
    stats
}

#[test]
fn exhaustive_two_identifier_relations_open_each_byte_once() {
    let id = |bit: u32| if bit & 1 == 0 { 0 } else { u64::MAX };
    let space: Vec<_> = (0..8u32).map(|i| [id(i >> 2), id(i >> 1), id(i)]).collect();
    for mask in 0..256 {
        let rows: Vec<_> = space
            .iter()
            .enumerate()
            .filter_map(|(i, &r)| (mask & (1 << i) != 0).then_some(r))
            .collect();
        for plan in [None, Some(Plan::Online)] {
            let (data, _) = packed(&rows, 2, plan);
            for subject in [0, u64::MAX] {
                for &predicates in &space {
                    check(&rows, &data, subject, predicates, usize::MAX);
                }
            }
        }
    }
}

#[test]
fn split_high_degree_anchors_reuse_candidates_and_defer_nonanchors() {
    let mut rows = Vec::new();
    for s in 0..111u64 {
        for p in 0..5u64 {
            for o in 0..111u64 {
                if s == 0 || (s * p + o + 3 * s) % 53 == 0 {
                    rows.push([s, p, o]);
                }
            }
        }
    }
    for plan in [
        None,
        Some(Plan::Fixed(4)),
        Some(Plan::Known(rows.len() as u64)),
        Some(Plan::Online),
    ] {
        let (data, _) = packed(&rows, 7, plan);
        let stats = check(&rows, &data, 0, [2; 3], usize::MAX);
        assert!(stats.deferred > 0 && stats.reused > 0 && stats.projected > 0);
        for s in [0, 1, 32, 110, u64::MAX] {
            for pqr in [
                [0, 1, 2],
                [1, 2, 1],
                [3, 3, 2],
                [4, 1, 1],
                [0, 5, 2],
                [1, 1, 5],
            ] {
                check(&rows, &data, s, pqr, usize::MAX);
                check(&rows, &data, s, pqr, 1);
            }
        }
    }
}

fn compare_batch(image: &[u8], queries: &[[u64; 4]], stop: usize) {
    use crate::paged::{batch, Batch, Sharing, Witnesses};
    let fresh = || Once {
        file: Cursor::new(image),
        seen: vec![false; image.len()],
    };
    let mut union = vec![false; image.len()];
    let mut reference = Vec::new();
    for (i, &[s, p, q, r]) in queries.iter().enumerate() {
        let mut source = fresh();
        let mut t = Traffic::default();
        let mut reader = Archive::open(&mut source, &mut t).unwrap();
        crate::paged::endpoint_counts(
            &mut reader,
            s,
            [p, q, r],
            Witnesses::SeparateAnchor,
            &mut t,
            &mut |y, n| {
                reference.push((i, y, n));
                true
            },
        )
        .unwrap();
        for (used, local) in union.iter_mut().zip(source.seen) {
            *used |= local;
        }
    }
    reference.truncate(stop);
    let mut limit = u64::MAX;
    let mut direct = 0;
    let mut charged = 0;
    let mut ceiling = 0;
    for mode in [
        Sharing::Pages,
        Sharing::Stars,
        Sharing::Classes,
        Sharing::Cut,
        Sharing::Ranks,
        Sharing::Planes,
        Sharing::Sweep,
        Sharing::Proof,
        Sharing::Admit,
        Sharing::Coalesce,
        Sharing::Hybrid,
    ] {
        let mut source = fresh();
        let mut t = Traffic::default();
        let mut reader = Archive::open(&mut source, &mut t).unwrap();
        let mut got = Vec::new();
        let stats = batch(&mut reader, queries, mode, &mut t, &mut |i, y, n| {
            got.push((i, y, n));
            got.len() < stop
        })
        .unwrap();
        assert_eq!(got, reference);
        assert_eq!(source.seen, union);
        let Batch {
            unique_stars,
            join,
            known_rows,
            cross_hits,
            row_labels,
            column_labels,
            baseline,
            planes,
            budget,
            terminals,
            floor,
            cap,
            measured,
            axis_floor,
            axis_charge,
            leaf_charge,
            ..
        } = stats;
        let price = join.projected + row_labels + column_labels;
        match mode {
            Sharing::Pages | Sharing::Stars => assert_eq!(price, baseline),
            Sharing::Classes => limit = price,
            Sharing::Cut => assert!(price <= baseline.min(limit)),
            Sharing::Ranks => assert_eq!((planes, budget, terminals), (0, 0, 0)),
            Sharing::Planes | Sharing::Sweep => {
                assert!(planes <= budget && budget <= 10 * terminals)
            }
            Sharing::Proof => {
                assert!(measured >= floor && floor >= cap);
                direct = t.local.read_bytes;
                charged = measured;
            }
            Sharing::Admit => {
                assert!(measured <= cap && cap <= floor);
                assert_eq!(direct - charged + measured, t.local.read_bytes);
                assert!(t.local.read_bytes <= direct);
                ceiling = t.local.read_bytes;
            }
            Sharing::Coalesce | Sharing::Hybrid => {
                assert!(axis_charge + leaf_charge <= axis_floor);
                assert!(t.local.read_bytes + axis_floor - axis_charge - leaf_charge <= ceiling);
            }
        }
        assert!(unique_stars <= 2 * queries.len());
        assert!(cross_hits == 0 || known_rows > 0);
        assert!(row_labels >= join.projected && column_labels >= join.projected);
    }
}

#[test]
fn requests_preserve_identity_and_touch_exactly_the_union_of_individual_covers() {
    let mut rows = Vec::new();
    for s in (0..36u64).chain([u64::MAX]) {
        for p in [0, 1, u64::MAX] {
            for o in (0..36u64).chain([u64::MAX]) {
                if (s ^ p ^ o) % 5 < 2 {
                    rows.push([s, p, o]);
                }
            }
        }
    }
    let mut queries = Vec::new();
    for s in (0..14u64).chain([u64::MAX, 0]) {
        for pqr in [[0; 3], [1, 0, 1], [u64::MAX, 0, 1], [0, 19, 1]] {
            queries.push([s, pqr[0], pqr[1], pqr[2]]);
        }
    }
    for plan in [
        None,
        Some(Plan::Online),
        Some(Plan::Known(rows.len() as u64)),
    ] {
        let (data, _) = packed(&rows, 9, plan);
        for n in [1, 5, 64] {
            compare_batch(&data, &queries[..n], usize::MAX);
            compare_batch(&data, &queries[..n], 1);
        }
        let mut t = Traffic::default();
        let mut reader = Archive::open(Cursor::new(data), &mut t).unwrap();
        for n in [0, 65] {
            let result = crate::paged::batch(
                &mut reader,
                &vec![[0; 4]; n],
                crate::paged::Sharing::Stars,
                &mut t,
                &mut |_, _, _| panic!("unexpected answer"),
            );
            assert_eq!(result.is_err(), n > 64);
        }
        assert_eq!(t.leaves, 0);
    }
}
