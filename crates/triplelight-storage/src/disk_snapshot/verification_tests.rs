//! Exercise ordinary and external verification against the same immutable
//! snapshots, including internally checksummed but inconsistent files.
use super::*;
use crate::lazy_dictionary;
use triplelight_rdf::{Literal, NamedNode, Triple};

fn rejection(disk: &DiskSnapshot, dir: &Path) -> String {
    let ordinary = disk.verify().expect_err("ordinary verification must fail");
    let external = disk
        .verify_with_scratch(dir.parent().unwrap())
        .expect_err("external verification must fail");
    assert_eq!(ordinary.kind(), external.kind());
    ordinary.to_string()
}

#[test]
fn scratch_size_depends_only_on_default_triples_across_many_named_graphs() {
    use crate::model::{Change, DatasetChange, GraphTarget};
    use crate::store::Overlay;
    let parent = std::env::temp_dir().join(format!("rdf-verify-graphs-{}", std::process::id()));
    fs::create_dir(&parent).unwrap();
    let iri = |s: &str| NamedNode::new(format!("urn:{s}")).unwrap();
    let triple = Triple::new(iri("s"), iri("p"), iri("o"));
    let changes: Vec<_> = (0..1025)
        .map(|i| {
            let graph = iri(&format!("g{i}"));
            if i % 8 == 0 {
                DatasetChange::Create {
                    graph,
                    silent: false,
                }
            } else {
                DatasetChange::Quad(GraphTarget::Named(graph), Change::Insert, triple.clone())
            }
        })
        .collect();
    // The empty graph and one small predicate require no scratch rows.
    // Two predicates in one block select the full compact fallback.
    let other = Triple::new(iri("s"), iri("q"), iri("o"));
    for (rows, scratch_bytes) in [
        (vec![], 0),
        (vec![triple.clone()], 0),
        (vec![triple, other], 2 * 12),
    ] {
        let n = rows.len();
        let base = std::sync::Arc::new(MemorySnapshot::from_triples(rows));
        let source = Overlay::from_base(base)
            .with_dataset_changes(&changes)
            .unwrap()
            .0;
        for orders in [REQUIRED_ORDERS, ALL_ORDERS] {
            let dir = parent.join(format!("{n}-{orders}"));
            crate::external_build::from_dataset_keeping(&dir, &source, orders).unwrap();
            let disk = DiskSnapshot::open(&dir).unwrap();
            assert_eq!(disk.graph_names().len(), changes.len());
            let file = partitioned::private_file(&parent, &dir).unwrap();
            disk.verify_inner(Some(&file)).unwrap();
            assert_eq!(file.metadata().unwrap().len(), scratch_bytes);
        }
    }
    fs::remove_dir_all(parent).unwrap();
}

#[test]
fn deep_verification_finds_consistent_checksum_with_wrong_permutation() {
    let p = NamedNode::new("urn:p").unwrap();
    let t = Triple::new(
        NamedNode::new("urn:s").unwrap(),
        p,
        Literal::new_simple_literal("x"),
    );
    let source = MemorySnapshot::from_triples([t]);
    let dir = std::env::temp_dir().join(format!("rdf-disk-perms-{}", std::process::id()));
    DiskSnapshot::create(&dir, &source).unwrap();
    rewrite_order(&dir, Perm::Sop, source.index_rows(0).collect());
    let disk = DiskSnapshot::open(&dir).unwrap();
    assert!(disk.verify_permutations().is_err());
    assert!(rejection(&disk, &dir).contains("permutation contents disagree"));
    drop(disk);
    fs::remove_dir_all(dir).unwrap();
}

/// Three triples whose IDs are all in the dictionary, written as a fresh snapshot in `dir`.
fn three_triple_snapshot(dir: &Path) -> MemorySnapshot {
    let p = NamedNode::new("urn:p").unwrap();
    let source = MemorySnapshot::from_triples((0..3).map(|i| {
        Triple::new(
            NamedNode::new(format!("urn:s{i}")).unwrap(),
            p.clone(),
            Literal::new_simple_literal(format!("value number {i}")),
        )
    }));
    DiskSnapshot::create(dir, &source).unwrap();
    source
}

