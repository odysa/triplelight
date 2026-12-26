//! Cross-layer invariants for opt-in value IDs. All switches here are thread local.
use crate::base_format::values::with;
use crate::model::{Change, DatasetChange, GraphTarget, Perm, id_tag};
use crate::store::Store;
use crate::{Dictionary, DiskSnapshot, MemorySnapshot, Snapshot};
use std::fs;
use std::path::PathBuf;
use triplelight_core::storage::DatasetView;
use triplelight_core::value_id;
use triplelight_rdf::{Literal, NamedNode, Term, Triple, vocab::xsd};

fn open_disk(dir: &std::path::Path, input: Option<&std::path::Path>) -> std::io::Result<Store> {
    Store::open_with(dir, input, Box::new(crate::DiskBase { workers: 1 }))
}

struct Dir(PathBuf);
impl Dir {
    fn new() -> Self {
        let path = std::env::temp_dir().join(format!(
            "value-ids-{}-{:?}",
            std::process::id(),
            std::thread::current().id()
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}
impl Drop for Dir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn node(s: &str) -> NamedNode {
    NamedNode::new(format!("urn:{s}")).unwrap()
}
fn row(subject: &str, object: impl Into<Term>) -> Triple {
    Triple::new(node(subject), node("p"), object)
}
fn int(v: &str) -> Literal {
    Literal::new_typed_literal(v, xsd::INTEGER)
}
fn terms() -> Vec<Term> {
    [
        ("false", xsd::BOOLEAN),
        ("true", xsd::BOOLEAN),
        ("-576460752303423488", xsd::INTEGER),
        ("576460752303423487", xsd::INTEGER),
        ("0", xsd::INTEGER),
        ("-0.001", xsd::DECIMAL),
        ("12.34", xsd::DECIMAL),
        ("-1.1E0", xsd::DOUBLE),
        ("-0400-02-29", xsd::DATE),
        ("2000-02-29T23:59:59.999999", xsd::DATE_TIME),
        ("01", xsd::INTEGER),
        ("-0", xsd::INTEGER),
        ("1.00", xsd::DECIMAL),
        ("1.0e0", xsd::DOUBLE),
        ("2012-08-15Z", xsd::DATE),
    ]
    .into_iter()
    .map(|(v, ty)| Literal::new_typed_literal(v, ty).into())
    .collect()
}
fn verify(s: &dyn Snapshot, values: bool) {
    let p = s.lookup(&node("p").into()).unwrap().unwrap();
    let mut expected = 0u16;
    let mut ids = vec![p];
    for t in terms() {
        let id = s.lookup(&t).unwrap().unwrap();
        if let Some(inline) = value_id::try_encode_canonical(&t).filter(|_| values) {
            assert_eq!(id, inline);
        } else {
            assert_eq!(id_tag::of(id), id_tag::LITERAL);
        }
        assert_eq!(s.resolve(id).unwrap(), t);
        expected |= 1 << id_tag::of(id);
        assert_eq!(s.count(Perm::Pos, &[p, id]).unwrap(), 1);
        ids.push(id);
    }
    assert_eq!(s.lookup(&int("472").into()).unwrap(), None);
    assert_eq!(s.inline_values(), values);
    assert_eq!(s.object_tag_mask(p), values.then_some(expected));
    ids.extend_from_within(..4);
    let mut seen = vec![false; ids.len()];
    s.with_terms(&ids, &mut |i, t| {
        assert!(!seen[i]);
        seen[i] = true;
        assert_eq!(s.resolve(ids[i]).unwrap().as_ref(), t);
    })
    .unwrap();
    assert!(seen.into_iter().all(|v| v));
    for order in Perm::ALL {
        assert_eq!(s.count(order, &[]).unwrap() as usize, terms().len());
    }
}

#[test]
fn old_and_new_snapshots_are_independent_of_process_mode() {
    let tmp = Dir::new();
    for mode in [false, true] {
        let rows = terms().into_iter().map(|t| row("s", t)).collect::<Vec<_>>();
        let m = with(mode, || MemorySnapshot::from_triples(rows.clone()));
        verify(&m, mode);
        let mut bytes = Vec::new();
        m.write_snapshot(&mut bytes).unwrap();
        assert_eq!(&bytes[..8], if mode { b"RDFSNP02" } else { b"RDFSNP01" });
        with(!mode, || {
            verify(&MemorySnapshot::read_snapshot(&bytes[..]).unwrap(), mode)
        });
        let dir = tmp.0.join(format!("b-{mode}"));
        let source = tmp.0.join("source.nt");
        let data = rows
            .iter()
            .cycle()
            .take(1000)
            .map(|t| format!("{t} .\n"))
            .collect::<String>();
        fs::write(&source, data).unwrap();
        with(mode, || {
            crate::build_disk_snapshot_with_workers(&dir, Some(&source), 2)
        })
        .unwrap();
        let manifest = fs::read(dir.join("MANIFEST")).unwrap();
        assert_eq!(&manifest[..8], if mode { b"RDFSNAP8" } else { b"RDFSNAP6" });
        let disk = with(!mode, || DiskSnapshot::open(&dir)).unwrap();
        disk.verify().unwrap();
        disk.verify_with_scratch(&tmp.0).unwrap();
        verify(&disk, mode);
        if mode {
            let mut bad = manifest;
            *bad.last_mut().unwrap() ^= 1;
            fs::write(dir.join("MANIFEST"), bad).unwrap();
            assert!(DiskSnapshot::open(&dir).is_err());
        }
    }
}

#[test]
fn delta_prioritizes_old_ids_and_compaction_keeps_one_term_per_spelling() {
    let tmp = Dir::new();
    let p = tmp.0.join("input.nt");
    fs::write(&p, format!("{} .\n", row("s", int("5")))).unwrap();
    let dir = tmp.0.join("db");
    let store = with(false, || open_disk(&dir, Some(&p))).unwrap();
    let old = store.snapshot();
    let five = Term::from(int("5"));
    let old_id = old.lookup(&five).unwrap().unwrap();
    assert_eq!(id_tag::of(old_id), id_tag::LITERAL);
    let six = Term::from(int("6"));
    let alt = Term::from(int("06"));
    let add = [
        row("t", five.clone()),
        row("t", six.clone()),
        row("s", alt.clone()),
    ]
    .map(|t| (Change::Insert, t));
    assert_eq!(with(true, || store.commit(&add)).unwrap(), 3);
    let current = store.snapshot();
    assert_eq!(old.lookup(&six).unwrap(), None);
    assert_eq!(current.lookup(&five).unwrap(), Some(old_id));
    assert_eq!(
        current.lookup(&six).unwrap(),
        value_id::try_encode_canonical(&six)
    );
    assert_eq!(
        id_tag::of(current.lookup(&alt).unwrap().unwrap()),
        id_tag::DELTA
    );
    drop(store);
    let store = with(true, || open_disk(&dir, None)).unwrap();
    assert_eq!(store.snapshot().lookup(&five).unwrap(), Some(old_id));
    assert_eq!(
        store.snapshot().lookup(&six).unwrap(),
        value_id::try_encode_canonical(&six)
    );
    store.compact().unwrap();
    let next = store.snapshot();
    let pred = next.lookup(&node("p").into()).unwrap().unwrap();
    let check = |term: &Term, n| {
        let id = next.lookup(term).unwrap().unwrap();
        assert_eq!(next.resolve(id).unwrap(), *term);
        assert_eq!(next.count(Perm::Pos, &[pred, id]).unwrap(), n);
    };
    check(&five, 2);
    check(&six, 1);
    check(&alt, 1);
    assert_eq!(
        next.lookup(&five).unwrap(),
        value_id::try_encode_canonical(&five)
    );
    assert_eq!(
        next.object_tag_mask(pred),
        Some((1 << id_tag::LITERAL) | (1 << id_tag::INLINE_INT))
    );
    assert_eq!(current.lookup(&five).unwrap(), Some(old_id));
    assert_eq!(
        store
            .commit(&[(Change::Delete, row("t", six.clone()))])
            .unwrap(),
        1
    );
    assert_eq!(
        store
            .commit(&[(Change::Insert, row("t", int("07")))])
            .unwrap(),
        1
    );
    assert_ne!(
        store.snapshot().object_tag_mask(pred).unwrap() & (1 << id_tag::DELTA),
        0
    );
    drop(store);
    let reopened = with(false, || open_disk(&dir, None)).unwrap();
    let now = reopened.snapshot();
    assert_eq!(
        now.count(Perm::Pos, &[pred, now.lookup(&six).unwrap().unwrap()])
            .unwrap(),
        0
    );
    assert_eq!(now.count(Perm::Spo, &[]).unwrap(), 4);
}

#[test]
fn named_graph_only_value_is_still_an_interned_term() {
    let tmp = Dir::new();
    let dir = tmp.0.join("store");
    let store = with(true, || open_disk(&dir, None)).unwrap();
    let name = node("g");
    let t = row("s", int("42"));
    store
        .commit_dataset(&[DatasetChange::Quad(
            GraphTarget::Named(name.clone()),
            Change::Insert,
            t.clone(),
        )])
        .unwrap();
    store.compact().unwrap();
    drop(store);
    let store = open_disk(&dir, None).unwrap();
    let snap = store.snapshot();
    let id = snap.lookup(&t.object).unwrap().unwrap();
    assert_eq!(Some(id), value_id::try_encode_canonical(&t.object));
    assert_eq!(snap.count(Perm::Osp, &[id]).unwrap(), 0);
    let graph = snap
        .graph(snap.lookup(&name.into()).unwrap().unwrap())
        .unwrap()
        .unwrap();
    assert_eq!(graph.count(Perm::Osp, &[id]).unwrap(), 1);
    assert!(snap.lookup(&int("43").into()).unwrap().is_none());
    drop((snap, store));

    // A missing supplemental row is a semantic error even when the
    // replacement directory is well-formed and every checksum agrees.
    let current = fs::read_to_string(dir.join("CURRENT")).unwrap();
    let base = dir.join(current.split_whitespace().last().unwrap());
    DiskSnapshot::open(&base).unwrap().verify().unwrap();
    let file = base.join("values");
    crate::disk_index::write_index::<3>(fs::File::create(&file).unwrap(), std::iter::empty())
        .unwrap();
    let identity = crate::disk_index::DiskIndex::<3>::open(&file)
        .unwrap()
        .identity();
    let path = base.join("MANIFEST");
    let mut manifest = fs::read(&path).unwrap();
    let last = manifest.len() - identity.len();
    manifest[last..].copy_from_slice(&identity);
    fs::write(path, manifest).unwrap();
    let err = DiskSnapshot::open(&base).unwrap().verify().unwrap_err();
    assert!(err.to_string().contains("unknown inline value"), "{err}");
}

#[cfg(feature = "rdf-12")]
#[test]
fn parts_only_value_is_interned_and_resolves() {
    let tmp = Dir::new();
    let t = row("s", Term::Triple(Box::new(row("inner", int("7")))));
    let snap = with(true, || MemorySnapshot::from_triples([t.clone()]));
    let dir = tmp.0.join("b");
    crate::write_disk_snapshot(&dir, &snap).unwrap();
    let disk = DiskSnapshot::open(&dir).unwrap();
    disk.verify().unwrap();
    let tt = disk.lookup(&t.object).unwrap().unwrap();
    let [_, _, o] = disk.triple_term_parts(tt).unwrap().unwrap();
    assert_eq!(disk.lookup(&int("7").into()).unwrap(), Some(o));
    assert_eq!(id_tag::of(o), id_tag::INLINE_INT);
}

fn memory_fold_fixture(values: bool) -> MemorySnapshot {
    with(values, || {
        MemorySnapshot::from_triples([
            row("s", int("+1")),
            row("s", int("-1")),
            row("s", Literal::from(i64::MAX)),
            row("other", int("9")),
        ])
    })
}

fn check_memory_sum(snap: &impl Snapshot, total: Option<i64>) {
    let query = "SELECT (SUM(?v) AS ?sum) WHERE { <urn:s> <urn:p> ?v }";
    let triplelight_exec::QueryResult::Solutions { rows, .. } =
        triplelight_exec::query(snap, query).unwrap()
    else {
        unreachable!()
    };
    let expected: Option<Term> = total.map(|v| Literal::from(v).into());
    assert_eq!(rows, vec![vec![expected]]);
}

#[test]
fn memory_fold_positions_survive_overlay_changes() {
    use crate::store::Overlay;
    use std::sync::Arc;

    // Insertion order adds +1, -1, MAX. Raw IDs would put MAX before
    // the inline -1 and produce an unbound result on checked overflow.
    let base = memory_fold_fixture(true);
    check_memory_sum(&base, Some(i64::MAX));
    let initial = Overlay::from_base(Arc::new(base));
    check_memory_sum(&initial, Some(i64::MAX));

    // Both additions follow the base. The inline -2 occupies the same
    // insertion slot as the following dictionary exception +2.
    let debit = row("s", int("-2"));
    let (added, n) = initial
        .with_changes(&[
            (Change::Insert, debit.clone()),
            (Change::Insert, row("s", int("+2"))),
        ])
        .unwrap();
    assert_eq!(n, 2);
    check_memory_sum(&added, Some(i64::MAX));
    let (removed, n) = added
        .with_changes(&[(Change::Delete, debit.clone())])
        .unwrap();
    assert_eq!(n, 1);
    check_memory_sum(&removed, None);
    let (restored, n) = removed.with_changes(&[(Change::Insert, debit)]).unwrap();
    assert_eq!(n, 1);
    check_memory_sum(&restored, Some(i64::MAX));
    check_memory_sum(&initial, Some(i64::MAX));
}

#[test]
fn memory_fold_positions_survive_portable_snapshot_roundtrip() {
    for values in [false, true] {
        let original = memory_fold_fixture(values);
        let mut stream = Vec::new();
        original.write_snapshot(&mut stream).unwrap();
        let restored = with(!values, || {
            MemorySnapshot::read_snapshot(&stream[..]).unwrap()
        });
        check_memory_sum(&restored, Some(i64::MAX));

        // Earlier writers declared every dictionary in ID order. Restore
        // that layout and verify the old stream's IDs and terms still load.
        let mut legacy = stream[..16].to_vec();
        for (id, term) in original.terms() {
            let text = term.to_string();
            legacy.extend_from_slice(&id.0.to_le_bytes());
            legacy.extend_from_slice(&(text.len() as u64).to_le_bytes());
            legacy.extend_from_slice(text.as_bytes());
        }
        legacy.extend_from_slice(&stream[legacy.len()..]);
        if !values {
            assert_eq!(stream, legacy);
        }
        let old = MemorySnapshot::read_snapshot(&legacy[..]).unwrap();
        assert_eq!(old.terms(), original.terms());
        assert_eq!(old.count(Perm::Spo, &[]).unwrap(), 4);
    }
}
