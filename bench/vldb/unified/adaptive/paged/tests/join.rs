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
