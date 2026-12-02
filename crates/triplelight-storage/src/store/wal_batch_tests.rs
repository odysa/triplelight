//! Task #114: WAL batches tell a torn last append from damage in the middle of the log.
use super::*;
use triplelight_rdf::NamedNode;
fn t(k: u32) -> Triple { Triple::new(NamedNode::new(format!("urn:s{k}")).unwrap(), NamedNode::new("urn:p").unwrap(), NamedNode::new("urn:o").unwrap()) }
fn dir(name: &str) -> PathBuf {
    let d = std::env::temp_dir().join(format!("rdf-walbatch-{name}-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&d);
    d
}
fn triples(store: &Store) -> u64 { store.snapshot().count(Perm::Spo, &[]).unwrap() }
/// Three commits, three batches; returns the WAL bytes and the offset where each batch starts.
fn three_batches(d: &Path) -> (Vec<u8>, Vec<usize>) {
    let store = Store::open(d, None, 1).unwrap();
    for k in 0..3 { store.commit(&[(Change::Insert, t(k))]).unwrap() ; }
    drop(store);
    let wal = std::fs::read(d.join("wal.log")).unwrap();
    let starts = (0..wal.len()).filter(|&i| (i == 0 || wal[i - 1] == b'\n') && wal[i..].starts_with(b"B ")).collect::<Vec<_>>();
    assert_eq!(starts.len(), 3, "one batch per commit");
    (wal, starts)
}

#[test]
fn records_from_before_the_fence_replay_and_batches_follow() {
    let d = dir("legacy");
    drop(Store::open(&d, None, 1).unwrap());
    assert_eq!(std::fs::read_to_string(d.join("CURRENT")).unwrap(), "base-0\n", "no fence before the first write");
    // A log as the previous binary wrote it: bare records, each ending in `C`.
    std::fs::write(d.join("wal.log"), format!("+ {} .\nC\n+ {} .\nC\n", t(0), t(1))).unwrap();
    let store = Store::open(&d, None, 1).unwrap();
    assert_eq!(triples(&store), 2, "old records replay");
    store.commit(&[(Change::Insert, t(2))]).unwrap();
    assert!(std::fs::read_to_string(d.join("CURRENT")).unwrap().starts_with("walcrc-1 "), "the fence precedes the first batch");
    drop(store);
    let wal = std::fs::read_to_string(d.join("wal.log")).unwrap();
    assert!(wal.starts_with("+ ") && wal.contains("\nC\nB "), "old records, then a batch: {wal:?}");
    assert_eq!(triples(&Store::open(&d, None, 1).unwrap()), 3);
    std::fs::remove_dir_all(d).unwrap();
}

#[test]
fn damage_before_a_valid_batch_refuses_the_store_and_changes_nothing() {
    let d = dir("damage");
    let (mut wal, starts) = three_batches(&d);
    wal[starts[1] + 20] ^= 0x20; // inside the second batch's records
    std::fs::write(d.join("wal.log"), &wal).unwrap();
    let err = Store::open(&d, None, 1).err().expect("damage is not a torn tail");
    assert_eq!(err.kind(), std::io::ErrorKind::InvalidData);
    assert!(err.to_string().contains(&format!("damaged at byte {}", starts[1])), "{err}");
    assert_eq!(std::fs::read(d.join("wal.log")).unwrap(), wal, "nothing truncated");
    std::fs::remove_dir_all(d).unwrap();
}

#[test]
fn a_torn_last_batch_is_dropped_at_every_byte() {
    let d = dir("torn");
    let (wal, starts) = three_batches(&d);
    for cut in starts[2]..wal.len() {
        std::fs::write(d.join("wal.log"), &wal[..cut]).unwrap();
        let store = Store::open(&d, None, 1).unwrap_or_else(|e| panic!("cut at {cut}: {e}"));
        assert_eq!(triples(&store), 2, "cut at {cut}");
        drop(store);
        assert_eq!(std::fs::metadata(d.join("wal.log")).unwrap().len(), starts[2] as u64, "cut at {cut}");
    }
    // Zeroed bytes inside the last batch (power loss on an unsynced block) are a torn tail too.
    let mut zeroed = wal.clone();
    for b in &mut zeroed[starts[2] + 10..starts[2] + 30] { *b = 0 }
    std::fs::write(d.join("wal.log"), &zeroed).unwrap();
    assert_eq!(triples(&Store::open(&d, None, 1).unwrap()), 2);
    std::fs::remove_dir_all(d).unwrap();
}

/// The steps of the updates in `deliverables/wal-fixture/make.sh`, which wrote `fixtures/wal-main.log` with the
/// binary before #114 (main 5c74061d): two default inserts, CREATE <g1>, an insert into <g1> and one into <g2>, a
/// default delete, DROP <g2>, a typed default insert.
fn fixture_steps() -> Vec<Vec<DatasetChange>> {
    use triplelight_rdf::Literal;
    let n = |s: &str| NamedNode::new(s).unwrap();
    let tr = |s: &str, p: &str, o: Term| Triple::new(n(s), n(p), o);
    let b2 = tr("urn:b", "urn:p", Literal::new_language_tagged_literal("2", "en").unwrap().into());
    let def = |c, t| DatasetChange::Quad(GraphTarget::Default, c, t);
    vec![
        vec![def(Change::Insert, tr("urn:a", "urn:p", Literal::new_simple_literal("1").into())), def(Change::Insert, b2.clone())],
        vec![DatasetChange::Create { graph: n("urn:g1"), silent: false }],
        vec![DatasetChange::Quad(GraphTarget::Named(n("urn:g1")), Change::Insert, tr("urn:a", "urn:q", n("urn:b").into())),
             DatasetChange::Quad(GraphTarget::Named(n("urn:g2")), Change::Insert, tr("urn:c", "urn:q", Literal::new_simple_literal("x").into()))],
        vec![def(Change::Delete, b2)],
        vec![DatasetChange::Drop { target: GraphScope::Graph(n("urn:g2")), silent: false }],
        vec![def(Change::Insert, tr("urn:d", "urn:p", Literal::new_typed_literal("3", n("http://www.w3.org/2001/XMLSchema#integer")).into()))],
    ]
}

/// Condition 1 of #114: a log written by the previous binary, with named-graph and catalog records and a torn tail,
/// replays to the state the same updates give today; then new batches follow it and survive a reopen.
#[test]
fn a_log_written_by_the_previous_binary_replays() {
    let d = dir("fixture");
    drop(Store::open(&d, None, 1).unwrap());
    std::fs::write(d.join("CURRENT"), include_str!("fixtures/CURRENT-main")).unwrap();
    let mut wal = include_bytes!("fixtures/wal-main.log").to_vec();
    wal.extend_from_slice(b"+ <urn:torn> <urn:p> \"cut"); // the previous binary's torn tail: no newline
    std::fs::write(d.join("wal.log"), &wal).unwrap();
    let reference = dir("fixture-reference");
    let fresh = Store::open(&reference, None, 1).unwrap();
    for steps in fixture_steps() { fresh.commit_dataset(&steps).unwrap(); }
    let want = super::dataset_wal_tests::state(&fresh.snapshot());
    let store = Store::open(&d, None, 1).unwrap();
    assert_eq!(super::dataset_wal_tests::state(&store.snapshot()), want, "the old log replays");
    store.commit(&[(Change::Insert, t(9))]).unwrap();
    drop(store);
    let store = Store::open(&d, None, 1).unwrap();
    assert_eq!(triples(&store), triples(&fresh) + 1, "old records, then a batch, after a reopen");
    drop((store, fresh));
    std::fs::remove_dir_all(d).unwrap();
    std::fs::remove_dir_all(reference).unwrap();
}

/// Damage in the middle of the log, in each place a batch can break, refuses the store and changes nothing.
#[test]
fn mid_log_damage_of_any_kind_refuses_the_store() {
    let cases: [(&str, fn(&mut Vec<u8>, usize)); 3] = [
        // The second batch's length grows past the end of the log (same width, so later offsets hold).
        ("length past EOF", |wal, at| { wal[at + 2] = b'9'; }),
        // Its header is no longer a batch header.
        ("damaged header", |wal, at| { wal[at] = b'X'; }),
        // Its hash no longer matches.
        ("damaged hash", |wal, at| { let eol = at + wal[at..].iter().position(|&b| b == b'\n').unwrap(); wal[eol - 1] ^= 1; }),
    ];
    for (name, damage) in cases {
        let d = dir(&format!("mid-{}", name.replace(' ', "-")));
        let (mut wal, starts) = three_batches(&d);
        damage(&mut wal, starts[1]);
        std::fs::write(d.join("wal.log"), &wal).unwrap();
        let err = Store::open(&d, None, 1).err().unwrap_or_else(|| panic!("{name}: opened"));
        assert_eq!(err.kind(), std::io::ErrorKind::InvalidData, "{name}");
        assert_eq!(std::fs::read(d.join("wal.log")).unwrap(), wal, "{name}: nothing truncated");
        std::fs::remove_dir_all(d).unwrap();
    }
}

/// Damage among records written before the fence is refused once batches follow it (stricter than before #114,
/// which truncated there); with nothing after it, it is still a torn tail.
#[test]
fn damage_among_old_records_before_batches_is_refused() {
    let d = dir("legacy-damage");
    drop(Store::open(&d, None, 1).unwrap());
    std::fs::write(d.join("wal.log"), format!("+ {} .\nC\n+ {} .\nC\n", t(0), t(1))).unwrap();
    let store = Store::open(&d, None, 1).unwrap();
    store.commit(&[(Change::Insert, t(2))]).unwrap();
    drop(store);
    let mut wal = std::fs::read(d.join("wal.log")).unwrap();
    let second = wal.windows(2).position(|w| w == b"C\n").unwrap() + 2;
    wal[second] = b'?'; // the second old record's change line no longer parses
    std::fs::write(d.join("wal.log"), &wal).unwrap();
    assert_eq!(Store::open(&d, None, 1).err().expect("a batch follows the damage").kind(), std::io::ErrorKind::InvalidData);
    // Without the batch, the same damage is a torn tail, as it always was.
    let batch = wal.windows(3).position(|w| w == b"\nB ").unwrap() + 1;
    std::fs::write(d.join("wal.log"), &wal[..batch]).unwrap();
    assert_eq!(triples(&Store::open(&d, None, 1).unwrap()), 1);
    std::fs::remove_dir_all(d).unwrap();
}

#[test]
fn a_corrupt_batch_length_is_rejected_without_overflow() {
    for header in ["B 18446744073709551615 0000000000000000\n", "B +12 0000000000000000\n", "B  0000000000000000\n", "B 99999999999999999999999 00\n"] {
        let (records, valid) = parse_wal(format!("{header}+ <urn:a> <urn:p> <urn:o> .\nC\n").as_bytes(), "test").unwrap();
        assert!(records.is_empty() && valid == 0, "{header:?}");
    }
}

/// The pre-#114 `parse_current`, verbatim: what an older binary does with a fenced CURRENT.
fn previous_parse_current(s: &str) -> Option<(u64, bool, bool)> {
    let s = s.trim();
    let (rdf12, s) = match s.strip_prefix("rdf12-1 ") { Some(rest) => (true, rest), None => (false, s) };
    let (fenced, base) = match s.strip_prefix("dataset-1 ") { Some(rest) => (true, rest), None => (false, s) };
    let n = base.strip_prefix("base-")?;
    if n.is_empty() || !n.bytes().all(|b| b.is_ascii_digit()) { return None }
    n.parse().ok().map(|n| (n, fenced, rdf12))
}

#[test]
fn an_older_binary_refuses_a_fenced_store_before_reading_its_wal() {
    let d = dir("old-reader");
    let store = Store::open(&d, None, 1).unwrap();
    store.commit(&[(Change::Insert, t(0))]).unwrap();
    drop(store);
    let current = std::fs::read_to_string(d.join("CURRENT")).unwrap();
    // The older open maps `None` to "corrupt CURRENT" right after taking the lock, before recovery or cleanup.
    assert_eq!(previous_parse_current(&current), None, "{current:?}");
    assert_eq!(previous_parse_current("base-3"), Some((3, false, false)), "the copy still reads an unfenced store");
    std::fs::remove_dir_all(d).unwrap();
}
