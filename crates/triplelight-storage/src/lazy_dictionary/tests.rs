use super::*;
use triplelight_rdf::{Literal, NamedNode};
fn legacy_dictionary(dir: &std::path::Path, entries: &[(u64, &str)]) {
    let mut bytes = b"RDFDIC01".to_vec();
    bytes.extend_from_slice(&(entries.len() as u64).to_le_bytes());
    for (id, text) in entries {
        bytes.extend_from_slice(&id.to_le_bytes());
        bytes.extend_from_slice(&(text.len() as u64).to_le_bytes());
        bytes.extend_from_slice(text.as_bytes());
    }
    std::fs::write(dir.join("dictionary"), bytes).unwrap();
}

/// Terms in the text order the external build writes: literals (`"`), IRIs (`<`), blank nodes (`_`), with IDs
/// `(kind << 60) | rank`, the rank rising in that global text order.
fn sample_terms() -> Vec<(u64, String)> {
    let mut texts: Vec<String> = (0..700).map(|i| format!("<urn:t{i:04}>")).collect();
    texts.extend((0..300).map(|i| format!("\"lit{i:04}\"")));
    texts.extend((0..40).map(|i| format!("_:b{i:02}")));
    // The same lexical value in its plain, language-tagged and typed forms, and an adjacent lang/typed pair.
    texts.extend(["\"a\"", "\"a\"@en", "\"a\"@en-us", "\"a\"^^<http://example.org/dt>", "\"a\"^^<http://www.w3.org/2001/XMLSchema#integer>"].map(String::from));
    texts.sort();
    texts.dedup();
    texts
        .into_iter()
        .enumerate()
        .map(|(n, t)| {
            let kind = match t.as_bytes()[0] {
                b'<' => 1u64,
                b'_' => 2,
                _ => 3,
            };
            ((kind << 60) | n as u64, t)
        })
        .collect()
}

