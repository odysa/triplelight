//! Real writer + storage contracts + independently generated SPARQL bags.
use std::{
    collections::{BTreeMap, BTreeSet},
    env,
    fs::{self, File},
    io::{self, Write},
    panic::{AssertUnwindSafe, catch_unwind},
    path::{Path, PathBuf},
    process::Command,
};
use triplelight_core::model::{Perm, TermId, TripleBatch, id_tag};
use triplelight_exec::{Options, QueryResult, query_with};
use triplelight_rdf::Term;
use triplelight_storage::{
    Dictionary, DiskSnapshot, IncidenceSnapshot, MemorySnapshot, Snapshot,
    build_disk_snapshot_with_workers,
};

type Key = [TermId; 3];
type Terms = BTreeMap<String, TermId>;

fn numbered(root: &Path, v5: &DiskSnapshot) -> (Terms, Vec<Key>) {
    let mut ids = Terms::new();
    let mut graph = Vec::new();
    let mut record = File::create_new(root.join("terms.tsv")).unwrap();
    // Only obtain IDs from V5. Source triples and permutation logic are independent.
    for line in fs::read_to_string(root.join("graph.tsv")).unwrap().lines() {
        let fields: [&str; 3] = line.split('\t').collect::<Vec<_>>().try_into().unwrap();
        graph.push(fields.map(|text| {
            *ids.entry(text.to_owned()).or_insert_with(|| {
                let term: Term = text.parse().unwrap();
                assert_eq!(text, term.to_string());
                let id = v5.lookup(&term).unwrap().unwrap();
                assert_eq!(v5.resolve(id).unwrap(), term);
                writeln!(record, "{}\t{text}", id.0).unwrap();
                id
            })
        }));
    }
    assert_eq!(ids.values().collect::<BTreeSet<_>>().len(), ids.len());
    graph.sort_unstable();
    assert!(graph.windows(2).all(|w| w[0] < w[1]));
    (ids, graph)
}

fn ordered(graph: &[Key], order: Perm) -> Vec<Key> {
    let mut rows: Vec<_> = graph
        .iter()
        .map(|&[s, p, o]| match order {
            Perm::Spo => [s, p, o],
            Perm::Sop => [s, o, p],
            Perm::Pso => [p, s, o],
            Perm::Pos => [p, o, s],
            Perm::Osp => [o, s, p],
            Perm::Ops => [o, p, s],
        })
        .collect();
    rows.sort_unstable();
    rows
}

fn encoded(graph: &[Key], order: Perm) -> Vec<u8> {
    ordered(graph, order)
        .into_iter()
        .flatten()
        .flat_map(|id| id.0.to_le_bytes())
        .collect()
}

fn build_seg(root: &Path, base: &Path, graph: &[Key]) -> IncidenceSnapshot {
    let dir = root.join("seg");
    fs::create_dir(&dir).unwrap();
    let dict = "dictionary.unified";
    fs::copy(base.join(dict), dir.join(dict)).unwrap();
    assert_eq!(
        fs::read(base.join(dict)).unwrap(),
        fs::read(dir.join(dict)).unwrap()
    );
    let image = dir.join("graph.seg");
    let feed = root.join("pso.le");
    fs::write(&feed, encoded(graph, Perm::Pso)).unwrap();
    for (label, order) in [
        ("build", None),
        ("PSO", Some(Perm::Pso)),
        ("POS", Some(Perm::Pos)),
    ] {
        let mut cmd = Command::new(env::var_os("SEM_WRITER").unwrap());
        cmd.arg("segment");
        if order.is_some() {
            cmd.arg("read").arg(&image).arg(label);
        } else {
            cmd.arg("build")
                .arg(graph.len().to_string())
                .arg(&image)
                .stdin(File::open(&feed).unwrap());
        }
        let result = cmd.output().unwrap();
        fs::write(root.join(format!("writer-{label}.log")), &result.stderr).unwrap();
        fs::write(root.join(format!("writer-{label}.bin")), &result.stdout).unwrap();
        assert!(
            result.status.success(),
            "{label}: {}",
            String::from_utf8_lossy(&result.stderr)
        );
        assert_eq!(
            result.stdout,
            order.map(|p| encoded(graph, p)).unwrap_or_default(),
            "{label}"
        );
    }
    IncidenceSnapshot::open(&dir).unwrap()
}

