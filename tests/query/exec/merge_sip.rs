//! Differential disk-read fixture. Run with --nocapture to see PSO read_at
//! calls and bytes on each fresh store open. The OS page cache can be warm.
use std::env;
use std::fmt::Write;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;
use triplelight::exec::{Options, QueryResult, plan_trace, query};
use triplelight::storage::{DiskBase, Snapshot, disk_index};
use triplelight::store::{Store, StoreUpdate};
use triplelight_rdf::Term;

const N: usize = 32_768;
const HOT: usize = 254;
const SPLIT: usize = 20_479;
const HOLE: usize = N - 512;
const DRIVES: [&str; 4] = ["sparse", "spread", "dense", "mixed"];

fn keys(drive: &str) -> Vec<usize> {
    match drive {
        "sparse" => (0..2048).chain(N - 2048..N).collect(),
        // Both sparse and spread have 4096 keys, the same endpoints
        // and 4608 solutions. Spread touches every block.
        "spread" => {
            let mut keys: Vec<_> = (0..N).step_by(8).collect();
            keys[HOT / 8] = HOT;
            *keys.last_mut().unwrap() = N - 1;
            keys
        }
        "dense" => (0..N).collect(),
        // Duplicate input both within and across 8192-row morsels.
        // The two copies of SPLIT see two objects each.
        "mixed" => (0..3)
            .chain(2..4095)
            .chain(16_384..=SPLIT)
            .chain(SPLIT..SPLIT + 8192)
            .collect(),
        _ => unreachable!(),
    }
}

fn build(root: &Path) {
    // The first and last P blocks also contain other predicates at the
    // requested keys. HOT occupies PSO positions 255..=768. Three fences
    // end at HOT, and the next block still contains a hit.
    let mut nt = String::from("<urn:s00000> <urn:a> <urn:poison> .\n");
    for s in 0..N {
        let p = if s == HOLE { "q" } else { "p" };
        writeln!(nt, "<urn:s{s:05}> <urn:{p}> <urn:normal> .").unwrap();
    }
    for j in 0..513 {
        writeln!(nt, "<urn:s{HOT:05}> <urn:p> <urn:x{j}> .").unwrap();
    }
    writeln!(nt, "<urn:s{SPLIT:05}> <urn:p> <urn:alt> .").unwrap();
    writeln!(nt, "<urn:s{:05}> <urn:q> <urn:poison> .", N - 1).unwrap();
    for s in (0..N).step_by(3) {
        writeln!(nt, "<urn:s{s:05}> <urn:t> <urn:yes> .").unwrap();
    }
    for drive in DRIVES {
        let mut prev = None;
        for s in keys(drive) {
            let value = usize::from(prev == Some(s));
            writeln!(nt, "<urn:s{s:05}> <urn:z{drive}> <urn:d{value}> .").unwrap();
            prev = Some(s);
        }
    }
    let src = root.join("base.nt");
    fs::write(&src, nt).unwrap();
    drop(
        Store::open_with(
            root.join("db"),
            Some(&src),
            Box::new(DiskBase { workers: 1 }),
        )
        .unwrap(),
    );
}

type Bag = Vec<(usize, String)>;

fn expected(drive: &str) -> Bag {
    let mut rows = Vec::new();
    for s in keys(drive) {
        if s != HOLE {
            rows.push((s, "urn:normal".to_owned()));
        }
        if s == HOT {
            rows.extend((0..513).map(|j| (s, format!("urn:x{j}"))));
        }
        if s == SPLIT {
            rows.push((s, "urn:alt".to_owned()));
        }
    }
    rows.sort_unstable();
    rows
}