/// Both layouts place 32-byte file identities after the eight-byte magic.
fn replace_manifest_identity(dir: &Path, slot: usize, identity: [u8; 32]) {
    let mut manifest = fs::read(dir.join("MANIFEST")).unwrap();
    manifest[8 + slot * 32..8 + (slot + 1) * 32].copy_from_slice(&identity);
    fs::write(dir.join("MANIFEST"), manifest).unwrap();
}

fn rewrite_order(dir: &Path, perm: Perm, mut rows: Vec<[TermId; 3]>) {
    rows.sort_unstable();
    let position = Perm::ALL.iter().position(|x| *x == perm).unwrap();
    let name = FILES[1 + position];
    let slot = position
        + match &fs::read(dir.join("MANIFEST")).unwrap()[..8] {
            b"RDFSNAP3" => 2, // term and ID dictionaries
            b"RDFSNAP4" => 1, // unified dictionary
            _ => panic!("unexpected test base format"),
        };
    fs::remove_file(dir.join(name)).unwrap();
    let mut out = File::create_new(dir.join(name)).unwrap();
    write_index(&mut out, rows.into_iter()).unwrap();
    drop(out);
    replace_manifest_identity(
        dir,
        slot,
        DiskIndex::<3>::open(dir.join(name)).unwrap().identity(),
    );
}

fn verify_error(dir: &Path) -> String {
    let disk = DiskSnapshot::open(dir).unwrap();
    let err = rejection(&disk, dir);
    drop(disk);
    fs::remove_dir_all(dir).unwrap();
    err
}

#[test]
fn verify_rejects_a_non_spo_order_with_one_triple_swapped_for_another_valid_triple() {
    // Same count, still sorted, every ID valid, but one row is a triple SPO does not contain (review 0b631830):
    // exactly the case the SPO-only reference check depends on the permutation phase to catch.
    let dir = std::env::temp_dir().join(format!("rdf-verify-swap-{}", std::process::id()));
    let source = three_triple_snapshot(&dir);
    let spo: Vec<[TermId; 3]> = source.index_rows(0).collect();
    let order = Perm::Osp.order();
    let mut osp: Vec<_> = spo
        .iter()
        .map(|r| [r[order[0]], r[order[1]], r[order[2]]])
        .collect();
    let foreign = [spo[0][0], spo[0][1], spo[1][2]]; // s0 p o1: valid IDs, not a stored triple
    osp[2] = [foreign[order[0]], foreign[order[1]], foreign[order[2]]];
    rewrite_order(&dir, Perm::Osp, osp);
    assert!(verify_error(&dir).contains("permutation contents disagree"));
}

#[test]
fn verify_connects_two_internally_consistent_families_of_orders() {
    let dir = std::env::temp_dir().join(format!("rdf-verify-families-{}", std::process::id()));
    let source = three_triple_snapshot(&dir);
    let mut rows: Vec<_> = source.index_rows(0).collect();
    // Preserve the predicate, endpoint multisets, counts and ordering. Every
    // cursor still matches its reference. Only the PSO–POS comparison links
    // the two different triple sets during verification with scratch.
    let [a, b, _] = rows.as_mut_slice() else {
        unreachable!()
    };
    std::mem::swap(&mut a[2], &mut b[2]);
    for perm in [Perm::Pos, Perm::Osp, Perm::Ops] {
        let keys = rows.iter().map(|r| perm.order().map(|i| r[i])).collect();
        rewrite_order(&dir, perm, keys);
    }
    assert!(verify_error(&dir).contains("permutation contents disagree"));
}

#[test]
fn verify_rejects_an_id_missing_from_the_dictionary_that_only_a_non_spo_order_contains() {
    let dir = std::env::temp_dir().join(format!("rdf-verify-unknown-{}", std::process::id()));
    let source = three_triple_snapshot(&dir);
    let spo: Vec<[TermId; 3]> = source.index_rows(0).collect();
    let order = Perm::Pos.order();
    let mut pos: Vec<_> = spo
        .iter()
        .map(|r| [r[order[0]], r[order[1]], r[order[2]]])
        .collect();
    let unknown = TermId((1 << 60) | 0x0fff_ffff_ffff_fff0);
    let foreign = [unknown, spo[0][1], spo[0][2]];
    pos[1] = [foreign[order[0]], foreign[order[1]], foreign[order[2]]];
    rewrite_order(&dir, Perm::Pos, pos);
    assert!(verify_error(&dir).contains("permutation contents disagree"));
}

