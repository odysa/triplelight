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
    convert_unified(&a, true).unwrap();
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
    convert_unified(&dir, true).unwrap();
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
        assert!(convert_unified(&dir, true).is_err(), "{name} must be rejected");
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
    convert_unified(&dir, true).unwrap();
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
    // Size the budget so the whole dictionary fits with two average blocks to spare, then ask for most of it for an
    // operator. The slack keeps the fill independent of how admission sizes a block: a path that decides on an
    // estimate before decoding (larger than the charged heap) must still admit the last block, so the fill does not
    // hinge on one block landing exactly on the limit.
    let probe = MemoryManager::new(1 << 30);
    let blocks = |i: &LazyIndex| i.cache.shards.iter().map(|s| s.lock().unwrap().keys.len()).sum::<usize>();
    let (full, probe_blocks) = {
        let i = LazyIndex::open_shared(&path, Order::Id, DictionaryCache::with_shares(1 << 30, 3, Arc::clone(&probe))).unwrap();
        i.with_ids(&ids, &mut |_, _| {}).unwrap();
        assert_eq!(probe.total(), i.cache.held(), "the probe's manager holds only the dictionary");
        (i.cache.held(), blocks(&i))
    };
    let limit = full + 2 * full / probe_blocks;
    let mm = MemoryManager::new(limit);
    let index = LazyIndex::open_shared(&path, Order::Id, DictionaryCache::with_shares(1 << 30, 3, Arc::clone(&mm))).unwrap();
    index.with_ids(&ids, &mut |_, _| {}).unwrap();
    assert_eq!(index.cache.held(), full, "cached {} of {probe_blocks} blocks; manager total {}, free {}, cache pool {}",
        blocks(&index), mm.total(), mm.free(), mm.used(Pool::Cache));
    let want = limit - full / 2;
    let r = mm.reserve(Pool::Operator, want).expect("the dictionary gives blocks back");
    assert!(index.cache.held() <= limit - want, "held {} of {full}", index.cache.held());
    assert_eq!(mm.used(Pool::Cache), index.cache.held(), "evicted bytes are uncharged");
    assert!(mm.total() <= mm.limit());
    // Past the floor (limit / 10) the cache keeps its blocks and the reservation spills instead (eviction frees
    // whole blocks, so it may end up to one block under the floor).
    assert!(mm.reserve(Pool::Operator, limit - want).is_err());
    assert!(index.cache.held() * 20 >= limit, "kept about its floor: {} of {limit}", index.cache.held());
    drop(r);
    std::fs::remove_dir_all(&dir).unwrap();
}

