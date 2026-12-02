//! `NoWal` (disk bases only): commits are published without writing the WAL; only
//! compaction persists them.
use super::*;
use super::dataset_wal_tests::state;
use super::fault::{self, Mode};
use triplelight_rdf::{Literal, NamedNode};

fn iri(s: &str) -> NamedNode { NamedNode::new(format!("http://ex/{s}")).unwrap() }
fn t(k: u64) -> Triple { Triple::new(iri(&format!("s{k}")), iri("p"), Literal::new_simple_literal(k.to_string())) }
fn dir(name: &str) -> PathBuf {
    let d = std::env::temp_dir().join(format!("rdf-wal-off-{name}-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&d);
    d
}
fn try_open(d: &Path, wal: bool) -> std::io::Result<Store> {
    let wal: Box<dyn WalBackend> = if wal { Box::new(FileWal::default()) } else { Box::new(NoWal::default()) };
    Store::open_with_options(d, None, Box::new(crate::DiskBase { workers: 1 }), StoreOptions { wal })
}
fn open(d: &Path, wal: bool) -> Store { try_open(d, wal).unwrap() }
fn wal_bytes(d: &Path) -> Vec<u8> { std::fs::read(d.join("wal.log")).unwrap_or_default() }
fn current(d: &Path) -> String { std::fs::read_to_string(d.join("CURRENT")).unwrap() }
fn triples(store: &Store) -> u64 { store.snapshot().count(Perm::Spo, &[]).unwrap() }
fn insert(k: u64) -> [(Change, Triple); 1] { [(Change::Insert, t(k))] }

/// N-Triples bases cannot hold named graphs, so compaction would carry them through a new WAL: refused.
#[test]
fn a_format_without_named_graphs_is_refused() {
    let d = dir("refused");
    let err = Store::open_with_options(&d, None, Box::new(NTriplesBase { workers: 1 }), StoreOptions { wal: Box::new(NoWal::default()) }).err().expect("refused");
    assert_eq!(err.kind(), std::io::ErrorKind::InvalidInput);
    assert!(err.to_string().contains("requires a disk base"), "{err}");
    assert!(!d.exists(), "refused before touching the directory");
}

#[test]
fn commits_are_visible_and_the_wal_does_not_grow() {
    let d = dir("visible");
    let store = open(&d, false);
    assert!(!store.wal_enabled());
    let fences = current(&d);
    for k in 0..5 { assert_eq!(store.commit(&insert(k)).unwrap(), 1); }
    assert_eq!(store.commit(&insert(0)).unwrap(), 0, "a no-op still returns");
    store.commit_dataset(&[DatasetChange::Quad(GraphTarget::Named(iri("g")), Change::Insert, t(9))]).unwrap();
    assert_eq!(triples(&store), 5);
    assert!(store.snapshot().has_named_graphs());
    assert_eq!(wal_bytes(&d), Vec::<u8>::new(), "nothing reached the WAL");
    assert_eq!(current(&d), fences, "and no commit fenced CURRENT");
    drop(store);
    std::fs::remove_dir_all(d).unwrap();
}

#[test]
fn compaction_persists_what_the_wal_did_not() {
    let d = dir("compact");
    let store = open(&d, false);
    store.commit(&[(Change::Insert, t(0)), (Change::Insert, t(1))]).unwrap();
    store.commit(&[(Change::Delete, t(0))]).unwrap();
    store.compact().unwrap();
    let want = state(&store.snapshot());
    assert_eq!(wal_bytes(&d), Vec::<u8>::new());
    drop(store);
    let reopened = open(&d, true);
    assert_eq!(state(&reopened.snapshot()), want);
    assert_eq!(triples(&reopened), 1);
    drop(reopened);
    std::fs::remove_dir_all(d).unwrap();
}

/// The trade, documented: a change made with the WAL off and never compacted is gone after a close.
#[test]
fn uncompacted_changes_are_lost_on_close() {
    let d = dir("lost");
    let store = open(&d, false);
    store.commit(&insert(0)).unwrap();
    store.compact().unwrap();
    store.commit(&insert(1)).unwrap();
    assert_eq!(triples(&store), 2);
    drop(store);
    let reopened = open(&d, true);
    assert_eq!(triples(&reopened), 1, "only the compacted change survives");
    assert_eq!(reopened.snapshot().lookup(&iri("s1").into()).unwrap(), None);
    drop(reopened);
    std::fs::remove_dir_all(d).unwrap();
}

/// Records written with the WAL on replay when the store is reopened with it off, and open folds them into a new
/// base and empties the log (a torn tail too) before any commit.
#[test]
fn an_existing_wal_replays_and_is_compacted_at_open() {
    let d = dir("replay");
    let store = open(&d, true);
    store.commit(&insert(0)).unwrap();
    store.commit(&insert(1)).unwrap();
    drop(store);
    let mut wal = wal_bytes(&d);
    assert!(!wal.is_empty());
    wal.extend_from_slice(b"B 99 0000000000000000\n+ <http://ex/torn>"); // a torn last batch
    std::fs::write(d.join("wal.log"), &wal).unwrap();
    let store = open(&d, false);
    assert_eq!(triples(&store), 2, "the log replays");
    assert_eq!(wal_bytes(&d), Vec::<u8>::new(), "and is emptied at open");
    assert!(current(&d).trim().ends_with("base-1"), "into a new base: {}", current(&d));
    store.commit(&insert(2)).unwrap();
    assert_eq!(wal_bytes(&d), Vec::<u8>::new(), "a commit writes nothing");
    store.compact().unwrap();
    drop(store);
    assert_eq!(triples(&open(&d, true)), 3);
    // A log whose records cancel out: compaction has nothing to do, and the log is emptied all the same.
    drop(open(&d, true));
    std::fs::write(d.join("wal.log"), b"+ <http://ex/a> <http://ex/p> <http://ex/o> .\nC\n- <http://ex/a> <http://ex/p> <http://ex/o> .\nC\n").unwrap();
    let store = open(&d, false);
    assert_eq!(triples(&store), 3);
    assert_eq!(wal_bytes(&d), Vec::<u8>::new());
    drop(store);
    std::fs::remove_dir_all(d).unwrap();
}

/// Crash windows between a compaction's CURRENT switch and its log truncation, injected with the fault points:
/// first in the compaction open runs over a log written with the WAL on, then in a later compaction after a
/// WAL-off commit. Reopening must never replay the old log over the newer base.
#[test]
fn a_crash_after_the_switch_never_replays_a_stale_log() {
    let d = dir("crash");
    let store = open(&d, true);
    store.commit(&[(Change::Insert, t(0)), (Change::Insert, t(1))]).unwrap();
    drop(store);
    let old_wal = wal_bytes(&d);
    // The compaction at open fails right after CURRENT switched, as a crash there would leave it.
    fault::arm("after-current", Mode::NoSpace);
    let failed = try_open(&d, false);
    fault::disarm();
    assert!(failed.is_err(), "the injected failure reaches open");
    drop(failed);
    assert!(current(&d).trim().ends_with("base-1"), "CURRENT switched: {}", current(&d));
    assert_eq!(wal_bytes(&d), old_wal, "the log was not emptied");
    // Base + log was the whole state, so the log re-applies idempotently; open compacts it away again.
    let store = open(&d, false);
    assert_eq!(triples(&store), 2);
    assert_eq!(wal_bytes(&d), Vec::<u8>::new());
    // Now a WAL-off change the old log would undo, then the same window in an ordinary compaction.
    store.commit(&[(Change::Delete, t(0))]).unwrap();
    *store.fail_at.lock().unwrap() = Some("after-current".to_string());
    assert!(store.compact().is_err());
    drop(store);
    for wal in [true, false] {
        let reopened = open(&d, wal);
        assert_eq!(triples(&reopened), 1, "wal={wal}: the deletion holds");
        assert_eq!(reopened.snapshot().lookup(&iri("s0").into()).unwrap(), None, "wal={wal}: no stale replay of the insert");
    }
    std::fs::remove_dir_all(d).unwrap();
}

/// Mirrors the group-commit writers of `fault_tests::child_process`: concurrent commits all return, with a
/// compaction running among them, and no waiter sleeps to the safety timeout.
#[test]
fn concurrent_commits_all_return() {
    let d = dir("concurrent");
    let store = open(&d, false);
    std::thread::scope(|scope| {
        for writer in 0..8u64 {
            let store = &store;
            scope.spawn(move || for i in 0..200 {
                store.commit_dataset(&[DatasetChange::Quad(GraphTarget::Default, Change::Insert, t(writer * 1_000_000 + i))]).unwrap();
            });
        }
        let store = &store;
        scope.spawn(move || for _ in 0..3 { store.compact().unwrap() });
    });
    assert_eq!(triples(&store), 8 * 200);
    assert_eq!(store.timeout_wakes.load(std::sync::atomic::Ordering::SeqCst), 0);
    store.compact().unwrap();
    drop(store);
    assert_eq!(triples(&open(&d, true)), 8 * 200);
    assert_eq!(wal_bytes(&d), Vec::<u8>::new());
    std::fs::remove_dir_all(d).unwrap();
}

/// No commit fenced CURRENT, so compaction writes the fences itself: named graphs (held in the disk base) and
/// RDF 1.2 terms survive a reopen.
#[test]
fn compaction_writes_the_fences_no_commit_did() {
    let d = dir("fences");
    let store = open(&d, false);
    store.commit_dataset(&[DatasetChange::Quad(GraphTarget::Named(iri("g")), Change::Insert, t(1)),
                           DatasetChange::Create { graph: iri("empty"), silent: false }]).unwrap();
    #[cfg(feature = "rdf-12")]
    store.commit(&[(Change::Insert, Triple::new(iri("s"), iri("p"), Term::Triple(Box::new(t(2)))))]).unwrap();
    assert!(!current(&d).contains("dataset-1 "), "no commit fenced CURRENT");
    store.compact().unwrap();
    assert!(current(&d).contains("dataset-1 "), "{}", current(&d));
    #[cfg(feature = "rdf-12")]
    assert!(current(&d).contains("rdf12-1 "), "{}", current(&d));
    assert_eq!(wal_bytes(&d), Vec::<u8>::new(), "the graphs went into the base");
    let want = state(&store.snapshot());
    assert_eq!(want.1.len(), 2);
    drop(store);
    for wal in [true, false] { assert_eq!(state(&open(&d, wal).snapshot()), want, "reopened with wal={wal}") }
    std::fs::remove_dir_all(d).unwrap();
}