fn dictionary(view: &impl Dictionary, ids: &Terms) {
    assert!(view.iri_ids_in_text_order());
    let mut before = None;
    for (token, &id) in ids {
        let t: Term = token.parse().unwrap();
        assert_eq!(view.lookup(&t).unwrap(), Some(id));
        assert_eq!(view.resolve(id).unwrap(), t);
        if token.starts_with('<') {
            assert!(before.replace(id).is_none_or(|last| last < id));
        }
    }
    let lit: Vec<_> = ids
        .iter()
        .filter(|(token, _)| token.starts_with('"'))
        .collect();
    for key in lit
        .iter()
        .map(|(token, _)| token.as_str())
        .chain(["", "\"b\"", "z"])
    {
        for strict in [false, true] {
            let expected = lit
                .iter()
                .copied()
                .find_map(|(token, &id)| {
                    (token.as_str() > key || (!strict && token == key)).then_some(id)
                })
                .unwrap_or(TermId((id_tag::LITERAL + 1) << 60));
            assert_eq!(
                view.literal_text_bound(key, strict).unwrap(),
                Some(expected),
                "{key} {strict}"
            );
        }
    }
}

fn flatten(scan: impl Iterator<Item = io::Result<TripleBatch>>) -> Vec<Key> {
    let mut rows = Vec::new();
    for batch in scan {
        let batch = batch.unwrap();
        assert!(batch.cols.iter().all(|col| col.len() == batch.len()));
        rows.extend((0..batch.len()).map(|i| batch.cols.each_ref().map(|col| col[i])));
    }
    rows
}

fn tails(view: &impl Snapshot, perm: Perm, pair: &[TermId; 2], rows: &[Key], seg: bool) {
    let n = rows.len() as u64;
    // Include empty ranges, contiguous cuts and one non-contiguous selection.
    for ranges in [
        vec![0..0, 0..n / 2, n / 2..n],
        vec![0..n / 3, (2 * n).div_ceil(3)..n],
    ] {
        let mut seen = Vec::new();
        let ok = view
            .visit_tail_ranks(perm, pair, n, &ranges, &|| {}, &mut |i, t| {
                seen.push((i, t))
            })
            .unwrap();
        if ok {
            let want: Vec<_> = ranges
                .into_iter()
                .flatten()
                .map(|i| (i, rows[i as usize][2]))
                .collect();
            assert_eq!(seen, want, "{perm:?} {pair:?}");
        } else {
            assert!(!seg && seen.is_empty());
        }
    }
    if seg {
        let mut calls = 0;
        let result =
            view.visit_tail_ranks(perm, pair, n + 1, &[0..n, n..n + 1], &|| {}, &mut |_, _| {
                calls += 1
            });
        assert!(result.is_err() && calls == 0);
    }
}

fn orders(view: &impl Snapshot, graph: &[Key], seg: bool, log: &mut File) {
    let label = if seg { "SEG" } else { "V5" };
    for perm in [
        Perm::Spo,
        Perm::Sop,
        Perm::Pso,
        Perm::Pos,
        Perm::Osp,
        Perm::Ops,
    ] {
        let rows = ordered(graph, perm);
        let mut keys: Vec<_> = rows.iter().map(|r| r[0]).collect();
        keys.dedup();
        assert_eq!(view.first_keys(perm).unwrap(), keys);
        let mut prefixes = BTreeSet::new();
        for r in &rows {
            for n in 0..=3 {
                prefixes.insert(r[..n].to_vec());
            }
        }
        // Missing extensions at each depth, both known IDs and an unknown sentinel.
        for n in 0..3 {
            let prefix = &rows[0][..n];
            let miss = graph
                .iter()
                .flatten()
                .find(|&&id| !rows.iter().any(|r| r.starts_with(prefix) && r[n] == id))
                .unwrap();
            for id in [*miss, TermId(u64::MAX)] {
                let mut key = prefix.to_vec();
                key.push(id);
                assert!(prefixes.insert(key));
            }
        }
        let mut probe = view.probe(perm);
        let mut sought = 0;
        let mut visited = 0;
        for prefix in &prefixes {
            let want: Vec<_> = rows
                .iter()
                .copied()
                .filter(|r| r.starts_with(prefix))
                .collect();
            let n = prefix.len();
            assert_eq!(
                flatten(view.scan(perm, prefix)),
                want,
                "{label} {perm:?} {prefix:?}"
            );
            assert_eq!(
                view.count(perm, prefix).unwrap(),
                want.len() as u64,
                "{label} {perm:?} {prefix:?}"
            );
            assert_eq!(probe.count(prefix).unwrap(), want.len() as u64);
            if n == 3 {
                continue;
            }
            let mid = want.get(want.len() / 2).map_or(TermId(1), |r| r[n]);
            for target in [TermId(u64::MAX), TermId(0), TermId(mid.0 + 1), mid] {
                let suffix = &want[want.partition_point(|r| r[n] < target)..];
                let first = suffix.first().map(|r| r[n]);
                assert_eq!(
                    view.seek(perm, prefix, target).unwrap(),
                    first,
                    "{label} {perm:?} {prefix:?} {target:?}"
                );
                assert_eq!(probe.seek(prefix, target).unwrap(), first);
                assert_eq!(
                    flatten(view.scan_from(perm, prefix, target)),
                    suffix,
                    "{label} {perm:?} {prefix:?} {target:?}"
                );
                sought += 1;
            }
            if let [x, y] = prefix.as_slice() {
                let pair = [*x, *y];
                let mut seen = Vec::new();
                probe.visit(&pair, &mut |k| seen.push(k)).unwrap();
                assert_eq!(seen, want.iter().map(|r| r[2]).collect::<Vec<_>>());
                tails(view, perm, &pair, &want, seg);
                visited += 1;
            }
        }
        writeln!(
            log,
            "{label}\t{perm:?}\t{}\t{sought}\t{visited}",
            prefixes.len()
        )
        .unwrap();
    }
}

