//! Tiny independent writer for the subset of TLSEG001 used by these tests.
//! No external command, query engine, V5 index or published store is needed.
use super::*;
use std::{fs, path::PathBuf};
use triplelight_rdf::{Literal, NamedNode};

mod cancellation;
mod runs;
mod weighted;

type Row = [TermId; 3];
type Part = (u64, Vec<(u64, u64)>);

fn id(n: u64) -> TermId {
    TermId((id_tag::IRI << 60) + n)
}

// A constant, a unit run, or densely packed deltas.
fn column(out: &mut Vec<u64>, values: &[u64]) {
    let n = values.len() as u64;
    let base = values.iter().copied().min().unwrap_or_default();
    if n >= 2 && values.iter().copied().eq(base..base + n) {
        out.extend([n, base, 65]);
        return;
    }
    let delta = values.iter().copied().max().unwrap_or_default() - base;
    let width = u64::from(64 - delta.leading_zeros());
    out.extend([n, base, width]);
    let mut position = 0u64;
    for &v in values {
        for bit in 0..width {
            if position.is_multiple_of(64) {
                out.push(0);
            }
            *out.last_mut().unwrap() |= (((v - base) >> bit) & 1) << (position % 64);
            position += 1;
        }
    }
}

fn image(parts: &[Part]) -> Vec<u8> {
    let mut out = Vec::<u64>::new();
    let mut catalog = Vec::<u64>::new();
    let mut total = 0;
    for (p, pairs) in parts {
        let start = out.len() as u64 * 8;
        let n = pairs.len() as u64;
        total += n;
        let mut objects: Vec<_> = pairs.iter().map(|&(_, o)| id(o).0).collect();
        objects.sort_unstable();
        objects.dedup();
        let g = objects.len() as u64;
        out.extend([u64::from_le_bytes(*b"TLRECT02"), 1, n, id(*p).0, n, g, 3]);
        let subjects: Vec<_> = pairs.iter().map(|&(s, _)| id(s).0).collect();
        let ordinals: Vec<_> = pairs
            .iter()
            .map(|&(_, o)| objects.binary_search(&id(o).0).unwrap() as u64)
            .collect();
        let mut inverse: Vec<_> = (0..n).collect();
        inverse.sort_by_key(|&i| ordinals[i as usize]);
        let ends: Vec<_> = (0..g)
            .map(|k| inverse.partition_point(|&i| ordinals[i as usize] <= k) as u64)
            .collect();
        if ordinals.is_sorted() {
            inverse.clear();
        }
        column(&mut out, &subjects);
        column(&mut out, &ordinals);
        column(&mut out, &ends);
        column(&mut out, &inverse);
        column(&mut out, &objects);
        column(&mut out, &(0..g).collect::<Vec<_>>());
        column(&mut out, &(1..=g).collect::<Vec<_>>());
        column(&mut out, &[]);
        catalog.extend([id(*p).0, n, start, out.len() as u64 * 8 - start]);
    }
    let offset = out.len() as u64 * 8;
    out.extend(catalog);
    out.extend([
        u64::from_le_bytes(*b"TLSEG001"),
        parts.len() as u64,
        total,
        offset,
    ]);
    out.into_iter().flat_map(u64::to_le_bytes).collect()
}

struct Fixture(PathBuf);
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn fixture(name: &str, parts: &[Part]) -> (Fixture, Vec<Row>) {
    let path = std::env::temp_dir().join(format!("incidence-{name}-{}", std::process::id()));
    fs::create_dir(&path).unwrap();
    let tmp = Fixture(path);
    let mut triples = Vec::new();
    for (p, pairs) in parts {
        for &(s, o) in pairs {
            triples.push([id(s), id(*p), id(o)]);
        }
    }
    let max = triples.iter().flatten().max().copied().unwrap_or(id(0)).0 - id(0).0;
    let terms = (0..=max).map(|i| {
        let name = NamedNode::new(format!("urn:example:{i:05}")).unwrap();
        Ok((id(i), Term::NamedNode(name)))
    });
    let literal = (
        TermId(id_tag::LITERAL << 60),
        Term::Literal(Literal::new_simple_literal("alpha")),
    );
    crate::lazy_dictionary::write_index(
        &tmp.0.join(UNIFIED_FILE),
        Order::Unified,
        terms.chain(std::iter::once(Ok(literal))),
    )
    .unwrap();
    fs::write(tmp.0.join("graph.seg"), image(parts)).unwrap();
    (tmp, triples)
}