fn answers(snap: &impl Snapshot, text: &str, want: &[(usize, String)]) -> Bag {
    let QueryResult::Solutions { rows, .. } = query(snap, text).unwrap() else {
        panic!("expected SELECT solutions")
    };
    assert_eq!(rows.len(), want.len(), "{text}");
    let got: Bag = rows
        .iter()
        .map(|row| {
            let [Some(Term::NamedNode(s)), Some(Term::NamedNode(o))] = row.as_slice() else {
                panic!("unexpected bindings {row:?}")
            };
            let s = s.as_str().strip_prefix("urn:s").unwrap();
            assert_eq!(s.len(), 5);
            (s.parse().unwrap(), o.as_str().to_owned())
        })
        .collect();
    let mut sorted: Vec<_> = got.iter().collect();
    sorted.sort_unstable();
    for (i, (actual, expected)) in sorted.into_iter().zip(want).enumerate() {
        assert_eq!(actual, expected, "{text} at sorted row {i}");
    }
    got
}

fn explain(snap: &impl Snapshot, text: &str, detail: Option<&str>) {
    let report = plan_trace::explain(snap, text, &Options::default()).unwrap();
    assert!(
        report.split_whitespace().any(|word| word == "access=merge"),
        "{report}"
    );
    let lines: Vec<_> = report
        .lines()
        .filter(|l| l.starts_with("physical merge-sip "))
        .collect();
    let expected = detail.map(|d| format!("physical merge-sip request=fence {d}"));
    assert_eq!(lines.as_slice(), expected.as_deref().as_slice(), "{report}");
}

// Zero-based 256-row PSO blocks. The sparse windows are 0..=10 and
// 122..=130. The first mixed morsel covers 0..=18 and 66..=82. The
// second declines, so it contributes no accepted block counts.
const SPARSE: &str =
    "outcome=accepted accepted=1 declined=0 considered=131 skipped=111 loaded=20 fence_hits=18";
const DENSE: &str =
    "outcome=declined accepted=0 declined=4 considered=0 skipped=0 loaded=0 fence_hits=0";
const MIXED: &str =
    "outcome=mixed accepted=1 declined=1 considered=83 skipped=47 loaded=36 fence_hits=34";
const DECLINED: &str =
    "outcome=declined accepted=0 declined=1 considered=0 skipped=0 loaded=0 fence_hits=0";

fn filters(snap: &impl Snapshot, select: &str) {
    // Keep the two-pattern merge inside the subquery so a correlated
    // existence test cannot be substituted for its second access.
    let check = |filter: &str, keep: fn(usize, &str) -> bool| {
        let text = format!("SELECT ?s ?o WHERE {{ {{ {select} }} {filter} }}");
        let mut want = expected("sparse");
        want.retain(|(s, o)| keep(*s, o));
        answers(snap, &text, &want);
        explain(snap, &text, Some(SPARSE));
    };
    check("FILTER (?o = <urn:normal>)", |_, o| o == "urn:normal");
    check("FILTER EXISTS { ?s <urn:t> <urn:yes> }", |s, _| {
        s.is_multiple_of(3)
    });
    check("FILTER NOT EXISTS { ?s <urn:t> <urn:yes> }", |s, _| {
        !s.is_multiple_of(3)
    });

    // A valid merge on POS has no PSO candidate request.
    let pos = "SELECT ?s ?o WHERE { ?o <urn:zsparse> ?d . ?s <urn:p> ?o }";
    answers(snap, pos, &[]);
    explain(snap, pos, None);

    // The existence test itself is a merge driven by 4096 outer bindings.
    for (prefix, missing) in [("", false), ("NOT ", true)] {
        let text = format!(
            "SELECT ?s ?o WHERE {{ ?s <urn:zsparse> ?o FILTER {prefix}EXISTS {{ ?s <urn:p> ?other }} }}"
        );
        let want: Bag = keys("sparse")
            .into_iter()
            .filter(|&s| (s == HOLE) == missing)
            .map(|s| (s, "urn:d0".to_owned()))
            .collect();
        answers(snap, &text, &want);
        explain(snap, &text, Some(SPARSE));
    }
}