fn pages(seg: &IncidenceSnapshot, ids: &Terms, graph: &[Key], root: &Path) {
    let mut log = File::create_new(root.join("pages.tsv")).unwrap();
    let predicate = |name: &str| ids[&format!("<https://example.org/seg/{name}>")];
    for (a, b) in [
        ("p", "p"),
        ("p", "q"),
        ("q", "p"),
        ("outer", "inner"),
        ("inner", "outer"),
        ("p", "ghost"),
        ("ghost", "p"),
    ] {
        let pair = [predicate(a), predicate(b)];
        // Explicit nested loop, without degree summaries or index operations.
        let mut expected = Vec::new();
        for &[s, p, o] in graph {
            if p != pair[0] {
                continue;
            }
            for &[t, q, v] in graph {
                if q == pair[1] && v == o {
                    expected.push([s, o, t]);
                }
            }
        }
        expected.sort_unstable();
        let n = expected.len();
        for (sparse, visit) in [
            IncidenceSnapshot::visit_weighted_pso,
            IncidenceSnapshot::visit_sparse_pso,
        ]
        .into_iter()
        .enumerate()
        {
            for allow in [false, true] {
                for offset in [0, 1, n / 2, n, n + 1, usize::MAX] {
                    for limit in [0, 1, 3, 32] {
                        let mut actual = Vec::new();
                        let mut reservation = None;
                        let page = visit(
                            seg,
                            pair,
                            offset,
                            limit,
                            &mut |size| {
                                assert!(size > 0 && reservation.replace(size).is_none());
                                allow
                            },
                            &|| {},
                            &mut |i, row| {
                                assert_eq!(i, actual.len());
                                actual.push(row);
                            },
                        )
                        .unwrap()
                        .unwrap();
                        let start = offset.min(n);
                        let want = &expected[start..n.min(start + limit)];
                        assert_eq!(actual, want, "{a} {b} {sparse} {allow} {offset} {limit}");
                        assert_eq!((page.rows, page.skipped), (want.len(), start));
                        assert_eq!(page.scratch, reservation.filter(|_| allow).unwrap_or(0));
                        assert_eq!(page.scratch_denied, !allow && reservation.is_some());
                        if a == "outer" && sparse == 1 && offset == 0 && limit == 32 {
                            assert!(reservation.is_some());
                            assert_eq!(page.frontier_rows > 0, allow);
                        }
                        writeln!(log,"{a}\t{b}\t{sparse}\t{allow}\t{offset}\t{limit}\t{}\t{}\t{}\t{}\t{}\t{}",
                            page.rows,page.skipped,page.scratch,page.scratch_denied,page.windows,page.frontier_rows).unwrap();
                    }
                }
            }
        }
    }
}