#[test]
fn verify_rejects_a_term_index_that_disagrees_with_the_id_index() {
    let dir = std::env::temp_dir().join(format!("rdf-verify-dict-swap-{}", std::process::id()));
    three_triple_snapshot(&dir);
    let by_term = lazy_dictionary::LazyIndex::open(
        &dir.join("dictionary.term"),
        lazy_dictionary::Order::Term,
    )
    .unwrap();
    let mut rows = Vec::new();
    by_term
        .for_each(&mut |id, term| {
            rows.push((id, term.clone()));
            Ok(())
        })
        .unwrap();
    drop(by_term);
    // Swap the IDs of the first two terms: still a valid, sorted term index, but it disagrees with the ID index.
    let (a, b) = (rows[0].0, rows[1].0);
    rows[0].0 = b;
    rows[1].0 = a;
    rows.sort_by(|x, y| x.1.to_string().cmp(&y.1.to_string()).then(x.0.cmp(&y.0)));
    fs::remove_file(dir.join("dictionary.term")).unwrap();
    lazy_dictionary::write_index(
        &dir.join("dictionary.term"),
        lazy_dictionary::Order::Term,
        rows.into_iter().map(Ok),
    )
    .unwrap();
    let identity = lazy_dictionary::LazyIndex::open(
        &dir.join("dictionary.term"),
        lazy_dictionary::Order::Term,
    )
    .unwrap()
    .identity();
    replace_manifest_identity(&dir, 0, identity);
    assert!(verify_error(&dir).contains("dictionary index disagreement"));
}

#[test]
fn a_term_index_cannot_repeat_a_term_under_two_ids() {
    // Term-order keys are the term text alone, and both the writer and every block decode require strictly
    // increasing keys, so a repeated term is unrepresentable; `verify` keeps an explicit guard as well.
    let dir = std::env::temp_dir().join(format!("rdf-verify-dict-dup-{}", std::process::id()));
    three_triple_snapshot(&dir);
    let by_term = lazy_dictionary::LazyIndex::open(
        &dir.join("dictionary.term"),
        lazy_dictionary::Order::Term,
    )
    .unwrap();
    let mut rows = Vec::new();
    by_term
        .for_each(&mut |id, term| {
            rows.push((id, term.clone()));
            Ok(())
        })
        .unwrap();
    drop(by_term);
    rows[1].1 = rows[0].1.clone();
    rows.sort_by(|x, y| x.1.to_string().cmp(&y.1.to_string()).then(x.0.cmp(&y.0)));
    let path = dir.join("dictionary.term.dup");
    let err = lazy_dictionary::write_index(
        &path,
        lazy_dictionary::Order::Term,
        rows.into_iter().map(Ok),
    )
    .unwrap_err();
    assert!(err.to_string().contains("not unique"), "{err}");
    fs::remove_dir_all(dir).unwrap();
}
// ---- RDFSNAP4 (external-build) stores: the verify corruption cases of the RDFSNAP3 tests above ----
/// Builds a three-triple store through the external build (manifest RDFSNAP4) and returns its SPO rows.
fn unified_snapshot(dir: &Path) -> Vec<[TermId; 3]> {
    let nt = dir.with_extension("nt");
    let text: String = (0..3)
        .map(|i| format!("<urn:s{i}> <urn:p> \"value number {i}\" .\n"))
        .collect();
    fs::write(&nt, text).unwrap();
    super::super::external_build::from_nt(dir, Some(&nt)).unwrap();
    fs::remove_file(&nt).unwrap();
    let disk = DiskSnapshot::open(dir).unwrap();
    assert_eq!(&fs::read(dir.join("MANIFEST")).unwrap()[..8], b"RDFSNAP4");
    let spo = disk.index(Perm::Spo);
    (0..spo.len()).map(|i| spo.get(i).unwrap()).collect()
}