// Project the driver as well as the joined value. A count or a bag that
// hides ?d cannot detect copying the first binding to the second driver.
fn driver_windows(snap: &impl Snapshot) {
    let adjacent = [
        (1, 0, "normal"),
        (2, 0, "normal"),
        (2, 1, "normal"),
        (3, 0, "normal"),
    ];
    let seam = [
        (SPLIT - 1, 0, "normal"),
        (SPLIT, 0, "alt"),
        (SPLIT, 0, "normal"),
        (SPLIT, 1, "alt"),
        (SPLIT, 1, "normal"),
        (SPLIT + 1, 0, "normal"),
    ];
    // 8191 earlier drivers plus 513 extra HOT rows precede the first
    // SPLIT match. Start one row earlier and keep both outside neighbors.
    for (offset, want) in [(1, &adjacent[..]), (8703, &seam[..])] {
        let text = format!(
            "SELECT ?s ?d ?o WHERE {{ {{ SELECT ?s ?d ?o WHERE {{ \
             ?s <urn:zmixed> ?d . ?s <urn:p> ?o }} }} }} \
             ORDER BY ?s ?d ?o LIMIT {} OFFSET {offset}",
            want.len()
        );
        let QueryResult::Solutions { rows, .. } = query(snap, &text).unwrap() else {
            panic!("expected driver bindings")
        };
        assert_eq!(rows.len(), want.len());
        for (row, &(s, d, o)) in rows.iter().zip(want) {
            let expected = [
                format!("urn:s{s:05}"),
                format!("urn:d{d}"),
                format!("urn:{o}"),
            ];
            assert_eq!(row.len(), expected.len());
            for (cell, value) in row.iter().zip(expected) {
                let Some(Term::NamedNode(actual)) = cell else {
                    panic!("unexpected row {row:?}")
                };
                assert_eq!(actual.as_str(), value, "{text}");
            }
        }
        explain(snap, &text, Some(MIXED));
    }
}

// Interrupt the actual disk candidate iterator between batches. No
// timeout or scheduler ordering is involved. The sparse drive has one
// morsel and 20 selected blocks, so a second batch is still pending.
mod cancel_after_batch {
    use super::*;
    use std::io;
    use std::sync::atomic::{AtomicUsize, Ordering};
    use triplelight::exec::{Interrupt, MemoryBudget, QueryErrorKind, query_with};
    use triplelight_core::model::{Perm, TermId, TripleBatch};
    use triplelight_core::storage::{Dictionary, SubjectScan};
    use triplelight_rdf::TermRef;

    struct View<'a> {
        inner: &'a dyn Snapshot,
        stop: Interrupt,
        delivered: AtomicUsize,
    }

    impl Dictionary for View<'_> {
        fn lookup(&self, term: &Term) -> io::Result<Option<TermId>> {
            self.inner.lookup(term)
        }
        fn resolve(&self, id: TermId) -> io::Result<Term> {
            self.inner.resolve(id)
        }
        fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> io::Result<()> {
            self.inner.with_term(id, f)
        }
    }

    impl Snapshot for View<'_> {
        fn scan<'a>(
            &'a self,
            perm: Perm,
            prefix: &[TermId],
        ) -> Box<dyn Iterator<Item = io::Result<TripleBatch>> + 'a> {
            self.inner.scan(perm, prefix)
        }
        fn count(&self, perm: Perm, prefix: &[TermId]) -> io::Result<u64> {
            self.inner.count(perm, prefix)
        }
        fn seek(&self, perm: Perm, prefix: &[TermId], from: TermId) -> io::Result<Option<TermId>> {
            self.inner.seek(perm, prefix, from)
        }
        fn scan_subject_candidates(
            &self,
            predicate: TermId,
            subjects: &mut dyn Iterator<Item = TermId>,
        ) -> Option<SubjectScan<'_>> {
            let mut scan = self.inner.scan_subject_candidates(predicate, subjects)?;
            assert_eq!(scan.selected, 20);
            scan.batches = Box::new(scan.batches.inspect(move |batch| {
                assert!((1..=4096).contains(&batch.as_ref().unwrap().len()));
                self.delivered.fetch_add(1, Ordering::Relaxed);
                self.stop.cancel();
            }));
            Some(scan)
        }
    }

    pub(super) fn check(inner: &impl Snapshot, text: &str) {
        let view = View {
            inner,
            stop: Interrupt::new(),
            delivered: AtomicUsize::new(0),
        };
        let budget = MemoryBudget::new(1 << 20);
        let options = Options {
            memory_budget: Some(&budget),
            interrupt: Some(&view.stop),
            ..Options::default()
        };
        let failure = query_with(&view, text, &options).unwrap_err();
        assert_eq!(failure.kind, QueryErrorKind::Cancelled);
        assert_eq!(view.delivered.load(Ordering::Relaxed), 1);
        assert_eq!(budget.available(), 1 << 20);
    }
}