fn evaluate(view: &impl Snapshot, text: &str, raw: bool, ask: bool) -> (String, Vec<String>) {
    let opts = Options {
        raw_ids: raw,
        ..Options::default()
    };
    let reply = match query_with(view, text, &opts).unwrap() {
        QueryResult::Ids(ids) if raw && !ask => {
            assert_eq!(ids.ids.len(), ids.rows * ids.vars.len());
            ids.decode(view)
        }
        QueryResult::Boolean(value) if ask => return ("ask".into(), vec![value.to_string()]),
        result @ QueryResult::Solutions { .. } if !raw && !ask => result,
        other => panic!("unexpected result {other:?}"),
    };
    let QueryResult::Solutions { vars, rows } = reply else {
        panic!("expected solution rows")
    };
    let columns = vars
        .iter()
        .map(|v| v.as_str())
        .collect::<Vec<_>>()
        .join(",");
    let rows = rows
        .into_iter()
        .map(|row| {
            assert_eq!(row.len(), vars.len());
            row.into_iter()
                .map(|cell| cell.map_or_else(|| "-".to_owned(), |t| t.to_string()))
                .collect::<Vec<_>>()
                .join("\t")
        })
        .collect();
    (columns, rows)
}

fn queries(view: &impl Snapshot, backend: &str, oracle: &str, log: &mut File) -> usize {
    let mut lines = oracle.lines();
    let mut failures = 0;
    while let Some(header) = lines.next() {
        let [name, kind, cols, count, text]: [&str; 5] =
            header.split('\t').collect::<Vec<_>>().try_into().unwrap();
        let count = count.parse::<usize>().unwrap();
        let mut want: Vec<_> = lines.by_ref().take(count).map(str::to_owned).collect();
        assert_eq!(want.len(), count);
        if kind == "bag" {
            want.sort_unstable();
        }
        for (mode, raw) in [("owned", false), ("ids", true)] {
            let result = catch_unwind(AssertUnwindSafe(|| {
                evaluate(view, text, raw, kind == "ask")
            }));
            let (status, actual_cols, actual) = match result {
                Ok((names, rows)) => {
                    let mut sorted = rows.clone();
                    if kind == "bag" {
                        sorted.sort_unstable();
                    }
                    let status = if names == cols && sorted == want {
                        "ok"
                    } else {
                        "wrong"
                    };
                    (status, names, rows)
                }
                Err(_) => ("error", String::new(), Vec::new()),
            };
            if status != "ok" {
                failures += 1;
                eprintln!(
                    "{backend} {mode} {name}: {status}, expected {cols} x{count}, got {actual_cols} x{}",
                    actual.len()
                );
            }
            writeln!(
                log,
                "{backend}\t{mode}\t{name}\t{status}\t{actual_cols}\t{}",
                actual.len()
            )
            .unwrap();
            for row in actual {
                writeln!(log, "{row}").unwrap();
            }
        }
    }
    failures
}

#[test]
fn incidence_semantics() {
    let root = PathBuf::from(env::var_os("SEM_ROOT").unwrap());
    let input = root.join("input.nt");
    let base = root.join("v5");
    build_disk_snapshot_with_workers(&base, Some(&input), 1).unwrap();
    assert_eq!(
        &fs::read(base.join("MANIFEST")).unwrap()[..10],
        b"RDFSNAP6\x1d\x00"
    );
    for name in ["spo", "pso", "pos", "osp"] {
        assert_eq!(&fs::read(base.join(name)).unwrap()[..8], b"RDFIDX05");
    }
    let v5 = DiskSnapshot::open(&base).unwrap();
    v5.verify().unwrap();
    let (ids, graph) = numbered(&root, &v5);
    let seg = build_seg(&root, &base, &graph);
    let memory = MemorySnapshot::from_ntriples(File::open(input).unwrap()).unwrap();
    dictionary(&v5, &ids);
    dictionary(&seg, &ids);
    let oracle = fs::read_to_string(root.join("oracle.tsv")).unwrap();
    let mut log = File::create_new(root.join("outcomes.tsv")).unwrap();
    let mut failures = queries(&v5, "V5", &oracle, &mut log);
    failures += queries(&seg, "SEG", &oracle, &mut log);
    failures += queries(&memory, "MEM", &oracle, &mut log);
    let mut log = File::create_new(root.join("orders.tsv")).unwrap();
    orders(&v5, &graph, false, &mut log);
    orders(&seg, &graph, true, &mut log);
    pages(&seg, &ids, &graph, &root);
    assert_eq!(failures, 0, "SPARQL failures. See outcomes.tsv");
}