#[test]
fn unified_verify_rejects_a_non_spo_order_with_one_triple_swapped() {
    crate::external_build::keep_orders_on_this_thread(crate::ALL_ORDERS); // this test checks the six-order layout
    let dir = std::env::temp_dir().join(format!("rdf-verify4-swap-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    let spo = unified_snapshot(&dir);
    // Keep POS logically unchanged but independent of the donor before
    // rewriting OSP. Otherwise a shared frame detects donor corruption
    // first, bypassing the permutation consistency check under test.
    let pos = spo.iter().map(|r| Perm::Pos.order().map(|i| r[i])).collect();
    rewrite_order(&dir, Perm::Pos, pos);
    let order = Perm::Osp.order();
    let mut osp: Vec<_> = spo
        .iter()
        .map(|r| [r[order[0]], r[order[1]], r[order[2]]])
        .collect();
    let foreign = [spo[0][0], spo[0][1], spo[1][2]];
    osp[2] = [foreign[order[0]], foreign[order[1]], foreign[order[2]]];
    rewrite_order(&dir, Perm::Osp, osp);
    assert!(verify_error(&dir).contains("permutation contents disagree"));
}

#[test]
fn unified_verify_rejects_an_id_missing_from_the_dictionary() {
    crate::external_build::keep_orders_on_this_thread(crate::ALL_ORDERS); // this test checks the six-order layout
    let dir = std::env::temp_dir().join(format!("rdf-verify4-unknown-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    let spo = unified_snapshot(&dir);
    let order = Perm::Pos.order();
    let mut pos: Vec<_> = spo
        .iter()
        .map(|r| [r[order[0]], r[order[1]], r[order[2]]])
        .collect();
    let unknown = TermId((1 << 60) | 0x0fff_ffff_ffff_fff0);
    let foreign = [unknown, spo[0][1], spo[0][2]];
    pos[1] = [foreign[order[0]], foreign[order[1]], foreign[order[2]]];
    rewrite_order(&dir, Perm::Pos, pos);
    assert!(verify_error(&dir).contains("permutation contents disagree"));
}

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
    assert!(rejection(&disk, &dir).contains("checksum"));
    drop(disk);
    // A flipped byte in the directory changes the directory identity: open fails against the manifest.
    let mut bad_dir = good.clone();
    let n = bad_dir.len();
    bad_dir[n - 50] ^= 0xff;
    fs::write(&path, &bad_dir).unwrap();
    assert!(
        DiskSnapshot::open(&dir).is_err(),
        "a corrupt directory must fail open"
    );
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn unified_verify_rejects_broken_text_order_that_open_and_id_lookups_accept() {
    crate::external_build::keep_orders_on_this_thread(crate::ALL_ORDERS); // this test checks the six-order layout
    use lazy_dictionary::{LazyIndex, Order, UNIFIED_FILE, write_unified_without_text_check};
    let dir = std::env::temp_dir().join(format!("rdf-verify4-order-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    unified_snapshot(&dir);
    let path = dir.join(UNIFIED_FILE);
    let u = LazyIndex::open(&path, Order::Unified).unwrap();
    let mut rows = Vec::new();
    u.for_each(&mut |id, term| {
        rows.push((id, term.clone()));
        Ok(())
    })
    .unwrap();
    drop(u);
    let first_id = rows[0].0;
    // Keep every ID and kind, but swap the terms of two neighbouring IRIs: the text order is broken.
    let iris: Vec<usize> = rows
        .iter()
        .enumerate()
        .filter(|(_, (_, t))| matches!(t, Term::NamedNode(_)))
        .map(|(i, _)| i)
        .collect();
    let (a, b) = (iris[1], iris[2]);
    let (ta, tb) = (rows[a].1.clone(), rows[b].1.clone());
    rows[a].1 = tb;
    rows[b].1 = ta;
    fs::remove_file(&path).unwrap();
    write_unified_without_text_check(&path, rows.into_iter().map(Ok)).unwrap();
    replace_manifest_identity(
        &dir,
        0,
        LazyIndex::open(&path, Order::Unified).unwrap().identity(),
    );
    // Open works and an ID lookup answers (the cheap load guard holds) ...
    let disk = DiskSnapshot::open(&dir).unwrap();
    disk.with_term(first_id, &mut |_| ()).unwrap();
    // ... and verify rejects the broken order.
    let err = rejection(&disk, &dir);
    assert!(err.contains("not strictly sorted"), "{err}");
    drop(disk);
    fs::remove_dir_all(dir).unwrap();
}
