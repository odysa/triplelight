//! Compare against explicit triples, including mixed first/second-column
//! probes and reverse motion that invalidates the previous lower bound.
use super::relation::RunMode;
use super::*;

fn check_one(cursor: &mut dyn Probe, rows: &[Row], p: TermId, x: TermId, y: TermId) {
    let root = rows
        .iter()
        .copied()
        .find(|k| k[0] == p && k[1] >= x)
        .map(|k| k[1]);
    let leaves = rows
        .iter()
        .filter(|k| k[0] == p && k[1] == x)
        .map(|k| k[2])
        .collect::<Vec<_>>();
    let leaf = leaves.iter().copied().find(|v| *v >= y);
    assert_eq!(cursor.seek(&[p], x).unwrap(), root);
    assert_eq!(cursor.count(&[p, x]).unwrap(), leaves.len() as u64);
    assert_eq!(cursor.seek(&[p, x], y).unwrap(), leaf);
    assert_eq!(
        cursor.count(&[p, x, y]).unwrap(),
        u64::from(leaves.contains(&y))
    );
    assert_eq!(cursor.seek(&[p, x, y], TermId(0)).unwrap(), None);
    let mut got = Vec::new();
    cursor.visit(&[p, x], &mut |v| got.push(v)).unwrap();
    assert_eq!(got, leaves);
}

#[test]
fn mixed_probes_match_all_small_prefixes_even_after_rewind() {
    let (tmp, triples) = small("rewind");
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    let mut keys = (0..=10).map(id).collect::<Vec<_>>();
    keys.extend([TermId(0), TermId(u64::MAX)]);
    for perm in [Perm::Pso, Perm::Pos] {
        let rows = ordered(&triples, perm);
        for mode in [RunMode::Reuse, RunMode::Finger] {
            let mut probe = mode
                .open(&graph.table, perm == Perm::Pos, &mut |_| true)
                .unwrap();
            assert_eq!(probe.count(&[]).unwrap(), rows.len() as u64);
            assert!(probe.count(&[id(0); 4]).is_err());
            for &p in keys.iter().chain(keys.iter().rev()) {
                let next = rows.iter().find(|row| row[0] >= p).map(|row| row[0]);
                assert_eq!(probe.seek(&[], p).unwrap(), next);
                assert_eq!(
                    probe.count(&[p]).unwrap(),
                    rows.iter().filter(|row| row[0] == p).count() as u64
                );
                for &x in keys.iter().chain(keys.iter().rev()) {
                    for &y in keys.iter().chain(keys.iter().rev()) {
                        check_one(&mut *probe, &rows, p, x, y);
                    }
                }
            }
        }
    }
}

#[test]
fn long_skips_and_predicate_changes_in_both_orientations_are_exact() {
    let mut pairs = (0..513)
        .flat_map(|i| [(0, 3 * i), (i + 1, 767)])
        .collect::<Vec<_>>();
    pairs.sort_unstable();
    let (tmp, triples) = fixture(
        "finger-gaps",
        &[(3, pairs), (7, (17..713).map(|i| (i, i + 1)).collect())],
    );
    let mut graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    graph.run_mode = Some(RunMode::Finger);
    for perm in [Perm::Pso, Perm::Pos] {
        let rows = ordered(&triples, perm);
        let mut tried = 0;
        assert!(
            graph
                .try_probe(perm, &mut |bytes| {
                    tried += 1;
                    assert!(bytes > 0);
                    false
                })
                .is_none()
        );
        assert_eq!(tried, 1);
        let mut cursor = graph.try_probe(perm, &mut |_| true).unwrap();
        let mut random = 127_u64;
        for i in 0..1024 {
            random = random.wrapping_mul(3_117_721).wrapping_add(527);
            let root = match i % 8 {
                0 => 0,
                1 => 767,
                2 => i,
                3 => 1541 - i,
                _ => random % 1546,
            };
            check_one(
                &mut *cursor,
                &rows,
                id([3, 3, 3, 3, 3, 3, 7, 3, 9][(i % 9) as usize]),
                id(root),
                id((random >> 32) % 1551),
            );
        }
    }
}

#[test]
fn gap_endpoints_switches_and_full_u64_rewinds() {
    let (dir, input) = fixture(
        "gap-endpoints",
        &[
            (
                3,
                vec![
                    (0, 20),
                    (2, 0),
                    (2, 4),
                    (2, 20),
                    (2, 40),
                    (18, 20),
                    (40, 20),
                ],
            ),
            (7, vec![(0, 0), (2, 11), (2, 30), (35, 20), (40, 40)]),
        ],
    );
    let graph = IncidenceSnapshot::open(&dir.0).unwrap();
    let top = TermId(u64::MAX);
    for perm in [Perm::Pso, Perm::Pos] {
        let rows = ordered(&input, perm);
        let x = if perm == Perm::Pos { id(20) } else { id(2) };
        for mode in [RunMode::Reuse, RunMode::Finger] {
            let mut probe = mode
                .open(&graph.table, perm == Perm::Pos, &mut |_| true)
                .unwrap();
            // Missing predicates preserve the old cache, real switches replace it.
            for (p, root) in [
                (id(3), x),
                (top, x),
                (id(3), x),
                (id(7), x),
                (id(3), x),
                (id(3), id(1)),
                (id(3), x),
                (id(3), top),
                (id(3), x),
                (id(7), id(0)),
            ] {
                let leaves = rows
                    .iter()
                    .filter(|r| r[0] == p && r[1] == root)
                    .map(|r| r[2])
                    .collect::<Vec<_>>();
                for y in [
                    TermId(0),
                    top,
                    TermId(u64::MAX - 1),
                    id(41),
                    id(40),
                    id(39),
                    id(21),
                    id(20),
                    id(19),
                    id(19),
                    id(15),
                    id(16),
                    id(18),
                    id(3),
                    id(4),
                    id(0),
                    TermId(0),
                    top,
                ] {
                    let want = leaves.iter().copied().find(|&v| v >= y);
                    // Issue the leaf request first. Never prime the root cache.
                    assert_eq!(probe.seek(&[p, root], y).unwrap(), want);
                    assert_eq!(
                        probe.count(&[p, root, y]).unwrap(),
                        u64::from(want == Some(y))
                    );
                    let mut got = Vec::new();
                    probe.visit(&[p, root], &mut |v| got.push(v)).unwrap();
                    assert_eq!(got, leaves);
                    assert_eq!(probe.seek(&[], top).unwrap(), None);
                    assert_eq!(probe.count(&[p, root]).unwrap(), leaves.len() as u64);
                    assert_eq!(probe.seek(&[p, root], y).unwrap(), want);
                }
            }
            // A root miss may never expose its successor's leaves.
            let expected = rows
                .iter()
                .find(|r| r[0] == id(3) && r[1] >= id(1))
                .map(|r| r[1]);
            assert_eq!(probe.seek(&[id(3)], id(1)).unwrap(), expected);
            assert_eq!(probe.seek(&[id(3), id(1)], TermId(0)).unwrap(), None);
        }
    }
}