fn limits(snap: &impl Snapshot, text: &str, expected: usize) {
    use triplelight::exec::{Interrupt, MemoryBudget, QueryErrorKind, query_with};

    let run = |bytes, interrupt: &Interrupt| {
        let budget = MemoryBudget::new(bytes);
        let options = Options {
            memory_budget: Some(&budget),
            interrupt: Some(interrupt),
            ..Options::default()
        };
        let result = query_with(snap, text, &options);
        assert_eq!(budget.available(), bytes);
        result
    };
    let stop = Interrupt::new();
    let QueryResult::Solutions { rows, .. } = run(1 << 20, &stop).unwrap() else {
        unreachable!()
    };
    assert_eq!(rows.len(), expected);
    assert_eq!(
        run(1024, &stop).unwrap_err().kind,
        QueryErrorKind::ResourceLimit
    );
    stop.cancel();
    assert_eq!(
        run(1 << 20, &stop).unwrap_err().kind,
        QueryErrorKind::Cancelled
    );
    cancel_after_batch::check(snap, text);
}

fn measure(db: &Path, stage: &str) {
    let enabled = env::var("TL_MERGE_SIP").as_deref() == Ok("fence");
    for (drive, mut detail) in DRIVES.into_iter().zip([SPARSE, DECLINED, DENSE, MIXED]) {
        let mut want = expected(drive);
        if matches!(stage, "deleted" | "replaced") {
            want.retain(|(s, _)| *s != 0);
            detail = DECLINED;
        }
        if matches!(stage, "inserted" | "replaced") {
            want.push((HOLE, "urn:added".to_owned()));
            want.sort_unstable();
            detail = DECLINED;
        }

        let store = Store::open_read_only_with(db, Box::new(DiskBase { workers: 1 })).unwrap();
        let snap = store.snapshot();
        let text = format!("SELECT ?s ?o WHERE {{ ?s <urn:z{drive}> ?d . ?s <urn:p> ?o }}");

        let before = disk_index::cache_trace_snapshot()[2];
        if stage == "parallel" {
            // Observe the same EXPLAIN call's logical selection and PSO
            // reads. Keep these samples separate from the ordinary query.
            assert!(enabled);
            explain(&*snap, &text, Some(detail));
            let after = disk_index::cache_trace_snapshot()[2];
            eprintln!(
                "sip-explain-io {} {}",
                after[2] - before[2],
                after[3] - before[3]
            );
            answers(&*snap, &text, &want);
            if drive == "mixed" {
                driver_windows(&*snap);
            }
            continue;
        }
        // Trace only the ordinary query. EXPLAIN executes the query again.
        let rows = answers(&*snap, &text, &want);
        let after = disk_index::cache_trace_snapshot()[2];
        let (calls, bytes) = (after[2] - before[2], after[3] - before[3]);
        assert!(calls > 0 && bytes > 0);
        eprintln!("sip-sample {calls} {bytes}");
        explain(&*snap, &text, enabled.then_some(detail));
        if stage != "base" {
            break;
        }
        // Preserve the sequence checked by the parent, including keys
        // split across morsels. The first child supplies the baseline.
        let path = db.with_file_name(format!("order-{drive}"));
        let order = format!("{rows:?}");
        if env::var_os("TL_MERGE_SIP").is_none() {
            fs::write(path, order).unwrap();
        } else {
            assert!(order == fs::read_to_string(path).unwrap(), "{drive} order");
        }
        if drive == "sparse" && enabled {
            limits(&*snap, &text, want.len());
            filters(&*snap, &text);
        }
    }
    if stage == "base" && enabled {
        candidates(db);
    }
}

