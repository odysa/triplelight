//! Corruption detection: byte flips, broken order, damaged data and truncation fail open, verify or the query.
use super::*;

#[test]
fn unified_dictionary_byte_flips_fail_open_or_verify() {
    crate::external_build::keep_orders_on_this_thread(crate::ALL_ORDERS); // this test checks the six-order layout
    let dir = std::env::temp_dir().join(format!("rdf-verify4-flip-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    unified_snapshot(&dir);
    let path = dir.join("dictionary.unified");
    let good = fs::read(&path).unwrap();
    // A flipped byte inside the first block: the directory (and manifest identity) are untouched, so open works and
    // verify reads the block and fails its checksum.
    let mut bad_block = good.clone();
    bad_block[12] ^= 0xff;
    fs::write(&path, &bad_block).unwrap();
    let disk = DiskSnapshot::open(&dir).unwrap();
    assert!(disk.verify().is_err(), "a corrupt block must fail verify");
    drop(disk);
    // A flipped byte in the directory changes the directory identity: open fails against the manifest.
    let mut bad_dir = good.clone();
    let n = bad_dir.len();
    bad_dir[n - 50] ^= 0xff;
    fs::write(&path, &bad_dir).unwrap();
    assert!(DiskSnapshot::open(&dir).is_err(), "a corrupt directory must fail open");
    fs::remove_dir_all(dir).unwrap();
}
#[test]
fn unified_verify_rejects_broken_text_order_that_open_and_id_lookups_accept() {
    crate::external_build::keep_orders_on_this_thread(crate::ALL_ORDERS); // this test checks the six-order layout
    use crate::lazy_dictionary::{LazyIndex, Order, UNIFIED_FILE, write_unified_without_text_check};
    let dir = std::env::temp_dir().join(format!("rdf-verify4-order-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    unified_snapshot(&dir);
    let path = dir.join(UNIFIED_FILE);
    let u = LazyIndex::open(&path, Order::Unified).unwrap();
    let mut rows = Vec::new();
    u.for_each(&mut |id, term| { rows.push((id, term.clone())); Ok(()) }).unwrap();
    drop(u);
    let first_id = rows[0].0;
    // Keep every ID and kind, but swap the terms of two neighbouring IRIs: the text order is broken.
    let iris: Vec<usize> = rows.iter().enumerate().filter(|(_, (_, t))| matches!(t, Term::NamedNode(_))).map(|(i, _)| i).collect();
    let (a, b) = (iris[1], iris[2]);
    let (ta, tb) = (rows[a].1.clone(), rows[b].1.clone());
    rows[a].1 = tb;
    rows[b].1 = ta;
    fs::remove_file(&path).unwrap();
    write_unified_without_text_check(&path, rows.into_iter().map(Ok)).unwrap();
    replace_identity4(&dir, 0, LazyIndex::open(&path, Order::Unified).unwrap().identity());
    // Open works and an ID lookup answers (the cheap load guard holds) ...
    let disk = DiskSnapshot::open(&dir).unwrap();
    disk.with_term(first_id, &mut |_| ()).unwrap();
    // ... and verify rejects the broken order.
    let err = disk.verify().expect_err("verify must fail").to_string();
    assert!(err.contains("not strictly sorted"), "{err}");
    drop(disk);
    fs::remove_dir_all(dir).unwrap();
}
#[test]
fn data_corruption_is_lazy_but_verify_and_query_fail() {
    let p = NamedNode::new("urn:p").unwrap();
    let source = MemorySnapshot::from_triples([Triple::new(
        NamedNode::new("urn:s").unwrap(),
        p,
        Literal::new_simple_literal("x"),
    )]);
    let dir = std::env::temp_dir().join(format!("rdf-disk-lazy-{}", std::process::id()));
    DiskSnapshot::create(&dir, &source).unwrap();
    let path = dir.join("spo");
    let mut bytes = fs::read(&path).unwrap();
    bytes[24] ^= 1;
    fs::write(path, bytes).unwrap();
    let disk = DiskSnapshot::open(&dir).unwrap();
    assert!(disk.verify().is_err());
    assert!(disk.scan(Perm::Spo, &[]).next().unwrap().is_err());
    drop(disk);
    fs::remove_dir_all(dir).unwrap();
}
#[test]
fn cache_miss_after_truncation_is_an_error() {
    let p = NamedNode::new("urn:p").unwrap();
    let rows = (0..34_000).map(|i| {
        Triple::new(
            NamedNode::new(format!("urn:s{i:06}")).unwrap(),
            p.clone(),
            Literal::new_simple_literal("x"),
        )
    });
    let source = MemorySnapshot::from_triples(rows);
    let dir = std::env::temp_dir().join(format!("rdf-disk-short-{}", std::process::id()));
    DiskSnapshot::create(&dir, &source).unwrap();
    let disk = DiskSnapshot::open(&dir).unwrap();
    File::create(dir.join("spo")).unwrap();
    let first = disk.scan(Perm::Spo, &[]).next().unwrap();
    assert!(first.is_err());
    assert!(crate::exec::query(&disk, "SELECT ?s ?p ?o WHERE { ?s ?p ?o } LIMIT 1").is_err());
    drop(disk);
    fs::remove_dir_all(dir).unwrap();
}
