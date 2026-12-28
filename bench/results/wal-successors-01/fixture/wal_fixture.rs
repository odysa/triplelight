//! Build one durable store per synthetic update history and verify its replay.
use std::collections::BTreeSet;
use std::io::{self, Write};
use std::path::Path;
use std::process::Command;
use triplelight_core::model::{Change, Perm, TermId};
use triplelight_rdf::{NamedNode, Triple};
use triplelight_storage::{
    DiskBase, REQUIRED_ORDERS, Snapshot, disk_index, external_build, store::Store,
};

type Row = (usize, char, usize);

fn term(role: char, rank: usize) -> NamedNode {
    NamedNode::new(format!("urn:bench:{role}:{rank:08}")).unwrap()
}
fn row((x, p, y): Row) -> Triple {
    Triple::new(term('x', x), term(p, 0), term('y', y))
}

fn fixture(kind: &str, n: usize) -> (BTreeSet<Row>, BTreeSet<Row>) {
    let mut before = BTreeSet::new();
    let mut visible = BTreeSet::new();
    // Seed every x and y in the immutable dictionary, independent of the case.
    for i in 0..4 * n {
        visible.insert((0, 'q', i));
    }
    for x in 1..=258 {
        visible.insert((x, 'q', 0));
    }
    before.extend(visible.iter().copied());
    for i in 0..n {
        let y = n + 2 * i;
        let hi = 3 * n + i;
        let r = if kind == "unrelated" { hi } else { y };
        before.insert((0, 'r', r));
        visible.insert((0, 'r', y));
        visible.insert((0, 'p', y));
        let initial = match kind {
            "pristine" | "unrelated" => (0, 'p', y),
            "upper" => (0, 'p', hi),
            "lower" => (0, 'p', i),
            "zip" => (0, 'p', y + 1),
            "tie" => (1, 'p', y),
            "sparse" if i % 32 == 7 => (0, 'p', y + 1),
            "sparse" if i % 32 == 19 => (1, 'p', y),
            "sparse" => (0, 'p', y),
            "skew" => {
                let tail = match i % 64 {
                    0 => 256,
                    9 => 15,
                    _ => 0,
                };
                for x in 1..=tail {
                    before.insert((x, 'p', y));
                    visible.insert((x, 'p', y));
                }
                match i % 64 {
                    0 | 9 => (258, 'p', y),
                    15 | 39 => (0, 'p', y + 1),
                    _ => (0, 'p', y),
                }
            }
            _ => panic!("unknown fixture"),
        };
        assert!(before.insert(initial));
    }
    assert_eq!(before.len(), visible.len());
    (before, visible)
}

fn build(dir: &Path, before: &BTreeSet<Row>, visible: &BTreeSet<Row>) -> io::Result<()> {
    std::fs::create_dir(dir)?;
    let nt = dir.join("base.nt");
    let mut f = io::BufWriter::new(std::fs::File::create_new(&nt)?);
    for &(x, p, y) in before {
        writeln!(f, "{} {} {} .", term('x', x), term(p, 0), term('y', y))?;
    }
    f.flush()?;
    drop(f);
    disk_index::set_cache_budget_mb(64)?;
    external_build::set_kept_orders(REQUIRED_ORDERS)?;
    external_build::force_external_build();
    external_build::set_build_budget_mb(128)?;
    let s = Store::open_with(dir.join("db"), Some(&nt), Box::new(DiskBase { workers: 1 }))?;
    let old = s.snapshot();
    let changes: Vec<_> = before
        .difference(visible)
        .map(|&r| (Change::Delete, row(r)))
        .chain(
            visible
                .difference(before)
                .map(|&r| (Change::Insert, row(r))),
        )
        .collect();
    if !changes.is_empty() {
        assert_eq!(s.commit(&changes)?, changes.len());
    }
    assert_eq!(s.snapshot().delta_len(), changes.len());
    assert_eq!(old.delta_len(), 0);
    verify_rows(old.as_ref(), before)?;
    verify_rows(s.snapshot().as_ref(), visible)?;
    Ok(())
}

fn id(s: &dyn Snapshot, r: char, i: usize) -> io::Result<TermId> {
    s.lookup(&term(r, i).into())?
        .ok_or_else(|| io::Error::other("missing IRI"))
}

fn increasing(ids: &[TermId]) -> bool {
    ids.windows(2).all(|a| a[0] < a[1])
}

fn verify_rows(s: &dyn Snapshot, rows: &BTreeSet<Row>) -> io::Result<()> {
    let mut oracle = Vec::new();
    for &(x, p, y) in rows {
        oracle.push([id(s, p, 0)?, id(s, 'y', y)?, id(s, 'x', x)?]);
    }
    oracle.sort_unstable();
    let mut actual = Vec::new();
    for batch in s.scan(Perm::Pos, &[]) {
        let b = batch?;
        for i in 0..b.cols[0].len() {
            actual.push([b.cols[0][i], b.cols[1][i], b.cols[2][i]]);
        }
    }
    assert_eq!(oracle, actual);
    Ok(())
}

fn replay(dir: &Path, n: usize, live: &BTreeSet<Row>, changes: usize) -> io::Result<()> {
    let db = Store::open_read_only_with(dir.join("db"), Box::new(DiskBase { workers: 1 }))?;
    let snapshot = db.snapshot();
    assert_eq!(snapshot.base_triples()?, live.len() as u64);
    assert_eq!(snapshot.delta_len(), changes);
    let s = snapshot.as_ref();
    let ys = (0..4 * n)
        .map(|i| id(s, 'y', i))
        .collect::<io::Result<Vec<_>>>()?;
    assert!(increasing(&ys));
    verify_rows(s, live)
}

fn main() -> io::Result<()> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    assert!((1..=2).contains(&args.len()), "usage: wal_fixture NEW_IMAGES");
    let root = Path::new(&args[0]);
    let kinds = [
        "upper", "lower", "zip", "tie", "pristine", "unrelated", "sparse", "skew",
    ];
    let mut cases = Vec::new();
    for kind in kinds {
        let sizes: &[usize] = match kind {
            "upper" | "lower" => &[64, 128, 256, 257, 512, 1024],
            _ => &[128, 257, 1024],
        };
        cases.extend(sizes.iter().map(|&n| (kind, n)));
    }
    assert_eq!(cases.len(), 30);

    // The driver starts one fresh builder at a time. The second argument is
    // the internal case number. No builder reuses another builder's settings.
    if let Some(index) = args.get(1) {
        let i: usize = index.to_str().unwrap().parse().unwrap();
        let (kind, n) = cases[i];
        let dir = root.join(format!("{kind}-{n}"));
        let (before, live) = fixture(kind, n);
        let changes = before.symmetric_difference(&live).count();
        build(&dir, &before, &live)?;
        replay(&dir, n, &live, changes)?;
        println!("{kind}-{n}\t{}\t{changes}", before.len());
        return Ok(());
    }

    std::fs::create_dir(root)?;
    let exe = std::env::current_exe()?;
    println!("case\tbase_rows\tdelta_rows");
    for i in 0..cases.len() {
        let status = Command::new(&exe)
            .env("RAYON_NUM_THREADS", "1")
            .arg(root)
            .arg(i.to_string())
            .status()?;
        if !status.success() {
            return Err(io::Error::other(format!("fixture {i} failed")));
        }
    }
    Ok(())
}