const CHILD: &str = "TL_TEST_MERGE_SIP_DB";
const STAGE: &str = "TL_TEST_MERGE_SIP_STAGE";
const TEST: &str = "exec::merge_sip::runtime_subjects_preserve_bags_and_skip_blocks";

// Both mode selection and cache tracing are process-global. Only pass
// read-only opens to child processes, even when testing WAL replay.
fn run(db: &Path, mode: &str, stage: &str) -> Vec<[u64; 2]> {
    let mut cmd = Command::new(env::current_exe().unwrap());
    cmd.args(["--exact", TEST, "--nocapture", "--test-threads=1"])
        .env(CHILD, db)
        .env(STAGE, stage)
        .env(
            "RAYON_NUM_THREADS",
            if stage == "parallel" { "4" } else { "1" },
        )
        .env("TRIPLELIGHT_TRACE_BLOCK_CACHE", "1")
        .env_remove("TL_PACKED_BGP")
        .env_remove("TL_MERGE_SIP");
    if mode != "unset" {
        cmd.env("TL_MERGE_SIP", mode);
    }
    let out = cmd.output().unwrap();
    let err = String::from_utf8_lossy(&out.stderr);
    assert!(
        out.status.success(),
        "{mode}/{stage}\n{err}\n{}",
        String::from_utf8_lossy(&out.stdout)
    );
    let marker = if stage == "parallel" {
        "sip-explain-io "
    } else {
        "sip-sample "
    };
    let samples: Vec<_> = err
        .lines()
        .filter_map(|l| l.strip_prefix(marker))
        .map(|pair| {
            let (calls, bytes) = pair.split_once(' ').unwrap();
            [calls.parse().unwrap(), bytes.parse().unwrap()]
        })
        .collect();
    // An incorrect --exact filter succeeds with zero matching tests.
    let all_drives = matches!(stage, "base" | "parallel");
    assert_eq!(samples.len(), if all_drives { DRIVES.len() } else { 1 });
    samples
}

struct Scratch(PathBuf);

impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn runtime_subjects_preserve_bags_and_skip_blocks() {
    if let Some(db) = env::var_os(CHILD) {
        measure(Path::new(&db), &env::var(STAGE).unwrap());
        return;
    }
    let time = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap();
    let id = std::process::id();
    let root = env::temp_dir().join(format!("triplelight-merge-sip-{id}-{}", time.as_nanos()));
    fs::create_dir(&root).unwrap();
    let root = Scratch(root);
    build(&root.0);
    let db = root.0.join("db");
    let off = run(&db, "unset", "base");
    let wrong = run(&db, "fenced", "base");
    let on = run(&db, "fence", "base");
    let parallel = run(&db, "fence", "parallel");
    for (i, drive) in DRIVES.iter().enumerate() {
        let [calls, bytes] = off[i];
        let [new_calls, new_bytes] = on[i];
        eprintln!(
            "merge-sip drive={drive} pso_reads={calls} fence_reads={new_calls} \
             pso_bytes={bytes} fence_bytes={new_bytes}"
        );
        assert_eq!(wrong[i][1], bytes);
        if matches!(*drive, "spread" | "dense") {
            assert_eq!(new_bytes, bytes);
            // These EXPLAIN lines both report loaded=0. The fallback still
            // reads PSO. Concurrent cache misses need not have identical I/O.
            let [reads, bytes] = parallel[i];
            assert!(
                reads > 0 && bytes > 0,
                "{drive} fallback issued no PSO reads"
            );
            eprintln!("sip-declined-io drive={drive} logical_loaded=0 reads={reads} bytes={bytes}");
        } else {
            assert!(new_calls < calls && new_bytes < bytes, "{drive}");
        }
    }

    // Isolate added and removed rows before combining them. Replacing
    // one result with another would pass a count-only check.
    let add = format!("<urn:s{HOLE:05}> <urn:p> <urn:added>");
    for (stage, update, count) in [
        (
            "disjoint",
            "INSERT DATA { <urn:s00000> <urn:q> <urn:new> }".to_owned(),
            1,
        ),
        ("inserted", format!("INSERT DATA {{ {add} }}"), 1),
        (
            "deleted",
            format!("DELETE DATA {{ {add} . <urn:s00000> <urn:p> <urn:normal> }}"),
            2,
        ),
        ("replaced", format!("INSERT DATA {{ {add} }}"), 1),
    ] {
        let writer = Store::open_with(&db, None, Box::new(DiskBase { workers: 1 })).unwrap();
        assert_eq!(writer.update(&update).unwrap(), count);
        drop(writer);
        let _ = run(&db, "fence", stage);
    }
}

