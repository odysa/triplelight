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
    let mut ratios: Vec<f64> = (0..index.dir.len()).map(|block| {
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
        assert!(index.dir.len() > 1, "{name}: several blocks");
        for block in 0..index.dir.len() {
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

/// Enough terms for a hundred-odd blocks in each order (103 unified, 102 in the pair), none a multiple of 4, so 4-entry
/// leaves end with a partial one: `(kind << 60) | rank` IDs as `sample_terms` gives them.
fn paged_test_terms() -> Vec<(u64, String)> {
    let mut texts: Vec<String> = (0..15_500).map(|i| format!("<urn:p{i:05}>")).collect();
    texts.extend((0..9_000).map(|i| format!("\"v{i:05}\"")));
    texts.extend((0..1_500).map(|i| format!("_:n{i:04}")));
    texts.sort();
    texts.into_iter().enumerate().map(|(n, t)| ((text_kind(t.as_bytes()).unwrap() << 60) | n as u64, t)).collect()
}
/// Opens `path` with a paged directory of `k` entries per leaf and a cache of `cap` leaves, or flat for `k == 0`,
/// whatever the environment says.
fn open_paged(path: &std::path::Path, order: Order, k: usize, cap: usize) -> LazyIndex {
    crate::disk_index::paged_directory_on_this_thread(Some((k, cap)));
    let index = LazyIndex::open(path, order);
    crate::disk_index::paged_directory_on_this_thread(None);
    index.unwrap()
}

/// A paged dictionary directory (resident fences, leaves read on demand) answers every lookup as the flat one does, in
/// all three orders, over 4-entry leaves with a partial last one through a 2-leaf cache: terms by text and by ID, one
/// at a time and batched, text lower bounds, absent texts and IDs, scans and the seal's checks. It charges a fraction
/// of the flat directory, the same figure before and after the reads.
#[test]
fn a_paged_dictionary_directory_answers_like_the_flat_one() {
    let root = std::env::temp_dir().join(format!("rdf-dict-paged-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&root);
    let (a, b) = (root.join("unified"), root.join("pair"));
    std::fs::create_dir_all(&a).unwrap();
    std::fs::create_dir_all(&b).unwrap();
    let rows = paged_test_terms();
    let entries: Vec<(u64, &str)> = rows.iter().map(|(i, t)| (*i, t.as_str())).collect();
    legacy_dictionary(&a, &entries);
    legacy_dictionary(&b, &entries);
    convert_unified(&a, true).unwrap();
    convert_legacy(&b).unwrap();
    let ids: Vec<TermId> = rows.iter().rev().step_by(3).chain(rows.iter().step_by(5)).map(|(i, _)| TermId(*i)).collect();
    for (path, order) in [(a.join(UNIFIED_FILE), Order::Unified), (b.join("dictionary.term"), Order::Term), (b.join("dictionary.id"), Order::Id)] {
        let name = path.display().to_string();
        let (flat, paged) = (open_paged(&path, order, 0, 0), open_paged(&path, order, 4, 2));
        assert!(matches!(flat.dir, Directory::Flat(_)) && matches!(paged.dir, Directory::Paged(_)), "{name}");
        assert!(paged.dir.len() > 100 && paged.dir.len() % 4 != 0, "{name}: {} blocks", paged.dir.len());
        assert_eq!((flat.block_count(), flat.identity()), (paged.block_count(), paged.identity()), "{name}");
        let charged = paged.directory_bytes();
        assert!(charged * 4 < flat.directory_bytes(), "{name}: paged {charged} vs flat {}", flat.directory_bytes());
        match order {
            Order::Unified => {
                for (n, (id, text)) in rows.iter().enumerate() {
                    let found = flat.find_term(text.as_bytes()).unwrap();
                    assert_eq!(found.as_ref().map(|r| r.0), Some(TermId(*id)), "{text}");
                    assert_eq!(found, paged.find_term(text.as_bytes()).unwrap(), "{text}");
                    if n % 5 == 0 {
                        for strict in [false, true] {
                            let kind = id_kind(*id);
                            assert_eq!(flat.text_lower_bound(kind, text.as_bytes(), strict).unwrap(), paged.text_lower_bound(kind, text.as_bytes(), strict).unwrap(), "{text} {strict}");
                        }
                    }
                }
                for absent in ["\"", "\"v99999\"", "<urn:p00000", "<urn:p00000>x", "<urn:p99999>", "<", "_:", "_:n0000x", "_:zz", "", "x"] {
                    assert!(flat.find_term(absent.as_bytes()).unwrap().is_none() && paged.find_term(absent.as_bytes()).unwrap().is_none(), "{absent:?}");
                    for kind in 1..=3 {
                        for strict in [false, true] {
                            assert_eq!(flat.text_lower_bound(kind, absent.as_bytes(), strict).unwrap(), paged.text_lower_bound(kind, absent.as_bytes(), strict).unwrap(), "{absent:?} {kind}");
                        }
                    }
                }
                let literals = |index: &LazyIndex| {
                    let mut out = Vec::new();
                    index.for_each_literal_uncached(&mut |id, l| { out.push((id, l.to_string())); Ok(()) }).unwrap();
                    out
                };
                let lits = literals(&flat);
                assert_eq!(lits.len(), 9_000);
                assert_eq!(lits, literals(&paged));
                assert_eq!(flat.check_text_order().unwrap(), paged.check_text_order().unwrap());
                assert_eq!(flat.seal_verify().unwrap(), paged.seal_verify().unwrap());
            }
            Order::Term => {
                for (id, text) in &rows {
                    let found = flat.find(text.as_bytes()).unwrap();
                    assert_eq!(found.as_ref().map(|r| r.0), Some(TermId(*id)), "{text}");
                    assert_eq!(found, paged.find(text.as_bytes()).unwrap(), "{text}");
                }
                for absent in ["\"", "<urn:p00000", "<urn:p99999>", "_:zz", "~"] {
                    assert!(flat.find(absent.as_bytes()).unwrap().is_none() && paged.find(absent.as_bytes()).unwrap().is_none(), "{absent:?}");
                }
            }
            Order::Id => {
                for (id, _) in rows.iter().step_by(7) {
                    assert_eq!(flat.find(&id.to_be_bytes()).unwrap(), paged.find(&id.to_be_bytes()).unwrap());
                }
            }
        }
        if !matches!(order, Order::Term) {
            for (id, text) in &rows {
                let (mut f, mut p) = (None, None);
                flat.with_id(TermId(*id), &mut |t| f = Some(t.to_string())).unwrap();
                paged.with_id(TermId(*id), &mut |t| p = Some(t.to_string())).unwrap();
                assert_eq!((f.as_deref(), p.as_deref()), (Some(text.as_str()), Some(text.as_str())));
            }
            let (mut f, mut p) = (vec![None; ids.len()], vec![None; ids.len()]);
            flat.with_ids(&ids, &mut |i, t| f[i] = Some(t.into_owned())).unwrap();
            paged.with_ids(&ids, &mut |i, t| p[i] = Some(t.into_owned())).unwrap();
            assert!(f.iter().all(Option::is_some) && f == p, "{name}");
            for odd in [(15u64 << 60) | 5, (3 << 60) | 99_999, 7, u64::MAX] {
                assert!(flat.with_id(TermId(odd), &mut |_| ()).is_err() && paged.with_id(TermId(odd), &mut |_| ()).is_err(), "{odd:#x}");
                assert!(paged.with_ids(&[ids[0], TermId(odd)], &mut |_, _| ()).is_err(), "{odd:#x}");
            }
        }
        let scan = |index: &LazyIndex| {
            let mut out = Vec::new();
            index.for_each(&mut |id, t| { out.push((id, t.to_string())); Ok(()) }).unwrap();
            out
        };
        let all = scan(&flat);
        assert_eq!(all.len(), rows.len());
        assert_eq!(all, scan(&paged), "{name}");
        assert_eq!(paged.directory_bytes(), charged, "{name}: the charge does not move with the leaves read");
    }
    std::fs::remove_dir_all(root).unwrap();
}

/// A paged dictionary directory checks each leaf it reads against the CRC-32C its fence took at open: a directory byte
/// changed under the open dictionary fails the read of a leaf not cached yet, while the leaf read before still answers.
#[test]
fn a_paged_dictionary_leaf_changed_after_open_fails_its_read() {
    use std::os::unix::fs::FileExt;
    let dir = std::env::temp_dir().join(format!("rdf-dict-paged-crc-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let rows = paged_test_terms();
    let entries: Vec<(u64, &str)> = rows.iter().map(|(i, t)| (*i, t.as_str())).collect();
    legacy_dictionary(&dir, &entries);
    convert_unified(&dir, true).unwrap();
    let path = dir.join(UNIFIED_FILE);
    let index = open_paged(&path, Order::Unified, 4, 1);
    let Directory::Paged(paged) = &index.dir else { panic!("a paged directory") };
    let (first, last) = (rows.iter().map(|r| r.0).min().unwrap(), rows.iter().map(|r| r.0).max().unwrap());
    let term = |id: u64| -> io::Result<Option<String>> {
        let mut out = None;
        index.with_id(TermId(id), &mut |t| out = Some(t.to_string())).map(|_| out)
    };
    assert!(term(first).unwrap().is_some());
    let charged = index.directory_bytes();
    // Flip a byte in the middle of the last leaf, which holds the last block's entry and has not been read.
    let fence = &paged.fences[paged.fences.len() - 1];
    let at = fence.at + fence.len as u64 / 2;
    let file = OpenOptions::new().read(true).write(true).open(&path).unwrap();
    let mut byte = [0u8];
    file.read_exact_at(&mut byte, at).unwrap();
    byte[0] ^= 0xff;
    file.write_all_at(&byte, at).unwrap();
    let err = term(last).unwrap_err();
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    assert!(err.to_string().contains("dictionary directory leaf checksum mismatch"), "{err}");
    assert!(index.with_ids(&[TermId(first), TermId(last)], &mut |_, _| ()).is_err());
    assert!(term(first).unwrap().is_some(), "the leaf read before the change still answers");
    assert_eq!(index.directory_bytes(), charged);
    // Opened again, the identity hash refuses the changed directory.
    assert!(LazyIndex::open(&path, Order::Unified).is_err());
    std::fs::remove_dir_all(dir).unwrap();
}
/// About 16 times `paged_test_terms`' 26,000 terms (the same three kinds and shapes), so the unified directory is about
/// 115 KB and an open's fixed allocations (the index, its cache, the file) are small beside it.
fn large_paged_test_terms() -> Vec<(u64, String)> {
    let mut texts: Vec<String> = (0..248_000).map(|i| format!("<urn:p{i:06}>")).collect();
    texts.extend((0..144_000).map(|i| format!("\"v{i:06}\"")));
    texts.extend((0..24_000).map(|i| format!("_:n{i:05}")));
    texts.sort();
    texts.into_iter().enumerate().map(|(n, t)| ((text_kind(t.as_bytes()).unwrap() << 60) | n as u64, t)).collect()
}
/// #231: a paged dictionary open never holds the whole directory. On this thread's heap (`test_heap`, requested bytes),
/// a flat open of a unified dictionary with a directory of about 115 KB peaks at least at its raw directory; a paged open (16-entry leaves, 2-leaf
/// cache; tests read the directory 256 bytes at a time) peaks under half of it. Before the streaming open, a paged open
/// read the whole raw directory first and peaked above it. The paged dictionary answers as before (the identity and
/// block count match the flat one's).
#[test]
fn a_paged_dictionary_open_never_holds_the_whole_directory() {
    let dir = std::env::temp_dir().join(format!("rdf-dict-paged-peak-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let rows = large_paged_test_terms();
    let entries: Vec<(u64, &str)> = rows.iter().map(|(i, t)| (*i, t.as_str())).collect();
    legacy_dictionary(&dir, &entries);
    convert_unified(&dir, true).unwrap();
    let path = dir.join(UNIFIED_FILE);
    let bytes = std::fs::read(&path).unwrap();
    let raw = u64::from_le_bytes(bytes[bytes.len() - 40..bytes.len() - 32].try_into().unwrap()) as usize;
    drop(bytes);
    let peak = |k: usize| {
        let base = requested::reset_peak();
        let index = open_paged(&path, Order::Unified, k, 2);
        let peak = (requested::peak() - base) as usize;
        assert_eq!(matches!(index.dir, Directory::Paged(_)), k > 0);
        (peak, index.block_count(), index.identity())
    };
    let (flat, blocks, identity) = peak(0);
    assert!(blocks > 800 && raw > 64_000, "{blocks} blocks, {raw} directory bytes");
    assert!(flat >= raw, "flat open peaked at {flat}, under the raw directory {raw}");
    let (paged, paged_blocks, paged_identity) = peak(16);
    assert_eq!((paged_blocks, paged_identity), (blocks, identity));
    assert!(paged < raw / 2, "DICT_PAGED_PEAK_BOUND: paged open peaked at {paged}: raw directory {raw}");
    std::fs::remove_dir_all(&dir).unwrap();
}
/// #231: a damaged key length in a paged dictionary's directory (its identity recomputed, so the hash holds) is refused
/// as invalid metadata before the open reads on, so the open still peaks under half of the raw directory.
#[test]
fn a_paged_dictionary_open_refuses_a_damaged_length_without_reading_on() {
    let dir = std::env::temp_dir().join(format!("rdf-dict-paged-badlen-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let rows = large_paged_test_terms();
    let entries: Vec<(u64, &str)> = rows.iter().map(|(i, t)| (*i, t.as_str())).collect();
    legacy_dictionary(&dir, &entries);
    convert_unified(&dir, true).unwrap();
    let path = dir.join(UNIFIED_FILE);
    let mut bytes = std::fs::read(&path).unwrap();
    let n = bytes.len();
    let raw = u64::from_le_bytes(bytes[n - 40..n - 32].try_into().unwrap()) as usize;
    let start = n - 40 - raw;
    // The first entry's key length (directory offset 4 + 12) set far past LIMIT, then the identity recomputed.
    bytes[start + 16..start + 20].copy_from_slice(&0xFFFF_FFF0u32.to_le_bytes());
    let mut identity = Sha256::new();
    identity.update(&bytes[..8]);
    identity.update(&bytes[start..n - 40]);
    bytes[n - 32..].copy_from_slice(&identity.finalize());
    std::fs::write(&path, &bytes).unwrap();
    drop(bytes);
    crate::disk_index::paged_directory_on_this_thread(Some((16, 2)));
    let base = requested::reset_peak();
    let opened = LazyIndex::open(&path, Order::Unified);
    let peak = (requested::peak() - base) as usize;
    crate::disk_index::paged_directory_on_this_thread(None);
    let err = opened.err().expect("a damaged key length is refused");
    assert!(err.to_string().contains("invalid dictionary block metadata"), "{err}");
    assert!(peak < raw / 2, "paged open of a damaged length peaked at {peak}: raw directory {raw}");
    std::fs::remove_dir_all(&dir).unwrap();
}