#[test]
fn unified_dictionary_answers_both_lookups_like_the_two_file_pair() {
    let root = std::env::temp_dir().join(format!("rdf-unified-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&root);
    let (a, b) = (root.join("unified"), root.join("pair"));
    std::fs::create_dir_all(&a).unwrap();
    std::fs::create_dir_all(&b).unwrap();
    let rows = sample_terms();
    let entries: Vec<(u64, &str)> = rows.iter().map(|(i, t)| (*i, t.as_str())).collect();
    legacy_dictionary(&a, &entries);
    legacy_dictionary(&b, &entries);
    convert_unified(&a).unwrap();
    convert_legacy(&b).unwrap();
    assert!(!a.join("dictionary").exists(), "legacy file removed");
    assert_eq!(std::fs::read_dir(&a).unwrap().count(), 1, "only the unified file remains");
    let unified = LazyIndex::open(&a.join(UNIFIED_FILE), Order::Unified).unwrap();
    let by_term = LazyIndex::open(&b.join("dictionary.term"), Order::Term).unwrap();
    let by_id = LazyIndex::open(&b.join("dictionary.id"), Order::Id).unwrap();
    for (id, text) in &rows {
        let from_unified = unified.find_term(text.as_bytes()).unwrap().expect("present");
        let from_pair = by_term.find(text.as_bytes()).unwrap().expect("present");
        assert_eq!(from_unified, from_pair, "{text}");
        assert_eq!(from_unified.0, TermId(*id));
        let (mut u, mut p) = (None, None);
        unified.with_id(TermId(*id), &mut |t| u = Some(t.into_owned())).unwrap();
        by_id.with_id(TermId(*id), &mut |t| p = Some(t.into_owned())).unwrap();
        assert_eq!(u, p, "{text}");
    }
    // Batched lookups in a scrambled order.
    let ids: Vec<TermId> = rows.iter().rev().step_by(7).map(|(i, _)| TermId(*i)).collect();
    let (mut got, mut want) = (vec![None; ids.len()], vec![None; ids.len()]);
    unified.with_ids(&ids, &mut |i, t| got[i] = Some(t.into_owned())).unwrap();
    by_id.with_ids(&ids, &mut |i, t| want[i] = Some(t.into_owned())).unwrap();
    assert_eq!(got, want);
    // Absent terms: before everything, between neighbours, after the last of a kind, wrong kind, empty and odd text.
    for absent in ["\"", "\"a\"@fr", "\"a\"^^<http://example.org/other>", "\"zzz\"", "<urn:t0000", "<urn:t0000>x", "<urn:t9999>", "<", "_:b00x", "_:zz", "_:", "", "x", "\"a"] {
        assert_eq!(unified.find_term(absent.as_bytes()).unwrap(), by_term.find(absent.as_bytes()).unwrap(), "{absent:?}");
        assert!(unified.find_term(absent.as_bytes()).unwrap().is_none(), "{absent:?}");
    }
    assert!(unified.with_id(TermId((1 << 60) | 99_999), &mut |_| ()).is_err());
    // IDs outside every dictionary run, such as the inline kind (15), are errors in both layouts: inline IDs never
    // reach the disk dictionary, they are resolved before it is consulted.
    for odd in [(15u64 << 60) | 5, 7, u64::MAX] {
        assert!(unified.with_id(TermId(odd), &mut |_| ()).is_err(), "{odd:#x}");
        assert!(by_id.with_id(TermId(odd), &mut |_| ()).is_err(), "{odd:#x}");
    }
    std::fs::remove_dir_all(root).unwrap();
}

#[test]
fn unified_dictionary_with_a_missing_kind_still_finds_the_others() {
    let dir = std::env::temp_dir().join(format!("rdf-unified-missing-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    // No blank nodes at all, and the literal run is a single block.
    legacy_dictionary(&dir, &[((3 << 60) | 1, "\"x\""), ((1 << 60) | 2, "<urn:a>"), ((1 << 60) | 3, "<urn:b>")]);
    convert_unified(&dir).unwrap();
    let u = LazyIndex::open(&dir.join(UNIFIED_FILE), Order::Unified).unwrap();
    assert_eq!(u.find_term(b"<urn:b>").unwrap().unwrap().0, TermId((1 << 60) | 3));
    assert_eq!(u.find_term(b"\"x\"").unwrap().unwrap().0, TermId((3 << 60) | 1));
    assert!(u.find_term(b"_:b1").unwrap().is_none());
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn unified_conversion_rejects_disordered_or_mislabelled_input() {
    let root = std::env::temp_dir().join(format!("rdf-unified-bad-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&root);
    for (name, entries) in [
        // Text out of order inside a kind.
        ("unsorted", vec![((1u64 << 60) | 1, "<urn:b>"), ((1 << 60) | 2, "<urn:a>")]),
        // IRI text carrying a literal kind tag.
        ("mislabelled", vec![((3u64 << 60) | 1, "<urn:a>")]),
        // A kind split into two runs.
        ("split", vec![((1u64 << 60) | 1, "<urn:a>"), ((2 << 60) | 2, "_:b"), ((1 << 60) | 3, "<urn:c>")]),
    ] {
        let dir = root.join(name);
        std::fs::create_dir_all(&dir).unwrap();
        legacy_dictionary(&dir, &entries);
        assert!(convert_unified(&dir).is_err(), "{name} must be rejected");
    }
    std::fs::remove_dir_all(root).unwrap();
}

#[test]
fn broken_text_order_fails_verify_but_id_lookups_still_work() {
    let dir = std::env::temp_dir().join(format!("rdf-unified-order-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    // Valid IDs, kinds and last text, but the text order inside the block is broken.
    let rows: Vec<io::Result<(TermId, Term)>> = [(1u64, "urn:c"), (2, "urn:a"), (3, "urn:b")]
        .iter()
        .map(|(n, iri)| Ok((TermId((1 << 60) | n), triplelight_rdf::NamedNode::new(*iri).unwrap().into())))
        .collect();
    let path = dir.join(UNIFIED_FILE);
    write_index_checked(&path, Order::Unified, rows.into_iter(), false).unwrap();
    let u = LazyIndex::open(&path, Order::Unified).unwrap();
    // The cheap load-time guard (kind, IDs, last text) holds, so ID lookups still answer.
    let mut seen = None;
    u.with_id(TermId((1 << 60) | 2), &mut |t| seen = Some(t.to_string())).unwrap();
    assert_eq!(seen.as_deref(), Some("<urn:a>"));
    // The exhaustive check, used by `verify`, rejects it.
    assert!(u.check_text_order().is_err());
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn unified_dictionary_reports_a_corrupt_directory_or_block() {
    let dir = std::env::temp_dir().join(format!("rdf-unified-corrupt-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let rows = sample_terms();
    let entries: Vec<(u64, &str)> = rows.iter().map(|(i, t)| (*i, t.as_str())).collect();
    legacy_dictionary(&dir, &entries);
    convert_unified(&dir).unwrap();
    let path = dir.join(UNIFIED_FILE);
    let good = std::fs::read(&path).unwrap();
    // A flipped byte inside the first block: the directory still opens, the block read fails.
    let mut bad_block = good.clone();
    bad_block[20] ^= 0xff;
    std::fs::write(&path, &bad_block).unwrap();
    let u = LazyIndex::open(&path, Order::Unified).unwrap();
    assert!(u.find_term(rows.iter().find(|(_, t)| t.starts_with('<')).unwrap().1.as_bytes()).is_err() || u.for_each(&mut |_, _| Ok(())).is_err());
    // A flipped byte in the directory fails at open; truncation fails at open.
    let mut bad_dir = good.clone();
    let n = bad_dir.len();
    bad_dir[n - 60] ^= 0xff;
    std::fs::write(&path, &bad_dir).unwrap();
    assert!(LazyIndex::open(&path, Order::Unified).is_err());
    std::fs::write(&path, &good[..good.len() / 2]).unwrap();
    assert!(LazyIndex::open(&path, Order::Unified).is_err());
    // The old two-file readers refuse a unified file and vice versa.
    std::fs::write(&path, &good).unwrap();
    assert!(LazyIndex::open(&path, Order::Id).is_err());
    assert!(LazyIndex::open(&path, Order::Term).is_err());
    std::fs::remove_dir_all(dir).unwrap();
}

/// Dictionary lookup A/B at the layer the Arrow decode uses (`with_ids` over result-sized batches, plus term
/// lookups): a two-file store (`TL_BENCH_OLD`) against a unified one (`TL_BENCH_NEW`) built from the same data.
/// `TL_BENCH_OLD=... TL_BENCH_NEW=... cargo test --release -p triplelight-storage dictionary_lookup_bench -- --ignored --nocapture`
#[test]
#[ignore]
fn dictionary_lookup_bench_two_file_vs_unified() {
    use std::time::Instant;
    let old_dir = std::path::PathBuf::from(std::env::var("TL_BENCH_OLD").expect("TL_BENCH_OLD"));
    let new_dir = std::path::PathBuf::from(std::env::var("TL_BENCH_NEW").expect("TL_BENCH_NEW"));
    let old_id = LazyIndex::open(&old_dir.join("dictionary.id"), Order::Id).unwrap();
    let old_term = LazyIndex::open(&old_dir.join("dictionary.term"), Order::Term).unwrap();
    let unified = LazyIndex::open(&new_dir.join(UNIFIED_FILE), Order::Unified).unwrap();
    // A deterministic sample of IDs and their texts, in scrambled order like a join result.
    let mut ids = Vec::new();
    let mut n = 0u64;
    old_id.for_each(&mut |id, _| { n += 1; if n.is_multiple_of(13) { ids.push(id); } Ok(()) }).unwrap();
    let mut x = 0x9e37_79b9_7f4a_7c15u64;
    for i in (1..ids.len()).rev() {
        x ^= x << 13; x ^= x >> 7; x ^= x << 17;
        ids.swap(i, (x % (i as u64 + 1)) as usize);
    }
    let mut texts = vec![String::new(); ids.len()];
    old_id.with_ids(&ids, &mut |i, t| texts[i] = t.to_string()).unwrap();
    // Same answers first.
    let mut a = vec![None; ids.len()];
    let mut b = vec![None; ids.len()];
    old_id.with_ids(&ids, &mut |i, t| a[i] = Some(t.into_owned())).unwrap();
    unified.with_ids(&ids, &mut |i, t| b[i] = Some(t.into_owned())).unwrap();
    assert_eq!(a, b);
    for text in texts.iter().step_by(97) {
        assert_eq!(old_term.find(text.as_bytes()).unwrap(), unified.find_term(text.as_bytes()).unwrap());
    }
    let by_id = |ix: &LazyIndex, cold: bool| -> f64 {
        if cold { ix.clear_cache().unwrap(); }
        let t = Instant::now();
        for chunk in ids.chunks(4096) { ix.with_ids(chunk, &mut |_, t| { std::hint::black_box(t); }).unwrap(); }
        t.elapsed().as_nanos() as f64 / ids.len() as f64
    };
    let by_text = |find: &dyn Fn(&[u8]), cold: Option<&LazyIndex>| -> f64 {
        if let Some(ix) = cold { ix.clear_cache().unwrap(); }
        let t = Instant::now();
        for text in &texts { find(text.as_bytes()); }
        t.elapsed().as_nanos() as f64 / texts.len() as f64
    };
    // Blocks read and bytes read per cold by-ID pass (needs TRIPLELIGHT_TRACE_BLOCK_CACHE=1); slot 7 serves both.
    for (name, ix) in [("two-file", &old_id), ("unified", &unified)] {
        ix.clear_cache().unwrap();
        let before = super::super::disk_index::cache_trace_snapshot()[7];
        for chunk in ids.chunks(4096) { ix.with_ids(chunk, &mut |_, t| { std::hint::black_box(t); }).unwrap(); }
        let after = super::super::disk_index::cache_trace_snapshot()[7];
        eprintln!("cold by-ID pass, {name}: block misses {}, bytes read {} (trace slot 7)", after[1] - before[1], after[3] - before[3]);
    }
    let mut rows: Vec<(&str, Vec<f64>, Vec<f64>)> = vec![("by ID cold", vec![], vec![]), ("by ID warm", vec![], vec![]), ("by term cold", vec![], vec![]), ("by term warm", vec![], vec![])];
    for round in 0..5 {
        for variant in if round % 2 == 0 { [0, 1] } else { [1, 0] } {
            let (c1, w1, c2, w2) = if variant == 0 {
                (by_id(&old_id, true), by_id(&old_id, false),
                 by_text(&|k| { std::hint::black_box(old_term.find(k).unwrap()); }, Some(&old_term)),
                 by_text(&|k| { std::hint::black_box(old_term.find(k).unwrap()); }, None))
            } else {
                (by_id(&unified, true), by_id(&unified, false),
                 by_text(&|k| { std::hint::black_box(unified.find_term(k).unwrap()); }, Some(&unified)),
                 by_text(&|k| { std::hint::black_box(unified.find_term(k).unwrap()); }, None))
            };
            for (r, v) in rows.iter_mut().zip([c1, w1, c2, w2]) { if variant == 0 { r.1.push(v) } else { r.2.push(v) } }
        }
    }
    for (name, mut o, mut n) in rows {
        o.sort_by(f64::total_cmp);
        n.sort_by(f64::total_cmp);
        eprintln!("{name}: ns per lookup, median of 5 interleaved: two-file {:.0}, unified {:.0}, ratio {:.3}", o[2], n[2], n[2] / o[2]);
    }
}

#[test]
fn dictionary_blocks_are_charged_to_the_shared_budget_and_fit_what_it_leaves() {
    use crate::memory_manager::{MemoryManager, Pool};
    let dir = std::env::temp_dir().join(format!("rdf-lazy-dict-mm-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let entries: Vec<(TermId, Term)> = (0..2000).map(|i| (TermId(1 + i), NamedNode::new(format!("urn:t{i:05}")).unwrap().into())).collect();
    let path = dir.join("id");
    write_index(&path, Order::Id, entries.clone().into_iter().map(Ok)).unwrap();
    let ids: Vec<TermId> = entries.iter().map(|e| e.0).collect();
    let mm = MemoryManager::new(1 << 30);
    let index = LazyIndex::open_shared(&path, Order::Id, DictionaryCache::with_shares(1 << 30, 3, Arc::clone(&mm))).unwrap();
    index.with_ids(&ids, &mut |_, _| {}).unwrap();
    let held = |i: &LazyIndex| i.cache.held();
    assert!(held(&index) > 0);
    assert_eq!(mm.used(Pool::Cache), held(&index), "every cached byte is charged");
    index.clear_cache().unwrap();
    assert_eq!(mm.total(), 0);
    // Another pool holds all but 1 KiB: the dictionary admits only what is left.
    index.with_ids(&ids, &mut |_, _| {}).unwrap();
    let full = held(&index);
    index.clear_cache().unwrap();
    let _other = mm.reserve(Pool::Operator, (1 << 30) - 1024).unwrap();
    index.with_ids(&ids, &mut |_, _| {}).unwrap();
    assert!(held(&index) <= 1024 && held(&index) < full, "admitted {} of {full}", held(&index));
    assert!(mm.total() <= mm.limit());
    drop(index);
    assert_eq!(mm.used(Pool::Cache), 0, "a dropped cache gives its bytes back");
    std::fs::remove_dir_all(&dir).unwrap();
}

#[test]
fn a_reservation_takes_dictionary_blocks_back_down_to_the_floor() {
    use crate::memory_manager::{MemoryManager, Pool};
    let dir = std::env::temp_dir().join(format!("rdf-lazy-dict-evict-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let entries: Vec<(TermId, Term)> = (0..40_000).map(|i| (TermId(1 + i), NamedNode::new(format!("urn:t{i:05}")).unwrap().into())).collect();
    let path = dir.join("id");
    write_index(&path, Order::Id, entries.clone().into_iter().map(Ok)).unwrap();
    let ids: Vec<TermId> = entries.iter().map(|e| e.0).collect();
    // Size the budget so the whole dictionary just fits, then ask for most of it for an operator.
    let probe = MemoryManager::new(1 << 30);
    let full = { let i = LazyIndex::open_shared(&path, Order::Id, DictionaryCache::with_shares(1 << 30, 3, Arc::clone(&probe))).unwrap(); i.with_ids(&ids, &mut |_, _| {}).unwrap(); i.cache.held() };
    let mm = MemoryManager::new(full);
    let index = LazyIndex::open_shared(&path, Order::Id, DictionaryCache::with_shares(1 << 30, 3, Arc::clone(&mm))).unwrap();
    index.with_ids(&ids, &mut |_, _| {}).unwrap();
    assert_eq!(index.cache.held(), full);
    let want = full / 2;
    let r = mm.reserve(Pool::Operator, want).expect("the dictionary gives blocks back");
    assert!(index.cache.held() <= full - want, "held {} of {full}", index.cache.held());
    assert_eq!(mm.used(Pool::Cache), index.cache.held(), "evicted bytes are uncharged");
    assert!(mm.total() <= mm.limit());
    // Past the floor (limit / 10) the cache keeps its blocks and the reservation spills instead (eviction frees
    // whole blocks, so it may end up to one block under the floor).
    assert!(mm.reserve(Pool::Operator, full - want).is_err());
    assert!(index.cache.held() * 20 >= full, "kept about its floor: {} of {full}", index.cache.held());
    drop(r);
    std::fs::remove_dir_all(&dir).unwrap();
}

#[test]
fn dual_indexes_roundtrip_cross_blocks_and_report_corruption() {
    let dir = std::env::temp_dir().join(format!("rdf-lazy-dict-{}", std::process::id()));
    std::fs::create_dir(&dir).unwrap();
    let mut entries: Vec<(TermId, Term)> = (0..600)
        .map(|i| {
            (
                TermId(1 + i),
                NamedNode::new(format!("urn:t{i:04}")).unwrap().into(),
            )
        })
        .collect();
    entries.push((
        TermId(u64::MAX),
        Literal::new_simple_literal("short").into(),
    ));
    let id_path = dir.join("id");
    let term_path = dir.join("term");
    entries.sort_unstable_by_key(|(id, _)| id.0);
    write_index(&id_path, Order::Id, entries.clone().into_iter().map(Ok)).unwrap();
    entries.sort_unstable_by_key(|(_, t)| t.to_string());
    write_index(&term_path, Order::Term, entries.clone().into_iter().map(Ok)).unwrap();
    let shared = DictionaryCache::new();
    let ids = LazyIndex::open_shared(&id_path, Order::Id, Arc::clone(&shared)).unwrap();
    let terms = LazyIndex::open_shared(&term_path, Order::Term, shared).unwrap();
    for (id, term) in &entries {
        assert_eq!(
            terms.find(term.to_string().as_bytes()).unwrap(),
            Some((*id, term.clone()))
        );
        ids.with_id(*id, &mut |t| assert_eq!(t.into_owned(), *term))
            .unwrap();
    }
    let batch = [TermId(u64::MAX), TermId(1), TermId(599), TermId(1)];
    let mut found = vec![None; batch.len()];
    ids.with_ids(&batch, &mut |i, t| found[i] = Some(t.into_owned()))
        .unwrap();
    for (position, id) in batch.iter().enumerate() {
        assert_eq!(
            found[position],
            entries
                .iter()
                .find(|(candidate, _)| candidate == id)
                .map(|(_, t)| t.clone())
        );
    }
    let mut called = false;
    assert!(ids.with_id(TermId(0), &mut |_| called = true).is_err());
    assert!(!called);
    assert!(terms.find(b"<urn:missing>").unwrap().is_none());
    drop(ids);
    drop(terms);
    let mut bytes = std::fs::read(&term_path).unwrap();
    bytes[8] ^= 1;
    std::fs::write(&term_path, &bytes).unwrap();
    let terms = LazyIndex::open(&term_path, Order::Term).unwrap();
    assert!(terms.find(entries[0].1.to_string().as_bytes()).is_err());
    drop(terms);
    std::fs::remove_dir_all(dir).unwrap();
}