// Check the storage contract independently of the merge's equality recheck.
fn candidates(db: &Path) {
    use triplelight::model::{Perm, TermId};
    use triplelight::storage::Dictionary;
    use triplelight_rdf::NamedNode;

    let store = Store::open_read_only_with(db, Box::new(DiskBase { workers: 1 })).unwrap();
    let snap = store.snapshot();
    let id = |name: &str| {
        let term = Term::NamedNode(NamedNode::new(format!("urn:{name}")).unwrap());
        snap.lookup(&term).unwrap().unwrap()
    };
    let subject = |s: usize| id(&format!("s{s:05}"));
    let (p, lo, hot, hole, hi) = (
        id("p"),
        subject(0),
        subject(HOT),
        subject(HOLE),
        subject(N - 1),
    );
    let zero = TermId(0);
    let last = id("zspread");
    let before = disk_index::cache_trace_snapshot()[2];
    // zspread is the last PSO predicate. Its last projected fence
    // equals hi, so the scan reaches EOF before the trailing keys.
    // Keep validating those keys even after the directory is exhausted.
    let mut valid = [lo, hi, hi].into_iter();
    let eof = snap.scan_subject_candidates(last, &mut valid).unwrap();
    assert_eq!([eof.considered, eof.selected, eof.fence_hits], [17, 2, 1]);
    drop(eof);
    for tail in [lo, zero] {
        let mut invalid = [lo, hi, hi, tail].into_iter();
        assert!(snap.scan_subject_candidates(last, &mut invalid).is_none());
    }
    for (predicate, keys) in [
        (zero, &[lo, hi][..]),
        (p, &[]),
        (p, &[lo, hi, zero]),
        (p, &[lo, hi, hot]),
        (p, &[lo, subject(1)]),
        (p, &[lo, hot]),
    ] {
        assert!(
            snap.scan_subject_candidates(predicate, &mut keys.iter().copied())
                .is_none()
        );
    }
    assert_eq!(disk_index::cache_trace_snapshot()[2], before);

    for (keys, shape) in [
        (&[lo, hot, hot, hole, hi][..], [131, 6, 3]),
        (&[hot, hot, hole], [129, 5, 3]),
        (&[lo, subject(HOT + 1)], [4, 2, 0]), // Exactly half skipped.
    ] {
        let before = disk_index::cache_trace_snapshot()[2];
        let scan = snap
            .scan_subject_candidates(p, &mut keys.iter().copied())
            .unwrap();
        assert_eq!(disk_index::cache_trace_snapshot()[2], before);
        assert_eq!([scan.considered, scan.selected, scan.fence_hits], shape);
        let mut kept = Vec::new();
        let mut previous = None;
        for batch in scan.batches {
            let batch = batch.unwrap();
            for i in 0..batch.len() {
                let row = batch.cols.each_ref().map(|col| col[i]);
                assert_eq!(row[0], p);
                assert!((keys[0]..=*keys.last().unwrap()).contains(&row[1]));
                assert!(previous.is_none_or(|prev| prev < row));
                previous = Some(row);
                if keys.contains(&row[1]) {
                    kept.push(row);
                }
            }
        }
        let mut ordinary = Vec::new();
        for batch in snap.scan(Perm::Pso, &[p]) {
            let batch = batch.unwrap();
            for i in 0..batch.len() {
                if keys.contains(&batch.cols[1][i]) {
                    ordinary.push(batch.cols.each_ref().map(|col| col[i]));
                }
            }
        }
        assert_eq!(kept, ordinary);
    }
}