/// Records (does not bound) how the output path's admission estimate compares with the heap a cached block is charged:
/// the estimate is made before decoding (`block_or_bytes`: bytes plus 136 per entry), the charge after (`rows_of`).
/// An estimate above the charge leaves a cache filled by misses short of its limit. Run with `--nocapture`.
#[test]
fn the_output_admission_estimate_against_the_charge() {
    let dir = std::env::temp_dir().join(format!("rdf-lazy-dict-estimate-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let entries: Vec<(TermId, Term)> = (0..40_000).map(|i| (TermId(1 + i), NamedNode::new(format!("urn:t{i:05}")).unwrap().into())).collect();
    let path = dir.join("id");
    write_index(&path, Order::Id, entries.into_iter().map(Ok)).unwrap();
    let index = LazyIndex::open_shared(&path, Order::Id, DictionaryCache::with_shares(1 << 30, 3, crate::memory_manager::MemoryManager::new(1 << 30))).unwrap();
    let mut ratios: Vec<f64> = (0..index.entries.len()).map(|block| {
        let bytes = index.read_verified(block, None).unwrap();
        // The same estimate `block_or_bytes` makes.
        let count = term_block_codec::count(&index.format.entries(&bytes).unwrap().0).unwrap();
        let estimate = bytes.len().saturating_add(count * (8 + 128));
        let (_, charge) = index.rows_of(block, &bytes).unwrap();
        estimate as f64 / charge as f64
    }).collect();
    ratios.sort_by(f64::total_cmp);
    eprintln!("output admission estimate / charge over {} blocks: min {:.3}, median {:.3}, max {:.3}",
        ratios.len(), ratios[0], ratios[ratios.len() / 2], ratios[ratios.len() - 1]);
    assert!(ratios.iter().all(|r| r.is_finite() && *r > 0.0));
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

/// The dictionary uses cache budget the index files leave unclaimed, beyond its three shares, and gives it back
/// as they claim it: the caches together stay within the cache budget, and the dictionary keeps its share.
#[test]
fn the_dictionary_borrows_unclaimed_cache_budget_and_gives_it_back() {
    use crate::memory_manager::{MemoryManager, Pool};
    let dir = std::env::temp_dir().join(format!("rdf-lazy-dict-borrow-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let entries: Vec<(TermId, Term)> = (0..40_000).map(|i| (TermId(1 + i), NamedNode::new(format!("urn:t{i:05}")).unwrap().into())).collect();
    let path = dir.join("id");
    write_index(&path, Order::Id, entries.clone().into_iter().map(Ok)).unwrap();
    let ids: Vec<TermId> = entries.iter().map(|e| e.0).collect();
    let probe = MemoryManager::new(1 << 30);
    let full = { let i = LazyIndex::open_shared(&path, Order::Id, DictionaryCache::with_shares(1 << 30, 9, Arc::clone(&probe))).unwrap(); i.with_ids(&ids, &mut |_, _| {}).unwrap(); i.cache.held() };
    // A cache budget the whole dictionary fits in, though its three of nine shares would hold only about half.
    let cache_bytes = full + full / 4;
    let share = cache_bytes * 3 / 9;
    let mm = MemoryManager::new(1 << 30);
    let index = LazyIndex::open_shared(&path, Order::Id, DictionaryCache::with_shares(cache_bytes, 9, Arc::clone(&mm))).unwrap();
    // Admission samples a first miss, so two passes settle what the budget allows.
    for _ in 0..2 { index.with_ids(&ids, &mut |_, _| {}).unwrap() }
    assert_eq!(index.cache.held(), full, "with the index files idle the whole dictionary stays cached");
    // The index files claim their part block by block, asking the dictionary to repay before each, as their
    // budget does. Every claim gets its whole need (so no index miss is added by the borrow), the caches never
    // exceed the cache budget, and the dictionary stops repaying at its share.
    let block = { let i = LazyIndex::open_shared(&path, Order::Id, DictionaryCache::with_shares(1 << 30, 9, MemoryManager::new(1 << 30))).unwrap(); i.with_ids(&ids[..1], &mut |_, _| {}).unwrap(); i.cache.held() };
    let cache = &index.cache;
    // The same base's index files, as their block budget reports them to the dictionary.
    let indexes = Arc::new(std::sync::atomic::AtomicUsize::new(0));
    cache.count_base_indexes(Box::new({ let indexes = Arc::clone(&indexes); move || indexes.load(std::sync::atomic::Ordering::Relaxed) }));
    let mut claimed = 0;
    while claimed + block <= cache_bytes - share {
        cache.repay(block);
        assert!(mm.used(Pool::Cache) + block <= cache_bytes, "an index claim at {claimed} found no room");
        mm.charge_cache_admitted(block);
        indexes.fetch_add(block, std::sync::atomic::Ordering::Relaxed);
        claimed += block;
        assert!(mm.used(Pool::Cache) <= cache_bytes, "caches {} over budget {cache_bytes}", mm.used(Pool::Cache));
    }
    // Eviction frees whole blocks, so each of the 16 shards may end up to one block under its share.
    assert!(cache.held() <= share + block, "back to its share: held {} of {share}", cache.held());
    assert!(cache.held() + 16 * block >= share, "never below its share: held {} of {share}", cache.held());
    // Each shard repays only what it holds above its sixteenth, so more recalls end within a block per shard,
    // and the dictionary keeps its share less at most a block per shard; its own misses no longer grow it.
    let mut recalls = 0;
    while cache.repay(block) > 0 { recalls += 1; assert!(recalls <= 16, "repays stop at the shards' floors"); }
    assert!(cache.held() + 16 * block >= share, "never below its share: held {} of {share}", cache.held());
    assert!(mm.used(Pool::Cache) <= cache_bytes);
    let held = cache.held();
    index.with_ids(&ids, &mut |_, _| {}).unwrap();
    assert!(cache.held() <= held.max(share) + block, "held {} after a pass, share {share}", cache.held());
    mm.uncharge_cache(claimed);
    drop(index);
    assert_eq!(mm.used(Pool::Cache), 0);
    std::fs::remove_dir_all(&dir).unwrap();
}

/// With the dictionary kept to its share (`Policy::DictRecallOff`, and `Policy::Fixed`), the same idle index files
/// lend nothing: the dictionary stays within its three shares, plus at most a block per shard.
#[test]
fn a_policy_without_lending_keeps_the_dictionary_to_its_share() {
    use crate::memory_manager::{MemoryManager, Policy};
    let dir = std::env::temp_dir().join(format!("rdf-lazy-dict-noborrow-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let entries: Vec<(TermId, Term)> = (0..40_000).map(|i| (TermId(1 + i), NamedNode::new(format!("urn:t{i:05}")).unwrap().into())).collect();
    let path = dir.join("id");
    write_index(&path, Order::Id, entries.clone().into_iter().map(Ok)).unwrap();
    let ids: Vec<TermId> = entries.iter().map(|e| e.0).collect();
    let full = { let i = LazyIndex::open_shared(&path, Order::Id, DictionaryCache::with_shares(1 << 30, 9, MemoryManager::new(1 << 30))).unwrap(); i.with_ids(&ids, &mut |_, _| {}).unwrap(); i.cache.held() };
    let block = { let i = LazyIndex::open_shared(&path, Order::Id, DictionaryCache::with_shares(1 << 30, 9, MemoryManager::new(1 << 30))).unwrap(); i.with_ids(&ids[..1], &mut |_, _| {}).unwrap(); i.cache.held() };
    let cache_bytes = full + full / 4;
    let share = cache_bytes * 3 / 9;
    for policy in [Policy::DictRecallOff, Policy::Fixed] {
        let mm = MemoryManager::with_policy(1 << 30, policy, cache_bytes);
        let index = LazyIndex::open_shared(&path, Order::Id, DictionaryCache::with_shares(cache_bytes, 9, Arc::clone(&mm))).unwrap();
        for _ in 0..2 { index.with_ids(&ids, &mut |_, _| {}).unwrap() }
        assert!(index.cache.held() <= share + 16 * block, "{policy:?}: held {} of share {share}", index.cache.held());
        assert!(index.cache.held() < full, "{policy:?}: the whole dictionary would need borrowing");
    }
    std::fs::remove_dir_all(&dir).unwrap();
}

use crate::test_heap as requested;

/// The cache charge of a decoded block is the heap it holds, within 5% of the requested bytes: every term kind
/// (long strings included) and dictionaries shaped like LUBM and like BSBM, every block of each.
#[test]
fn a_cached_block_is_charged_its_requested_heap() {
    use crate::memory_manager::MemoryManager;
    use triplelight_rdf::BlankNode;
    let xsd = |t: &str| NamedNode::new(format!("http://www.w3.org/2001/XMLSchema#{t}")).unwrap();
    let every_kind: Vec<Term> = (0..1500u64).map(|i| match i % 8 {
        0 => NamedNode::new(format!("http://example.org/resource/{i}")).unwrap().into(),
        1 => BlankNode::new(format!("b{i}x")).unwrap().into(),
        2 => BlankNode::new_from_unique_id(u128::from(i)).into(),
        3 => Literal::new_simple_literal(format!("plain {i}")).into(),
        4 => Literal::new_typed_literal(i.to_string(), xsd("integer")).into(),
        5 => Literal::new_typed_literal(format!("v{i}"), NamedNode::new("http://example.org/type").unwrap()).into(),
        6 => Literal::new_language_tagged_literal(format!("bonjour {i}"), "fr-CA").unwrap().into(),
        _ => Literal::new_simple_literal("long text ".repeat(50 + (i as usize % 400))).into(),
    }).collect();
    let lubm: Vec<Term> = (0..3000u64).map(|i| {
        let (u, d) = (i / 600, i / 60 % 10);
        match i % 3 {
            0 => NamedNode::new(format!("http://www.Department{d}.University{u}.edu/GraduateStudent{i}")).unwrap().into(),
            1 => Literal::new_simple_literal(format!("GraduateStudent{i}@Department{d}.University{u}.edu")).into(),
            _ => Literal::new_simple_literal(format!("GraduateStudent{i}")).into(),
        }
    }).collect();
    let bsbm: Vec<Term> = (0..3000u64).map(|i| match i % 4 {
        0 => NamedNode::new(format!("http://www4.wiwiss.fu-berlin.de/bizer/bsbm/v01/instances/dataFromProducer{}/Product{i}", i / 50)).unwrap().into(),
        1 => Literal::new_language_tagged_literal(format!("review {i} ").repeat(20 + (i as usize % 120)), "en").unwrap().into(),
        2 => Literal::new_typed_literal(format!("{}.{:02}", i * 7, i % 100), xsd("decimal")).into(),
        _ => Literal::new_typed_literal(format!("2008-0{}-1{}T00:00:00", 1 + i % 9, i % 10), xsd("dateTime")).into(),
    }).collect();
    let dir = std::env::temp_dir().join(format!("rdf-lazy-dict-heap-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    for (name, terms) in [("every-kind", every_kind), ("lubm", lubm), ("bsbm", bsbm)] {
        let path = dir.join(name);
        write_index(&path, Order::Id, terms.into_iter().enumerate().map(|(i, t)| Ok((TermId(i as u64 + 1), t)))).unwrap();
        let index = LazyIndex::open_shared(&path, Order::Id, DictionaryCache::with_shares(1 << 30, 3, MemoryManager::new(1 << 30))).unwrap();
        assert!(index.entries.len() > 1, "{name}: several blocks");
        for block in 0..index.entries.len() {
            // Reading, checking and decoding free their temporaries before returning: what stays is the block.
            let before = requested::net();
            let (rows, charge) = index.read_block_untimed(block, None).unwrap();
            let cached = Arc::new(rows);
            let real = (requested::net() - before) as f64;
            let ratio = charge as f64 / real;
            assert!((0.95..=1.05).contains(&ratio), "{name} block {block}: charged {charge}, requested {real}, ratio {ratio:.4}");
            drop(cached);
        }
    }
    std::fs::remove_dir_all(&dir).unwrap();
}

#[test]
fn full_parse_is_skipped_only_for_validated_input_outside_tests() {
    // Release behaviour (test_build = false): validated input samples every 4096th record, anything else checks all.
    assert!(!needs_full_parse(true, 1, false));
    assert!(!needs_full_parse(true, 4095, false));
    assert!(needs_full_parse(true, 0, false));
    assert!(needs_full_parse(true, 4096, false));
    for index in [0u64, 1, 2, 4095, 4096, 123_457] {
        assert!(needs_full_parse(false, index, false), "unvalidated input must be fully checked at {index}");
        assert!(needs_full_parse(true, index, true), "tests check every record at {index}");
    }
}

#[test]
fn unvalidated_conversion_rejects_an_invalid_term_anywhere() {
    // `<urn:b >` is not a valid term, and it sits at record index 1, which the 4096th-record sample would not reach.
    let dir = std::env::temp_dir().join(format!("rdf-unified-noncanon-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    legacy_dictionary(&dir, &[((1u64 << 60) | 1, "<urn:a>"), ((1 << 60) | 2, "<urn:b >")]);
    assert!(convert_unified(&dir, false).is_err());
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn term_text_is_a_fixed_point_of_parse_then_print() {
    // The skipped check is sound because the builder writes `Term::to_string` of a parsed term: printing, parsing
    // and printing again must give the same text for every kind of term.
    let texts: Vec<String> = vec![
        "<http://example.org/a>".into(), "<urn:x:y>".into(), "<http://example.org/%C3%A9?q=1#f>".into(),
        "_:b0".into(), "_:node-1.x".into(),
        "\"plain\"".into(), "\"\"".into(), "\"with \\\"quote\\\" and \\n newline \\t tab\"".into(),
        "\"h\u{e9}llo \u{1F600}\"".into(), "\"back\\\\slash\"".into(),
        "\"chat\"@fr".into(), "\"colour\"@en-GB".into(),
        "\"42\"^^<http://www.w3.org/2001/XMLSchema#integer>".into(),
        "\"2026-12-10\"^^<http://www.w3.org/2001/XMLSchema#date>".into(),
        "\"x\"^^<http://example.org/dt>".into(),
    ];
    #[cfg(feature = "rdf-12")]
    let texts = {
        let mut texts = texts;
        texts.push("<<( <urn:s> <urn:p> \"o\"@en )>>".into());
        texts
    };
    for text in texts {
        let term: Term = text.parse().unwrap_or_else(|_| panic!("{text} must parse"));
        let once = term.to_string();
        let again: Term = once.parse().unwrap_or_else(|_| panic!("{once} must parse"));
        assert_eq!(again.to_string(), once, "to_string is not a fixed point for {text}");
    }
}

/// #177 dictionary footprint: where a unified dictionary's bytes go, by term class. Run explicitly, read-only:
/// `TRIPLELIGHT_FOOTPRINT_STORE=<store dir> cargo test -p triplelight-storage --release dictionary_footprint_report -- --ignored --nocapture`.
/// A block's stored bytes are shared among its terms in proportion to their text bytes; the codec tag byte says
/// whether the block is stored raw (front-coded) or as one zstd frame.
#[test]
#[ignore]
fn dictionary_footprint_report() {
    let dir = std::path::PathBuf::from(std::env::var("TRIPLELIGHT_FOOTPRINT_STORE").expect("store directory"));
    let path = dir.join("dictionary.unified");
    let index = LazyIndex::open(&path, Order::Unified).unwrap();
    let file_len = std::fs::metadata(&path).unwrap().len();
    // class -> (terms, text bytes, attributed stored bytes)
    let mut classes = std::collections::BTreeMap::<String, (u64, u64, f64)>::new();
    let mut iri_prefixes = std::collections::HashMap::<String, (u64, u64, f64)>::new();
    let mut codecs = std::collections::BTreeMap::<(u64, u8), (u64, u64, u64)>::new();
    let mut data_bytes = 0u64;
    for i in 0..index.entries.len() {
        let bytes = index.read_verified(i, None).unwrap();
        data_bytes += bytes.len() as u64;
        let (lean_block, lean) = index.format.entries(&bytes).unwrap();
        let mut terms: Vec<(String, String, u64)> = Vec::new();
        let mut kind = 0;
        term_block_codec::walk(&lean_block, lean, &mut |id, text| {
            kind = id_kind(id.0);
            let t = text.as_bytes();
            let class = match t.first() {
                Some(b'<') => "iri".to_string(),
                Some(b'_') => "blank".to_string(),
                Some(b'"') => {
                    let close = text.rfind('"').unwrap_or(0);
                    let tail = &text[close + 1..];
                    let lexical = close.saturating_sub(1);
                    if let Some(dt) = tail.strip_prefix("^^<") {
                        let short = dt.rsplit(['#', '/']).next().unwrap_or(dt).trim_end_matches('>');
                        format!("literal typed {short}")
                    } else if tail.starts_with('@') {
                        "literal lang".to_string()
                    } else if lexical < 64 { "literal plain <64".to_string() } else { "literal plain >=64".to_string() }
                }
                _ => "other".to_string(),
            };
            let prefix = if class == "iri" {
                let end = text.rfind(['/', '#']).map_or(text.len(), |e| e + 1);
                text[..end].to_string()
            } else { String::new() };
            terms.push((class, prefix, t.len() as u64));
            Ok(())
        }).unwrap();
        let text_total: u64 = terms.iter().map(|t| t.2).sum::<u64>().max(1);
        let tag = if matches!(index.format, BlockFormat::Tagged) { bytes[0] } else { 255 };
        let c = codecs.entry((kind, tag)).or_default();
        c.0 += 1; c.1 += terms.len() as u64; c.2 += bytes.len() as u64;
        for (class, prefix, len) in terms {
            let share = bytes.len() as f64 * len as f64 / text_total as f64;
            let e = classes.entry(class).or_default();
            e.0 += 1; e.1 += len; e.2 += share;
            if !prefix.is_empty() {
                let p = iri_prefixes.entry(prefix).or_default();
                p.0 += 1; p.1 += len; p.2 += share;
            }
        }
    }
    let directory = file_len - 8 - data_bytes;
    println!("dictionary file_bytes={file_len} data_bytes={data_bytes} directory_and_footer={directory} blocks={} resident_directory={} identity={}",
        index.entries.len(), index.directory_bytes(), index.identity().iter().map(|b| format!("{b:02x}")).collect::<String>());
    for ((kind, tag), (blocks, terms, bytes)) in codecs { println!("  codec kind={kind} tag={tag} blocks={blocks} terms={terms} bytes={bytes}") }
    for (class, (terms, text, stored)) in classes { println!("  class {class:?} terms={terms} text_bytes={text} stored_bytes={stored:.0}") }
    let mut top: Vec<_> = iri_prefixes.into_iter().collect();
    top.sort_by(|a, b| b.1.2.total_cmp(&a.1.2));
    for (prefix, (terms, text, stored)) in top.into_iter().take(15) { println!("  iri_prefix {prefix:?} terms={terms} text_bytes={text} stored_bytes={stored:.0}") }
}

/// #177 dictionary study: writes every `TRIPLELIGHT_DICT_SAMPLE_EVERY`-th literal block of a unified dictionary, as its
/// lean (uncompressed, front-coded) bytes, one file per block under `TRIPLELIGHT_DICT_SAMPLE_OUT`, so a trained shared
/// zstd dictionary can be measured offline against today's one-frame-per-block coding. Read-only on the store.
#[test]
#[ignore]
fn dictionary_literal_block_sample() {
    let dir = std::path::PathBuf::from(std::env::var("TRIPLELIGHT_FOOTPRINT_STORE").expect("store directory"));
    let out = std::path::PathBuf::from(std::env::var("TRIPLELIGHT_DICT_SAMPLE_OUT").expect("output directory"));
    let every: usize = std::env::var("TRIPLELIGHT_DICT_SAMPLE_EVERY").ok().and_then(|v| v.parse().ok()).unwrap_or(16);
    std::fs::create_dir_all(&out).unwrap();
    let index = LazyIndex::open(&dir.join("dictionary.unified"), Order::Unified).unwrap();
    let kind_of = |e: &Meta| id_kind(u64::from_be_bytes(e.last.as_slice().try_into().unwrap()));
    let first = index.entries.partition_point(|e| kind_of(e) < id_tag::LITERAL);
    let end = index.entries.partition_point(|e| kind_of(e) <= id_tag::LITERAL);
    let (mut files, mut lean_bytes, mut stored_bytes) = (0u64, 0u64, 0u64);
    for i in (first..end).step_by(every.max(1)) {
        let bytes = index.read_verified(i, None).unwrap();
        let (lean, _) = index.format.entries(&bytes).unwrap();
        std::fs::write(out.join(format!("{i:08}.blk")), &lean[..]).unwrap();
        files += 1;
        lean_bytes += lean.len() as u64;
        stored_bytes += bytes.len() as u64;
    }
    println!("dict_sample blocks={files} of {} literal blocks, every={every}, lean_bytes={lean_bytes} stored_bytes={stored_bytes}", end - first);
}

/// #177 level / block-size study (Kaiming 0ec1b0f7, Andy 51bc006a), run by hand on one store:
///   TRIPLELIGHT_FOOTPRINT_STORE=<store> TRIPLELIGHT_DICT_IDS=<file> cargo test --release -p triplelight-storage --lib \
///     dict_level_bench -- --ignored --nocapture
/// If the IDs file does not exist it is written first (every `TRIPLELIGHT_DICT_IDS_EVERY`-th literal ID, default
/// 4099, from this store), so the first arm pins the IDs and every later arm reads the same ones.
/// Prints: literal block count and bytes (stored and decompressed), per-block decode ns (decompress plus parse,
/// bytes already in memory; median and mean over every literal block), and point-lookup ns over the pinned IDs
/// (`with_id`, pass 1 on an empty dictionary cache, pass 2 warm) with decompressed bytes per lookup on a miss.
/// Cold I/O is the caller's: drop the OS page cache before a run to make pass 1 cold.
#[test]
#[ignore]
fn dict_level_bench() {
    use std::time::Instant;
    let dir = std::path::PathBuf::from(std::env::var("TRIPLELIGHT_FOOTPRINT_STORE").expect("store directory"));
    let ids_path = std::path::PathBuf::from(std::env::var("TRIPLELIGHT_DICT_IDS").expect("IDs file"));
    let every: usize = std::env::var("TRIPLELIGHT_DICT_IDS_EVERY").ok().and_then(|v| v.parse().ok()).unwrap_or(4099);
    let index = LazyIndex::open(&dir.join("dictionary.unified"), Order::Unified).unwrap();
    let kind_of = |e: &Meta| id_kind(u64::from_be_bytes(e.last.as_slice().try_into().unwrap()));
    let first = index.entries.partition_point(|e| kind_of(e) < id_tag::LITERAL);
    let end = index.entries.partition_point(|e| kind_of(e) <= id_tag::LITERAL);
    // Per-block decode over every literal block: read and verify first (not timed), then decompress and parse.
    let (mut stored, mut lean_total, mut terms) = (0u64, 0u64, 0u64);
    let mut ns: Vec<u64> = Vec::with_capacity(end - first);
    let mut all_ids: Vec<u64> = Vec::new();
    let write_ids = !ids_path.exists();
    for i in first..end {
        let bytes = index.read_verified(i, None).unwrap();
        stored += bytes.len() as u64;
        lean_total += index.format.entries(&bytes).unwrap().0.len() as u64;
        let t = Instant::now();
        let rows = index.format.decode(&bytes, false).unwrap();
        ns.push(t.elapsed().as_nanos() as u64);
        terms += rows.len() as u64;
        if write_ids { all_ids.extend(rows.iter().map(|(id, _)| id.0)) }
    }
    let blocks = ns.len() as u64;
    let mean = ns.iter().sum::<u64>() / blocks.max(1);
    ns.sort_unstable();
    println!("dict_bench literal_blocks={blocks} terms={terms} stored_bytes={stored} decompressed_bytes={lean_total} \
              decode_ns_median={} decode_ns_mean={mean} decode_ns_per_term={:.1}",
             ns[ns.len() / 2], ns.iter().sum::<u64>() as f64 / terms.max(1) as f64);
    if write_ids {
        let pinned: Vec<String> = all_ids.iter().step_by(every.max(1)).map(|id| id.to_string()).collect();
        std::fs::write(&ids_path, pinned.join("\n") + "\n").unwrap();
        println!("dict_bench wrote {} pinned IDs (every {every}) to {}", pinned.len(), ids_path.display());
    }
    let ids: Vec<TermId> = std::fs::read_to_string(&ids_path).unwrap().lines().map(|l| TermId(l.parse().unwrap())).collect();
    // The decompressed size of the block each ID sits in: what a miss decodes.
    let block_of = |id: TermId| index.entries.partition_point(|e| e.last.as_slice() < id.0.to_be_bytes().as_slice());
    let miss_bytes: u64 = ids.iter().map(|&id| {
        let bytes = index.read_verified(block_of(id), None).unwrap();
        index.format.entries(&bytes).unwrap().0.len() as u64
    }).sum();
    index.clear_cache().unwrap();
    for pass in 1..=2 {
        let mut lat: Vec<u64> = Vec::with_capacity(ids.len());
        let mut found = 0u64;
        for &id in &ids {
            let t = Instant::now();
            index.with_id(id, &mut |_| found += 1).unwrap();
            lat.push(t.elapsed().as_nanos() as u64);
        }
        assert_eq!(found as usize, ids.len(), "every pinned ID resolves");
        lat.sort_unstable();
        println!("dict_bench lookup pass={pass} ids={} ns_median={} ns_p90={} ns_mean={} decompressed_bytes_per_miss={}",
                 ids.len(), lat[lat.len() / 2], lat[lat.len() * 9 / 10], lat.iter().sum::<u64>() / lat.len() as u64,
                 miss_bytes / ids.len().max(1) as u64);
    }
}

/// #177 decode screen (Kaiming 8f1f681a, Andy 25ad3379): where a dictionary miss spends its time, per pinned literal ID,
/// with the block's bytes already read and verified (resident file pages, empty decoded-block cache):
///   full      decompress and parse the whole block, then search (today's `with_id` miss)
///   walkblock today's `walk_block` (front-decode every term, parse and check each)
///   walk      decompress, front-decode up to the target, parse only the target
///   untag     decompress only (the floor while blocks are zstd frames)
/// and the same paths for the target's block re-cut into smaller blocks (64 and 128 terms, zstd at the write level),
/// with the stored bytes of the re-cut blocks against the originals. Medians, p90, and walk by the target's position
/// in its block (quartiles). Cold file pages are the caller's (drop the page cache; not on this laptop).
///   TRIPLELIGHT_FOOTPRINT_STORE=<store> TRIPLELIGHT_DICT_IDS=<file> cargo test --release -p triplelight-storage --lib \
///     lazy_dictionary::tests::dict_decode_screen -- --ignored --exact --nocapture
#[test]
#[ignore]
fn dict_decode_screen() {
    use std::time::Instant;
    let dir = std::path::PathBuf::from(std::env::var("TRIPLELIGHT_FOOTPRINT_STORE").expect("store directory"));
    let ids_path = std::path::PathBuf::from(std::env::var("TRIPLELIGHT_DICT_IDS").expect("IDs file"));
    let index = LazyIndex::open(&dir.join("dictionary.unified"), Order::Unified).unwrap();
    let ids: Vec<TermId> = std::fs::read_to_string(&ids_path).unwrap().lines().map(|l| TermId(l.parse().unwrap())).collect();
    let block_of = |id: TermId| index.entries.partition_point(|e| e.last.as_slice() < id.0.to_be_bytes().as_slice());
    let stop = || io::Error::other("found");
    // walk: decompress, front-decode to the target, parse it alone.
    let walk_to = |bytes: &[u8], id: TermId, found: &mut usize| {
        let (entries, lean) = index.format.entries(bytes).unwrap();
        let r = term_block_codec::walk(&entries, lean, &mut |v, text| {
            if v.0 < id.0 { return Ok(()) }
            let mut scratch = None;
            let term = triplelight_rdf::TermRef::parse(text, &mut scratch).map_err(|_| bad("invalid RDF term"))?;
            if v == id { std::hint::black_box(term); *found += 1 }
            Err(stop())
        });
        assert!(r.is_err(), "the walk stops at the target");
    };
    let pct = |v: &mut Vec<u64>, q: usize| { v.sort_unstable(); v[(v.len() - 1) * q / 100] };
    let (mut full, mut wblock, mut walk, mut untag) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
    let mut by_quartile: [Vec<u64>; 4] = Default::default();
    let mut found = 0usize;
    let mut recut: std::collections::BTreeMap<usize, (Vec<u64>, Vec<u64>, Vec<u64>, u64)> = Default::default();
    let mut original_stored = 0u64;
    for &id in &ids {
        let i = block_of(id);
        let bytes = index.read_verified(i, None).unwrap();
        original_stored += bytes.len() as u64;
        let t = Instant::now();
        let rows = index.format.decode(&bytes, false).unwrap();
        let at = rows.partition_point(|(v, _)| v.0 < id.0);
        std::hint::black_box(&rows[at]);
        full.push(t.elapsed().as_nanos() as u64);
        let t = Instant::now();
        index.walk_block(i, &bytes, &[(0, 0, id)], &mut |_, term| { std::hint::black_box(term); }).unwrap();
        wblock.push(t.elapsed().as_nanos() as u64);
        let t = Instant::now();
        walk_to(&bytes, id, &mut found);
        let ns = t.elapsed().as_nanos() as u64;
        walk.push(ns);
        by_quartile[(at * 4 / rows.len()).min(3)].push(ns);
        let t = Instant::now();
        std::hint::black_box(index.format.entries(&bytes).unwrap());
        untag.push(t.elapsed().as_nanos() as u64);
        for size in [64usize, 128] {
            let chunk = &rows[at / size * size..((at / size + 1) * size).min(rows.len())];
            let mut stored_all = 0u64;
            for c in rows.chunks(size) { stored_all += term_block_codec::encode_tagged(c, true).unwrap().len() as u64 }
            let small = term_block_codec::encode_tagged(chunk, true).unwrap();
            let e = recut.entry(size).or_default();
            let t = Instant::now();
            let r = term_block_codec::decode_tagged(&small, false).unwrap();
            std::hint::black_box(&r[r.partition_point(|(v, _)| v.0 < id.0)]);
            e.0.push(t.elapsed().as_nanos() as u64);
            let t = Instant::now();
            walk_to(&small, id, &mut found);
            e.1.push(t.elapsed().as_nanos() as u64);
            let t = Instant::now();
            std::hint::black_box(term_block_codec::untag(&small).unwrap());
            e.2.push(t.elapsed().as_nanos() as u64);
            e.3 += stored_all;
        }
    }
    assert_eq!(found, ids.len() * 3, "every pinned ID was found by every walk");
    println!("decode_screen ids={} block_terms=256(stored) original_stored_bytes={original_stored}", ids.len());
    for (name, v) in [("full", &mut full), ("walkblock", &mut wblock), ("walk", &mut walk), ("untag", &mut untag)] {
        println!("decode_screen size=256 path={name} ns_median={} ns_p90={}", pct(v, 50), pct(v, 90));
    }
    for (q, v) in by_quartile.iter_mut().enumerate() {
        if !v.is_empty() { println!("decode_screen size=256 path=walk position_quartile={} n={} ns_median={}", q + 1, v.len(), pct(v, 50)) }
    }
    for (size, (f, w, u, stored)) in recut.iter_mut() {
        println!("decode_screen size={size} path=full ns_median={} ns_p90={}", pct(f, 50), pct(f, 90));
        println!("decode_screen size={size} path=walk ns_median={} ns_p90={}", pct(w, 50), pct(w, 90));
        println!("decode_screen size={size} path=untag ns_median={} ns_p90={}", pct(u, 50), pct(u, 90));
        println!("decode_screen size={size} stored_bytes={stored} vs_256={:.4}", *stored as f64 / original_stored as f64);
    }
}