fn small(name: &str) -> (Fixture, Vec<Row>) {
    fixture(
        name,
        &[
            (3, vec![(0, 4), (0, 8), (1, 2), (1, 4), (2, 8)]),
            (5, vec![(0, 2), (0, 4), (2, 2), (2, 6)]),
            (7, vec![(0, 4), (1, 6), (2, 8)]),
            (9, vec![(1, 2)]),
        ],
    )
}

fn ordered(triples: &[Row], perm: Perm) -> Vec<Row> {
    let mut expected: Vec<_> = triples.iter().map(|t| perm.order().map(|i| t[i])).collect();
    expected.sort_unstable();
    expected
}

fn collect(batches: impl Iterator<Item = io::Result<TripleBatch>>) -> Vec<Row> {
    let mut rows = Vec::new();
    for result in batches {
        let batch = result.unwrap();
        assert!((1..=4096).contains(&batch.len()));
        assert!(batch.cols.iter().all(|c| c.len() == batch.len()));
        rows.extend((0..batch.len()).map(|i| batch.cols.each_ref().map(|c| c[i])));
    }
    rows
}

#[test]
fn all_six_orders_and_prefix_cuts() {
    let (tmp, triples) = small("prefix");
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    for perm in Perm::ALL {
        let all = ordered(&triples, perm);
        let mut keys: Vec<_> = all.iter().map(|r| r[0]).collect();
        keys.dedup();
        assert_eq!(graph.first_keys(perm).unwrap(), keys);
        let mut prefixes = std::collections::BTreeSet::new();
        for row in &all {
            for n in 0..=3 {
                prefixes.insert(row[..n].to_vec());
                if n != 3 {
                    let mut missing = row[..n].to_vec();
                    missing.push(id(99));
                    prefixes.insert(missing);
                }
            }
        }
        for prefix in prefixes {
            let rows: Vec<_> = all
                .iter()
                .copied()
                .filter(|row| row.starts_with(&prefix))
                .collect();
            assert_eq!(graph.count(perm, &prefix).unwrap(), rows.len() as u64);
            assert_eq!(collect(graph.scan(perm, &prefix)), rows);
            let k = prefix.len();
            for target in (0..=10).map(id).chain([TermId(0), TermId(u64::MAX)]) {
                let after: Vec<_> = rows
                    .iter()
                    .copied()
                    .filter(|row| k == 3 || row[k] >= target)
                    .collect();
                assert_eq!(collect(graph.scan_from(perm, &prefix, target)), after);
                let next = after.first().and_then(|row| row.get(k).copied());
                assert_eq!(graph.seek(perm, &prefix, target).unwrap(), next);
            }
            if let [a, b] = prefix.as_slice() {
                let pair = [*a, *b];
                let mut values = Vec::new();
                let mut probe = graph.probe(perm);
                probe.visit(&pair, &mut |id| values.push(id)).unwrap();
                assert_eq!(values, rows.iter().map(|r| r[2]).collect::<Vec<_>>());
                let n = values.len() as u64;
                let mut seen = Vec::new();
                assert!(
                    graph
                        .visit_tail_ranks(perm, &pair, n, &[0..0, 0..n], &|| {}, &mut |i, id| {
                            seen.push((i, id));
                        })
                        .unwrap()
                );
                for (i, &value) in values.iter().enumerate() {
                    assert_eq!(seen[i], (i as u64, value));
                }
                assert_eq!(seen.len(), values.len());
            }
        }
    }
}

#[test]
fn deep_ranges_cross_batches_and_validate_before_output() {
    let pairs = (0..4097).map(|s| (s, 4)).collect();
    let (tmp, triples) = fixture("deep", &[(3, pairs), (5, vec![(7, 4)])]);
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    for perm in Perm::ALL {
        assert_eq!(collect(graph.scan(perm, &[])), ordered(&triples, perm));
    }
    let prefix = [id(3), id(4)];
    let mut seen = Vec::new();
    let hits = std::cell::Cell::new(0);
    graph
        .visit_tail_ranks(
            Perm::Pos,
            &prefix,
            4097,
            &[0..2, 4095..4097],
            &|| hits.set(hits.get() + 1),
            &mut |i, term| seen.push((i, term)),
        )
        .unwrap();
    assert_eq!(
        seen,
        [(0, id(0)), (1, id(1)), (4095, id(4095)), (4096, id(4096))]
    );
    assert!(hits.get() > 0);
    for (n, intervals) in [
        (4097, [0..8, 7..9]),
        (4097, [0..1, 2..4098]),
        (4096, [0..1, 1..2]),
    ] {
        assert!(
            graph
                .visit_tail_ranks(
                    Perm::Pos,
                    &prefix,
                    n,
                    &intervals,
                    &|| {},
                    &mut |_, _| panic!()
                )
                .is_err()
        );
    }
}

#[test]
fn rejects_invalid_ids_before_rows_escape() {
    let (tmp, _) = fixture("ids", &[(3, vec![(0, 0), (1, 1)])]);
    let path = tmp.0.join("graph.seg");
    let original = fs::read(&path).unwrap();
    // All nonempty columns are unit runs. Edit only their bases or
    // both copies of the predicate. Leave every length and offset valid.
    assert_eq!(original.len(), 248 + 2 * 32);
    let rewrite = |edits: &[(usize, u64)]| {
        let mut bytes = original.clone();
        for &(word, value) in edits {
            bytes[word * 8..word * 8 + 8].copy_from_slice(&value.to_le_bytes());
        }
        fs::write(&path, bytes).unwrap();
    };
    let blank = id_tag::BLANK_NODE << 60;
    let literal = id_tag::LITERAL << 60;
    for p in [0, 3, blank, literal] {
        rewrite(&[(3, p), (31, p)]);
        assert!(
            matches!(IncidenceSnapshot::open(&tmp.0), Err(e) if e.kind() == io::ErrorKind::InvalidData)
        );
    }

    for edit in [
        (8, 0),
        (20, 0),
        (8, literal - 1), // only the last subject is a literal
        (20, id_tag::SCRATCH << 60),
        (20, id_tag::DELTA << 60),
        (20, id_tag::INLINE_INT << 60),
    ] {
        rewrite(&[edit]);
        let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
        for order in [Perm::Pso, Perm::Pos] {
            let mut scan = graph.scan(order, &[id(3)]);
            assert!(matches!(scan.next(), Some(Err(e)) if e.kind() == io::ErrorKind::InvalidData));
            assert!(scan.next().is_none());
        }
    }

    // Test the structural check below dictionary lookup. Both roles
    // allow blank nodes, and the first literal may have payload zero.
    for object in [blank, literal] {
        rewrite(&[(8, blank), (20, object)]);
        let table = relation::Table::open(&path).unwrap();
        assert_eq!(table.get(0).unwrap().pair(false, 0), [blank, object]);
    }
}

#[test]
fn dictionary_and_private_cursor_admission() {
    let (tmp, _) = small("dictionary");
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    assert!(graph.iri_ids_in_text_order());
    let term = Term::NamedNode(NamedNode::new("urn:example:00003").unwrap());
    assert_eq!(graph.lookup(&term).unwrap(), Some(id(3)));
    assert_eq!(graph.resolve(id(3)).unwrap(), term);
    let literal = TermId(id_tag::LITERAL << 60);
    let text = graph.resolve(literal).unwrap().to_string();
    assert_eq!(
        graph.literal_text_bound(&text, false).unwrap(),
        Some(literal)
    );
    assert_eq!(
        graph.literal_text_bound(&text, true).unwrap(),
        Some(TermId((id_tag::LITERAL + 1) << 60))
    );
    let mut seen = Vec::new();
    graph
        .with_terms(&[literal, id(3), literal], &mut |i, value| {
            seen.push((i, value.into_owned()))
        })
        .unwrap();
    seen.sort_by_key(|v| v.0);
    assert_eq!(seen.len(), 3);
    assert_eq!(seen[0].1, seen[2].1);
    assert_eq!(seen[1].1, term);
    assert!(graph.resolve(id(50)).is_err());

    let mut requests = Vec::new();
    assert!(
        graph
            .try_probe(Perm::Pos, &mut |bytes| {
                requests.push(bytes);
                false
            })
            .is_none()
    );
    let mut p = graph
        .try_probe(Perm::Pos, &mut |bytes| {
            requests.push(bytes);
            true
        })
        .unwrap();
    assert_eq!(requests, [std::mem::size_of_val(&*p); 2]);
    assert_eq!(p.count(&[id(3)]).unwrap(), 5);
}

#[test]
fn directional_profiles_share_one_extent() {
    let (tmp, _) = small("profiles");
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    let mut total = 0;
    for (p, rows) in [(3, 5), (5, 4), (7, 3), (9, 1)] {
        let a = graph.prefix_profile(Perm::Pso, &[id(p)]).unwrap();
        let b = graph.prefix_profile(Perm::Pos, &[id(p)]).unwrap();
        assert_eq!(a, b);
        assert_eq!(a.row_bounds(), (rows, rows));
        assert_eq!((a.decoded_rows(), a.blocks()), (rows, 1));
        total += a.local_bytes();
    }
    let bytes = fs::metadata(tmp.0.join("graph.seg")).unwrap().len();
    assert_eq!(total + 5 * 32, bytes);
    assert!(graph.prefix_profile(Perm::Pso, &[id(6)]).is_none());
    assert!(graph.prefix_profile(Perm::Spo, &[id(3)]).is_none());
    assert!(graph.prefix_profile(Perm::Pso, &[id(3), id(0)]).is_none());
}

#[test]
fn empty_image_and_missing_files() {
    let (tmp, _) = fixture("empty", &[]);
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    for perm in Perm::ALL {
        assert_eq!(graph.count(perm, &[]).unwrap(), 0);
        assert_eq!(graph.seek(perm, &[], TermId(0)).unwrap(), None);
        assert!(graph.first_keys(perm).unwrap().is_empty());
        assert!(graph.scan(perm, &[]).next().is_none());
    }
    drop(graph);
    fs::remove_file(tmp.0.join("graph.seg")).unwrap();
    assert!(IncidenceSnapshot::open(&tmp.0).is_err());
}

#[test]
fn late_invalid_relation_fails_and_terminates_the_scan() {
    let (tmp, _) = small("invalid");
    let path = tmp.0.join("graph.seg");
    let mut data = fs::read(&path).unwrap();
    data[0] ^= 1;
    fs::write(path, data).unwrap();
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    // A predicate-restricted lookup should not touch the invalid first predicate.
    assert_eq!(collect(graph.scan(Perm::Pso, &[id(5)])).len(), 4);
    for perm in [Perm::Pso, Perm::Spo] {
        let mut iter = graph.scan(perm, &[]);
        assert!(iter.next().unwrap().is_err());
        assert!(iter.next().is_none());
    }
}
