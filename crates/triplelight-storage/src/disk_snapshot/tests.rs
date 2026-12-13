use super::*;
use triplelight_rdf::{Literal, NamedNode, Triple};
/// #177/L3: an open base holds its resident directory bytes in its memory budget for its whole life, and the
/// two-level directory threshold is limit/8.
#[test]
fn open_holds_the_resident_directories_in_the_memory_budget() {
    assert!(!exceeds_two_level_threshold(100, 800));
    assert!(exceeds_two_level_threshold(101, 800));
    assert!(exceeds_two_level_threshold(usize::MAX, 800), "no overflow");
    use crate::store::Overlay;
    let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
    let dir = std::env::temp_dir().join(format!("rdf-resident-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir(&dir).unwrap();
    // Large enough that a limit of 8x the directories also holds the one-reader I/O headroom every open charges.
    let triples: Vec<Triple> = (0..150_000).map(|i| Triple::new(iri(&format!("s{i}")), iri("p"), iri(&format!("o{}", i % 97)))).collect();
    let src = Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples(triples)));
    crate::external_build::from_dataset_keeping(&dir.join("base"), &src, crate::ALL_ORDERS).unwrap();
    let snap = DiskSnapshot::open(dir.join("base")).unwrap();
    let headroom = snap.block_budget.0.headroom_bytes();
    assert!(headroom > 0, "an open charges the I/O headroom");
    let (index, dictionary) = snap.directory_bytes();
    assert!(index > 0 && dictionary > 0, "{index} {dictionary}");
    assert!(snap.memory().total() >= index + dictionary, "held: total {} < {}", snap.memory().total(), index + dictionary);
    // The process budget is shared with other tests' stores: its resident total is at least this store's.
    if exceeds_two_level_threshold(index + dictionary, snap.memory().limit()) {
        assert!(snap.resident_over_threshold());
    }
    drop(snap);
    // A given manager: a limit of 8x the directories is at the threshold, one byte less crosses it, and the
    // hold is released when the snapshot drops.
    let held = index + dictionary;
    assert!(held * 7 >= headroom, "the fixture's directories ({held}) dominate the headroom ({headroom})");
    for (limit, over) in [(held * 8, false), (held * 8 - 1, true)] {
        let memory = crate::memory_manager::MemoryManager::new(limit);
        let snap = DiskSnapshot::open_with_memory(dir.join("base"), std::sync::Arc::clone(&memory)).unwrap();
        assert!(std::sync::Arc::ptr_eq(snap.memory(), &memory));
        assert!(memory.total() >= held + headroom, "held: total {} < {held} + {headroom}", memory.total());
        assert_eq!(snap.resident_over_threshold(), over, "limit {limit}");
        drop(snap);
        assert_eq!(memory.total(), 0, "released on drop");
    }
    // Two stores on one budget: each alone is under limit/8 (12x its directories), together they cross it, and
    // the threshold falls back when one closes.
    let memory = crate::memory_manager::MemoryManager::new(held * 12);
    let first = DiskSnapshot::open_with_memory(dir.join("base"), std::sync::Arc::clone(&memory)).unwrap();
    assert!(!first.resident_over_threshold());
    let second = DiskSnapshot::open_with_memory(dir.join("base"), std::sync::Arc::clone(&memory)).unwrap();
    assert!(first.resident_over_threshold() && second.resident_over_threshold());
    drop(second);
    assert!(!first.resident_over_threshold());
    drop(first);
    // Over budget: open refuses with an error naming the bytes, and holds nothing.
    let memory = crate::memory_manager::MemoryManager::new(held - 1);
    let err = DiskSnapshot::open_with_memory(dir.join("base"), std::sync::Arc::clone(&memory)).err().expect("over budget");
    assert_eq!(err.kind(), std::io::ErrorKind::OutOfMemory);
    assert!(err.to_string().contains(&held.to_string()), "{err}");
    assert_eq!(memory.total(), 0, "a refused open holds nothing");
    fs::remove_dir_all(&dir).unwrap();
}

/// #192: a scan batch's columns are sized once for its rows, with or without read-ahead, so filling them never
/// regrows; the batches still cover the range in order.
#[test]
fn scan_batches_are_allocated_at_their_row_count() {
    use crate::disk_index::SharedBlockBudget;
    use crate::memory_manager::MemoryManager;
    let dir = std::env::temp_dir().join(format!("rdf-scan-presize-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).unwrap();
    let rows: Vec<[TermId; 3]> = (1..=10_000).map(|i| [TermId(i), TermId(i % 7 + 1), TermId(i % 13 + 1)]).collect();
    let mut bytes = Vec::new();
    write_index(&mut bytes, rows.iter().copied()).unwrap();
    fs::write(dir.join("f"), &bytes).unwrap();
    let memory = MemoryManager::new(1 << 30);
    let budget = SharedBlockBudget::in_memory(1 << 30, Arc::clone(&memory));
    let index = DiskIndex::<3>::open_in_budget(dir.join("f"), 1, &budget, 0).unwrap();
    budget.seal();
    for read_ahead in [None, Some(&memory)] {
        let mut seen = Vec::new();
        for batch in scan_positions(&index, 1..9_999, read_ahead) {
            let batch = batch.unwrap();
            assert!(batch.cols.iter().all(|c| c.capacity() == batch.len()), "{:?}", batch.cols.each_ref().map(Vec::capacity));
            seen.extend((0..batch.len()).map(|i| [batch.cols[0][i], batch.cols[1][i], batch.cols[2][i]]));
        }
        assert_eq!(seen, rows[1..9_999]);
    }
    fs::remove_dir_all(&dir).unwrap();
}

/// One memory manager shared across compactions (a server's, `open_with_memory`): each cycle builds the next
/// generation, opens it in the shared manager, reads through every order's block cache, then drops the old base.
/// After each drop the manager's charged bytes are back at the post-open baseline of the live base: a dropped
/// base's caches give their bytes back (`BlockCache`'s Drop), as do its resident directories and spill pool.
#[test]
fn a_shared_manager_returns_to_its_baseline_across_compactions() {
    use crate::memory_manager::{MemoryManager, Pool};
    use crate::store::Overlay;
    let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
    let dir = std::env::temp_dir().join(format!("rdf-shared-manager-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir(&dir).unwrap();
    let memory = MemoryManager::new(256 << 20);
    let read_all = |snap: &DiskSnapshot| {
        // `indexes` is in `Perm::ALL` order; a four-order base has `None` for the two it does not keep.
        for (i, perm) in Perm::ALL.into_iter().enumerate() {
            if snap.indexes[i].is_none() { continue }
            for batch in snap.scan(perm, &[]) { batch.unwrap(); }
            for id in 1..64 { snap.count(perm, &[TermId(id)]).unwrap(); }
        }
        // Through the dictionary cache too, so a dropped base has dictionary blocks to give back.
        for batch in snap.scan(Perm::Spo, &[]).take(1) {
            for id in batch.unwrap().cols[0].iter().take(64) { snap.resolve(*id).unwrap(); }
        }
    };
    let mut live: Option<DiskSnapshot> = None;
    for generation in 0..4u32 {
        // The next generation: the previous rows plus 500 new subjects.
        let triples: Vec<Triple> = (0..2000 + 500 * generation)
            .map(|i| Triple::new(iri(&format!("s{i}")), iri("p"), iri(&format!("o{}", i % 97)))).collect();
        let src = Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples(triples)));
        let path = dir.join(format!("base-{generation}"));
        crate::external_build::from_dataset_keeping(&path, &src, REQUIRED_ORDERS).unwrap();
        let next = DiskSnapshot::open_with_memory(&path, std::sync::Arc::clone(&memory)).unwrap();
        let opened = memory.total();
        read_all(&next);
        assert!(memory.used(Pool::Cache) > 0, "generation {generation}: the reads went through the caches");
        if let Some(old) = live.replace(next) {
            let (index, dictionary) = old.directory_bytes();
            let old_cache = old.indexes.iter().flatten().map(DiskIndex::cache_used).sum::<u64>() as usize;
            // A base missing an order holds a spill pool from open; its drop must hand those bytes back too.
            let spill = old.spill_pool.bytes();
            assert_eq!(spill, crate::derived_order::spill_pool_slots() * crate::derived_order::SPILL_SORT_FLOOR, "generation {generation}: the old base derives orders, so it holds a full spill pool");
            let dictionary_cache = old.dictionary_cache_bytes();
            assert!(dictionary_cache > 0, "generation {generation}: the reads went through the dictionary cache");
            // The diagnostic accessor (#92 lifecycle) reports exactly the bytes the private parts hold.
            let held = old.base_memory().expect("a disk base charges its budget");
            assert_eq!(held, (index + dictionary, old_cache + dictionary_cache + old.seek_memo.held(), spill), "generation {generation}");
            let pools = [Pool::Resident, Pool::Cache, Pool::Operator, Pool::Overlay, Pool::Build, Pool::Pipeline, Pool::Output];
            let before_pools = pools.map(|pool| memory.used(pool));
            let before = memory.total();
            let operator = memory.used(Pool::Operator);
            drop(old);
            assert_eq!(memory.used(Pool::Operator), operator - spill, "generation {generation}: the old base's spill pool is back");
            assert_eq!(memory.total(), before - held.0 - held.1 - held.2, "generation {generation}: the old base gives everything back");
            // Pool by pool, what the drop returned is what the accessor reported before it, and nothing else moved.
            let returned = std::array::from_fn::<usize, 7, _>(|i| before_pools[i] - memory.used(pools[i]));
            assert_eq!(returned, [held.0, held.1, held.2, 0, 0, 0, 0], "generation {generation}");
        }
        // Only the live base is charged: its directories and caches, nothing from earlier generations.
        let snap = live.as_ref().unwrap();
        let (index, dictionary) = snap.directory_bytes();
        let cache = snap.indexes.iter().flatten().map(DiskIndex::cache_used).sum::<u64>() as usize
            + snap.dictionary_cache_bytes() + snap.seek_memo.held();
        assert!(opened >= index + dictionary);
        assert_eq!(memory.used(Pool::Resident), index + dictionary, "generation {generation}");
        assert_eq!(memory.used(Pool::Cache), cache, "generation {generation}: no cache bytes left from dropped bases");
        assert_eq!(memory.used(Pool::Operator), snap.spill_pool.bytes(), "generation {generation}: only the live base's spill pool");
        let headroom = snap.block_budget.0.headroom_bytes();
        assert!(headroom > 0 && memory.used(Pool::Pipeline) == headroom, "generation {generation}: only the live base's I/O headroom");
        assert_eq!(memory.total(), index + dictionary + cache + snap.spill_pool.bytes() + headroom, "generation {generation}: nothing else stays charged");
    }
    drop(live);
    assert_eq!(memory.total(), 0, "nothing stays charged");
    fs::remove_dir_all(&dir).unwrap();
}
/// Task #73: compaction keeps the order set of the base it replaces, four or six, for default-graph and dataset
/// bases alike, whatever this process's build setting.
/// L3 step 1: an index file's cache charges the base's memory manager, so bytes it grants elsewhere (a scan's
/// read-ahead buffer) are room the cache leaves free, and the cache never pushes such a reservation out.
#[test]
fn index_caches_leave_room_a_memory_reservation_holds() {
    use crate::disk_index::{DiskIndex, SharedBlockBudget, write_index};
    use crate::memory_manager::{MemoryManager, Pool};
    use crate::model::TermId;
    use std::sync::Arc;
    let dir = std::env::temp_dir().join(format!("rdf-l3-budget-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let rows: Vec<[TermId; 3]> = (1..=40 * 256).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
    let mut bytes = Vec::new();
    write_index(&mut bytes, rows.into_iter()).unwrap();
    std::fs::write(dir.join("f"), &bytes).unwrap();
    // One block's charge, measured: open a probe file in a large budget and read one block.
    let probe_memory = MemoryManager::new(1 << 30);
    let probe = SharedBlockBudget::in_memory(1 << 30, Arc::clone(&probe_memory));
    let p = DiskIndex::<3>::open_in_budget(dir.join("f"), 1, &probe, 0).unwrap();
    probe.seal();
    p.get(0).unwrap();
    let block = probe_memory.used(Pool::Cache);
    drop(p);
    let memory = MemoryManager::new(20 * block);
    let budget = SharedBlockBudget::in_memory((20 * block) as u64, Arc::clone(&memory));
    let index = DiskIndex::<3>::open_in_budget(dir.join("f"), 1, &budget, (2 * block) as u64).unwrap();
    budget.seal();
    // A read-ahead buffer of 8 blocks is granted from free memory before the scan fills the cache.
    let readahead = memory.try_reserve(Pool::Pipeline, 8 * block).expect("free at first");
    let scan = || for _ in 0..3 { for i in 0..20 { index.get(i * 256).unwrap(); } };
    scan();
    let cached = memory.used(Pool::Cache) / block;
    assert!(cached <= 12 + 1, "the cache left the reservation's room: {cached} blocks");
    assert!(memory.total() <= 21 * block);
    // Once the buffer is released, the cache may use that room again.
    drop(readahead);
    scan();
    assert!(memory.used(Pool::Cache) / block > 13, "room came back: {} blocks", memory.used(Pool::Cache) / block);
    // With the cache full, a speculative reservation is refused rather than evicting.
    let before = memory.used(Pool::Cache);
    assert!(memory.try_reserve(Pool::Pipeline, 4 * block).is_none());
    assert_eq!(memory.used(Pool::Cache), before);
    // A demand reservation takes index blocks back instead (step 3): the cache shrinks by what it needed.
    let operator = memory.reserve(Pool::Operator, 6 * block).expect("the index cache gives blocks back");
    assert!(memory.used(Pool::Cache) <= before - 5 * block, "cache {} of {before}", memory.used(Pool::Cache));
    assert!(memory.total() <= memory.limit() + block);
    drop(operator);
    std::fs::remove_dir_all(&dir).unwrap();
}

/// Under `Policy::IndexRecallOff` and `Policy::Fixed` a demand reservation takes no index blocks back: it spills
/// (`NeedSpill`) and the cache keeps what it holds.
#[test]
fn a_policy_without_index_recall_spills_instead_of_taking_index_blocks() {
    use crate::disk_index::{DiskIndex, SharedBlockBudget, write_index};
    use crate::memory_manager::{MemoryManager, Policy, Pool};
    use crate::model::TermId;
    use std::sync::Arc;
    let dir = std::env::temp_dir().join(format!("rdf-l3-norecall-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let rows: Vec<[TermId; 3]> = (1..=40 * 256).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
    let mut bytes = Vec::new();
    write_index(&mut bytes, rows.into_iter()).unwrap();
    std::fs::write(dir.join("f"), &bytes).unwrap();
    let probe_memory = MemoryManager::new(1 << 30);
    let probe = SharedBlockBudget::in_memory(1 << 30, Arc::clone(&probe_memory));
    let p = DiskIndex::<3>::open_in_budget(dir.join("f"), 1, &probe, 0).unwrap();
    probe.seal();
    p.get(0).unwrap();
    let block = probe_memory.used(Pool::Cache);
    drop(p);
    for policy in [Policy::IndexRecallOff, Policy::Fixed] {
        // Under `Fixed` the caches' share is the whole limit here, so the other pools have none to start with.
        let memory = MemoryManager::with_policy(20 * block, policy, 20 * block);
        let budget = SharedBlockBudget::in_memory((20 * block) as u64, Arc::clone(&memory));
        let index = DiskIndex::<3>::open_in_budget(dir.join("f"), 1, &budget, (2 * block) as u64).unwrap();
        budget.seal();
        // A base installs its I/O headroom at open; this bare budget gets a one-reader one where the other pools have
        // room (under `Fixed` the caches' share is the whole limit and misses keep to it, as before).
        if policy == Policy::IndexRecallOff {
            budget.use_headroom(memory.read_headroom(1, [crate::disk_index::READ_SLOT_BYTES, 0], 0).unwrap());
        }
        for _ in 0..3 { for i in 0..20 { index.get(i * 256).unwrap(); } }
        let before = memory.used(Pool::Cache);
        assert!(before > 13 * block, "{policy:?}: the scan filled the cache: {} blocks", before / block);
        let spill = memory.reserve(Pool::Operator, 6 * block).unwrap_err();
        assert_eq!(spill.requested, 6 * block);
        assert_eq!(memory.used(Pool::Cache), before, "{policy:?}: no index block was taken back");
        drop(index);
    }
    std::fs::remove_dir_all(&dir).unwrap();
}

/// An RDFSNAP8 base (a statistics producer is registered, as in the `triplelight` binary) records its order set in
/// the same byte as RDFSNAP6: compaction must keep four orders, not fall back to six.
#[test]
fn compaction_keeps_the_order_set_of_a_generation_7_base() {
    use crate::model::Change;
    use crate::store::{Overlay, Store};
    set_stats_producer_on_this_thread(Some(Box::new(|snap: &DiskSnapshot| Ok(format!("rows={}", snap.count(Perm::Spo, &[])?).into_bytes()))));
    let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
    let dir = std::env::temp_dir().join(format!("rdf-compact-orders-g7-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir(&dir).unwrap();
    let empty = Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples([])));
    crate::external_build::from_dataset_keeping(&dir.join("base-0"), &empty, REQUIRED_ORDERS).unwrap();
    assert_eq!(&fs::read(dir.join("base-0").join("MANIFEST")).unwrap()[..8], b"RDFSNAP8");
    assert_eq!(kept_orders(&dir.join("base-0")).unwrap(), REQUIRED_ORDERS);
    fs::write(dir.join("CURRENT"), "base-0\n").unwrap();
    let store = Store::open_with(&dir, None, Box::new(DiskBase { workers: 1 })).unwrap();
    store.commit(&[(Change::Insert, Triple::new(iri("a"), iri("p"), iri("o")))]).unwrap();
    store.compact().unwrap();
    assert_eq!(kept_orders(&dir.join("base-1")).unwrap(), REQUIRED_ORDERS, "compaction kept four orders");
    set_stats_producer_on_this_thread(None);
    drop(store);
    fs::remove_dir_all(&dir).unwrap();
}

#[test]
fn compaction_keeps_the_order_set() {
    use crate::model::{Change, DatasetChange, GraphTarget};
    use crate::store::{Overlay, Store};
    let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
    for (label, orders) in [("four", REQUIRED_ORDERS), ("six", ALL_ORDERS)] {
        let dir = std::env::temp_dir().join(format!("rdf-compact-orders-{label}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir(&dir).unwrap();
        let empty = Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples([])));
        crate::external_build::from_dataset_keeping(&dir.join("base-0"), &empty, orders).unwrap();
        fs::write(dir.join("CURRENT"), "base-0\n").unwrap();
        let store = Store::open_with(&dir, None, Box::new(DiskBase { workers: 1 })).unwrap();
        let t = |s: &str| Triple::new(iri(s), iri("p"), iri("o"));
        store.commit(&[(Change::Insert, t("a"))]).unwrap();
        store.compact().unwrap();
        assert_eq!(kept_orders(&dir.join("base-1")).unwrap(), orders, "{label} default-graph compaction");
        store.commit_dataset(&[DatasetChange::Quad(GraphTarget::Named(iri("g")), Change::Insert, t("b"))]).unwrap();
        store.compact().unwrap();
        let manifest = fs::read(dir.join("base-2").join("MANIFEST")).unwrap();
        assert_eq!(kept_orders(&dir.join("base-2")).unwrap(), orders, "{label} dataset compaction");
        assert_eq!(&manifest[..8], if orders == ALL_ORDERS { b"RDFSNAP5" } else { b"RDFSNAP6" });
        let base = DiskSnapshot::open(dir.join("base-2")).unwrap();
        base.verify().unwrap();
        assert_eq!(base.count(Perm::Sop, &[]).unwrap(), 1);
        assert_eq!(base.graph_names().len(), 1);
        drop(store);
        fs::remove_dir_all(&dir).unwrap();
    }
}
/// A base whose index files and dictionary are in the previous formats (`RDFIDX03`, `RDFDID02`, as an older binary
/// wrote them) reads the same IDs in the same order, for every order and prefix, and resolves the same terms, as one
/// written in the current formats.
#[test]
fn a_base_written_in_the_older_index_format_reads_the_same() {
    // Objects mix IRIs, literals and inline integers, so the current format rotates SPO's object column.
    let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
    let mut triples = Vec::new();
    for i in 0..3000u32 {
        let o: triplelight_rdf::Term = match i % 3 {
            0 => iri(&format!("o{}", i % 101)).into(),
            1 => Literal::new_simple_literal(format!("name {}", i % 211)).into(),
            _ => Literal::new_typed_literal(format!("{}", i % 97), NamedNode::new("http://www.w3.org/2001/XMLSchema#integer").unwrap()).into(),
        };
        triples.push(Triple::new(iri(&format!("s{}", i / 7)), iri(&format!("p{}", i % 4)), o));
    }
    let source = MemorySnapshot::from_triples(triples);
    let parent = std::env::temp_dir().join(format!("rdf-older-index-format-{}", std::process::id()));
    let _ = fs::remove_dir_all(&parent);
    fs::create_dir(&parent).unwrap();
    let (older, current) = (parent.join("older"), parent.join("current"));
    super::super::disk_index::write_older_format_on_this_thread(true);
    let written = write_disk_snapshot(&older, &source);
    super::super::disk_index::write_older_format_on_this_thread(false);
    written.unwrap();
    write_disk_snapshot(&current, &source).unwrap();
    assert_eq!(&fs::read(older.join("spo")).unwrap()[..8], b"RDFIDX03");
    assert_eq!(&fs::read(current.join("spo")).unwrap()[..8], b"RDFIDX05");
    assert_eq!(&fs::read(older.join("dictionary.unified")).unwrap()[..8], b"RDFDID02");
    assert_eq!(&fs::read(current.join("dictionary.unified")).unwrap()[..8], b"RDFDID04");
    assert!(fs::metadata(current.join("dictionary.unified")).unwrap().len() < fs::metadata(older.join("dictionary.unified")).unwrap().len());
    assert!(fs::metadata(current.join("spo")).unwrap().len() < fs::metadata(older.join("spo")).unwrap().len());
    let (a, b) = (DiskSnapshot::open(&older).unwrap(), DiskSnapshot::open(&current).unwrap());
    a.verify().unwrap();
    b.verify().unwrap();
    let rows = |v: &DiskSnapshot, p: Perm, prefix: &[TermId]| -> Vec<[TermId; 3]> {
        let mut out = Vec::new();
        for batch in v.scan(p, prefix) { let batch = batch.unwrap(); out.extend((0..batch.len()).map(|i| [batch.cols[0][i], batch.cols[1][i], batch.cols[2][i]])) }
        out
    };
    // Every ID resolves to the same term in both dictionaries, and every term looks up to the same ID.
    for r in rows(&a, Perm::Spo, &[]).iter().step_by(11) {
        for id in r { let t = a.resolve(*id).unwrap(); assert_eq!(t, b.resolve(*id).unwrap()); assert_eq!(b.lookup(&t).unwrap(), Some(*id)) }
    }
    for p in Perm::ALL {
        let all = rows(&a, p, &[]);
        assert_eq!(all, rows(&b, p, &[]), "{p:?}: same IDs in the same order");
        for r in all.iter().step_by(53) {
            for k in 1..=2 { assert_eq!(rows(&a, p, &r[..k]), rows(&b, p, &r[..k]), "{p:?} {:?}", &r[..k]) }
        }
    }
    fs::remove_dir_all(&parent).unwrap();
}
/// Each request's path-class line (W9) holds only that request's classes: the counts are dropped at its start and
/// read at its end, and a line with two requests in flight says so.
#[test]
fn each_request_reports_only_its_own_path_classes() {
    use crate::derived_paths as paths;
    use crate::model::Change;
    let iri = |s: String| NamedNode::new(format!("http://ex/{s}")).unwrap();
    let changes: Vec<_> = (0..200u32).map(|i| (Change::Insert, Triple::new(iri(format!("s{}", i % 11)), iri(format!("p{}", i % 3)), iri(format!("o{}", i % 7))))).collect();
    let source = crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples([]))).with_changes(&changes).unwrap().0;
    let dir = std::env::temp_dir().join(format!("rdf-path-classes-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    crate::external_build::from_dataset_keeping(&dir, &source, REQUIRED_ORDERS).unwrap();
    let snap = DiskSnapshot::open(&dir).unwrap();
    let row = { let b = snap.scan(Perm::Ops, &[]).next().unwrap().unwrap(); [b.cols[0][0], b.cols[1][0], b.cols[2][0]] };
    let drain = |it: Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + '_>| it.map(|b| b.unwrap().len()).sum::<usize>();
    {
        let _request = paths::enter();
        paths::take();
        assert!(drain(snap.scan(Perm::Ops, &row[..2])) > 0);
        let line = paths::take().expect("a derived path ran");
        assert!(line.starts_with("remap=1 ") && line.contains(" regroup_mem=0 ") && line.ends_with(" inflight_peak=1"), "{line}");
    }
    {
        let _request = paths::enter();
        paths::take();
        let subject = { let b = snap.scan(Perm::Spo, &[]).next().unwrap().unwrap(); b.cols[0][0] };
        assert!(drain(snap.scan(Perm::Sop, &[subject])) > 0);
        let line = paths::take().expect("a derived path ran");
        assert!(line.starts_with("remap=0 ") && line.contains(" regroup_mem=1 ") && line.ends_with(" inflight_peak=1"), "{line}");
    }
    {
        let first = paths::enter();
        paths::take();
        let second = paths::enter();
        assert!(drain(snap.scan(Perm::Ops, &row[..2])) > 0);
        let line = paths::take().expect("a derived path ran");
        assert!(line.ends_with(" inflight_peak=2"), "two requests in flight: {line}");
        drop((first, second));
    }
    assert_eq!(paths::take(), None, "nothing ran since the last reading");
    assert_eq!(paths::take_line().as_deref(), Some("none inflight_peak=0"), "a request's line says none ran");
    fs::remove_dir_all(&dir).unwrap();
}

/// Task #73: a base without SOP and OPS answers every scan, count and seek on them exactly as the same base with
/// all six orders, for the default graph and every named graph. The fixture has a subject and an object with more
/// than one batch (4096 rows) of triples, so regrouped groups span batches.
#[test]
fn derived_orders_answer_like_stored_ones() {
    crate::external_build::keep_orders_on_this_thread(crate::ALL_ORDERS); // this test checks the six-order layout
    use crate::model::{Change, DatasetChange, GraphTarget};
    let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
    let mut changes = Vec::new();
    let mut add = |t: Triple, g: Option<&str>| changes.push(DatasetChange::Quad(g.map_or(GraphTarget::Default, |g| GraphTarget::Named(iri(g))), Change::Insert, t));
    for i in 0..600u32 {
        let t = Triple::new(iri(&format!("s{}", i % 29)), iri(&format!("p{}", i % 5)), Literal::new_simple_literal(format!("{}", i % 37)));
        add(t.clone(), None);
        add(t, Some(["g1", "g2"][(i % 2) as usize]));
    }
    for i in 0..5000u32 {
        add(Triple::new(iri("hub"), iri(&format!("p{}", i % 3)), iri(&format!("o{i}"))), None);
        add(Triple::new(iri(&format!("in{i}")), iri(&format!("p{}", i % 3)), iri("sink")), Some("g1"));
    }
    // An object reached only through the first and last predicates, so its POS ranges are not contiguous in
    // predicate order: the predicate merge must skip the ones between.
    for i in 0..9u32 { add(Triple::new(iri(&format!("g{i}")), iri(["p0", "p4"][(i % 2) as usize]), iri("gap")), None) }
    let source = crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples([]))).with_dataset_changes(&changes).unwrap().0;
    let parent = std::env::temp_dir().join(format!("rdf-derived-orders-{}", std::process::id()));
    let _ = fs::remove_dir_all(&parent);
    fs::create_dir(&parent).unwrap();
    let (six, four) = (parent.join("six"), parent.join("four"));
    write_disk_dataset(&six, &source).unwrap();
    crate::external_build::from_dataset_keeping(&four, &source, REQUIRED_ORDERS).unwrap();
    // The four-order base is RDFSNAP6 and has no SOP/OPS files; everything it keeps is byte-identical.
    let manifest = fs::read(four.join("MANIFEST")).unwrap();
    assert_eq!(&manifest[..10], b"RDFSNAP6\x1d\x01");
    assert_eq!(manifest.len(), 10 + 32 * (1 + 4 + 4 + 1));
    for name in ["sop", "ops", "gsop", "gops"] { assert!(!four.join(name).exists(), "{name}") }
    for name in ["dictionary.unified", "spo", "pso", "pos", "osp", "gspo", "gpso", "gpos", "gosp", "graphs"] {
        assert_eq!(fs::read(four.join(name)).unwrap(), fs::read(six.join(name)).unwrap(), "{name}");
    }
    let full = std::sync::Arc::new(DiskSnapshot::open(&six).unwrap());
    let derived = std::sync::Arc::new(DiskSnapshot::open(&four).unwrap());
    derived.verify().unwrap();
    // Positioned scans match a scan that skips, on kept and derived orders, at, between and past keys.
    for view in [&*full, &*derived] {
        for perm in Perm::ALL {
            let keys = view.first_keys(perm).unwrap();
            let collect = |it: Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + '_>| -> Vec<[TermId; 3]> {
                it.flat_map(|b| { let b = b.unwrap(); (0..b.len()).map(move |i| [b.cols[0][i], b.cols[1][i], b.cols[2][i]]).collect::<Vec<_>>() }).collect()
            };
            for (i, &k) in keys.iter().enumerate().step_by(7) {
                let seconds = view.first_keys(perm).unwrap(); // any IDs serve as `from` values
                for from in [TermId(0), k, TermId(k.0 + 1), seconds[i % seconds.len()], TermId(u64::MAX)] {
                    assert_eq!(collect(view.scan_from(perm, &[], from)), collect(triplelight_core::storage::scan_from_by_scan(view, perm, &[], from)), "{perm:?} [] {from:?}");
                    assert_eq!(collect(view.scan_from(perm, &[k], from)), collect(triplelight_core::storage::scan_from_by_scan(view, perm, &[k], from)), "{perm:?} [{k:?}] {from:?}");
                }
            }
        }
    }
    // The block-parallel first keys match a scan of every order, derived ones included.
    for view in [&*full, &*derived] {
        for perm in Perm::ALL {
            assert_eq!(view.first_keys(perm).unwrap(), triplelight_core::storage::first_keys_by_scan(view, perm).unwrap(), "{perm:?}");
        }
    }
    // Cache shares follow the kept files: 3 + 6 + 6 = 15 for the six-order dataset base, 3 + 4 + 4 = 11 for the
    // four-order one, so each kept index of the smaller base gets a larger share.
    let capacity = |shares: usize| (crate::disk_index::cache_budget_mb() * 1024 * 1024 / (shares * 16 * 256 * 24)).max(1);
    assert_eq!(full.index(Perm::Spo).shard_capacity(), capacity(15));
    assert_eq!(derived.index(Perm::Spo).shard_capacity(), capacity(11));
    let rows = |view: &dyn Snapshot, perm: Perm, prefix: &[TermId]| -> Vec<[TermId; 3]> {
        let mut v = Vec::new();
        for b in view.scan(perm, prefix) {
            let b = b.unwrap();
            assert!(!b.is_empty() && b.len() <= 4096, "{perm:?} {prefix:?} batch of {}", b.len());
            v.extend((0..b.len()).map(|i| [b.cols[0][i], b.cols[1][i], b.cols[2][i]]));
        }
        v
    };
    let check = |full: &dyn Snapshot, derived: &dyn Snapshot, label: &str| {
        for perm in [Perm::Sop, Perm::Ops] {
            let all = rows(full, perm, &[]);
            assert!(all.len() > 4096, "{label}: the fixture spans batches");
            assert_eq!(rows(derived, perm, &[]), all, "{label} {perm:?} full scan");
            let mut prefixes: Vec<Vec<TermId>> = vec![vec![], vec![TermId(1)], vec![TermId(u64::MAX), TermId(1)]];
            for r in all.iter().step_by(97) { for k in 1..=3 { prefixes.push(r[..k].to_vec()) } }
            prefixes.extend([all[0][..1].to_vec(), all[all.len() - 1][..1].to_vec()]);
            for prefix in &prefixes {
                assert_eq!(rows(derived, perm, prefix), rows(full, perm, prefix), "{label} {perm:?} {prefix:?}");
                assert_eq!(derived.count(perm, prefix).unwrap(), full.count(perm, prefix).unwrap(), "{label} {perm:?} {prefix:?}");
                if prefix.len() < 3 {
                    let mut targets = vec![TermId(0), TermId(u64::MAX)];
                    targets.extend(all.iter().step_by(311).map(|r| r[prefix.len()]));
                    targets.extend(targets.clone().into_iter().map(|t| TermId(t.0.saturating_add(1))));
                    for t in targets {
                        assert_eq!(derived.seek(perm, prefix, t).unwrap(), full.seek(perm, prefix, t).unwrap(), "{label} {perm:?} {prefix:?} {t:?}");
                    }
                }
            }
        }
    };
    check(&*full, &*derived, "default");
    // One-object OPS by the predicate merge for every object, then by the group for every object, each on a fresh
    // base so no group or memo cached by an earlier pass serves the request instead.
    for forced in [true, false] {
        crate::derived_order::merge_predicates_on_this_thread(Some(forced));
        let fresh = DiskSnapshot::open(&four).unwrap();
        crate::derived_order::take_paths_on_this_thread();
        check(&*full, &fresh, &format!("predicate merge {forced}"));
        let (merges, group_hits) = crate::derived_order::take_paths_on_this_thread();
        if forced { assert!(merges > 0 && group_hits == 0, "merge pass: {merges} merges, {group_hits} group hits") }
        else { assert_eq!(merges, 0, "group pass took the merge") }
    }
    crate::derived_order::merge_predicates_on_this_thread(None);
    // Bounded regroup: every group above 1, 7 or 300 rows goes through the external sorter in a private scratch
    // directory; the answers must not change, and no scratch may survive a finished or abandoned scan.
    let scratch = parent.join("spill");
    fs::create_dir(&scratch).unwrap();
    // The spill passes regroup every one-object OPS request (the predicate merge never spills).
    crate::derived_order::merge_predicates_on_this_thread(Some(false));
    for limit in [1usize, 7, 300] {
        crate::derived_order::spill_on_this_thread(Some(limit), Some(scratch.clone()));
        check(&*full, &*derived, &format!("spill above {limit}"));
        assert_eq!(fs::read_dir(&scratch).unwrap().count(), 0, "scratch left after spill above {limit}");
    }
    {
        // Dropped after one batch, mid-way through a spilled group (the 5,000-row `sink` group): its scratch goes
        // with it.
        crate::derived_order::spill_on_this_thread(Some(1), Some(scratch.clone()));
        let sink = derived.lookup(&iri("sink").into()).unwrap().unwrap();
        let g1 = derived.graph_view(derived.lookup(&iri("g1").into()).unwrap().unwrap()).unwrap();
        let mut it = g1.scan(Perm::Ops, &[sink]);
        assert!(!it.next().unwrap().unwrap().is_empty());
        assert!(fs::read_dir(&scratch).unwrap().count() > 0, "a group is spilled");
    }
    assert_eq!(fs::read_dir(&scratch).unwrap().count(), 0, "scratch left after an abandoned scan");
    // Without an override, a base opened on its own (no CURRENT beside it) spills to the fallback, and the base
    // directory itself is never written to.
    crate::derived_order::spill_on_this_thread(Some(1), None);
    let before: Vec<_> = fs::read_dir(&four).unwrap().map(|e| e.unwrap().file_name()).collect();
    check(&*full, &*derived, "spill above 1, default location");
    let after: Vec<_> = fs::read_dir(&four).unwrap().map(|e| e.unwrap().file_name()).collect();
    assert_eq!(after, before, "the base directory is left as it was");
    crate::derived_order::merge_predicates_on_this_thread(None);
    // A budget the base's directories and its spill pool fill exactly: every other reservation is refused, so
    // regroups run in a pool buffer and spill into another, nothing is cached, and one-key seeks stream their group.
    // The answers do not change, and no scratch is left behind.
    {
        use crate::memory_manager::{MemoryManager, Pool};
        let probe = MemoryManager::new(1 << 30);
        let opened = DiskSnapshot::open_with_memory(&four, std::sync::Arc::clone(&probe)).unwrap();
        // The documented startup minimum, as the open itself charges it: directories, the I/O headroom and the spill
        // pool (nothing is cached at open).
        let fill = probe.total() - probe.used(Pool::Cache);
        assert!(opened.spill_min_reserved() > 0 && probe.used(Pool::Operator) == opened.spill_min_reserved(), "a four-order base reserves its spill pool at open");
        let old_fill = probe.used(Pool::Resident) + probe.used(Pool::Operator);
        drop(opened);
        // The budget the fixture used before the headroom (directories and pool only) no longer holds the startup
        // minimum: the open refuses it, naming the breakdown, instead of leaving spills to fail later.
        let refused = DiskSnapshot::open_with_memory(&four, MemoryManager::new(old_fill)).err().expect("below the startup minimum");
        assert_eq!(refused.kind(), std::io::ErrorKind::OutOfMemory, "{refused}");
        assert!(refused.to_string().contains("spill pool"), "refused for the spill reservation specifically: {refused}");
        let squeezed = std::sync::Arc::new(DiskSnapshot::open_with_memory(&four, MemoryManager::new(fill)).unwrap());
        crate::derived_order::spill_on_this_thread(Some(300), Some(scratch.clone()));
        let nested_before = crate::derived_order::NESTED_SPILL_LOANS.load(std::sync::atomic::Ordering::Relaxed);
        for forced in [false, true] {
            crate::derived_order::merge_predicates_on_this_thread(Some(forced));
            crate::derived_order::paths::take();
            check(&*full, &*squeezed, &format!("squeezed budget, merge {forced}"));
            // Witness of the storage loans at the exact minimum: this thread's pool buffers and waits (the counters
            // are per thread in tests), the pool's size and the configured readers.
            eprintln!("derived exact-min loans (merge {forced}): {} | pool {} slots ({} per reader x {} readers), {} bytes, {} on loan now",
                crate::derived_order::paths::take().unwrap_or_default(), crate::derived_order::spill_pool_slots(),
                crate::derived_order::SPILL_BUFFERS_PER_READER, crate::reading_threads(), squeezed.spill_min_reserved(),
                crate::derived_order::spill_pool_slots() - crate::derived_order::spill_pool_free(&*squeezed));
        }
        assert_eq!(crate::derived_order::NESTED_SPILL_LOANS.load(std::sync::atomic::Ordering::Relaxed), nested_before, "no loan refused for depth");
        // With the pool's buffers all taken, a regroup that needs one fails with a budget error, not an allocation.
        crate::derived_order::merge_predicates_on_this_thread(Some(false));
        // A reading thread may hold `SPILL_BUFFERS_PER_READER` at once (a regroup's rows plus its spill sorter's).
        let per_reader = crate::derived_order::SPILL_BUFFERS_PER_READER;
        let nested: Vec<_> = (0..per_reader).map_while(|_| crate::derived_order::take_spill_buffer(&*squeezed)).collect();
        assert_eq!(nested.len(), per_reader, "a legitimate nested loan on one thread is not refused");
        drop(nested);
        // Exhaust the pool from as many threads as it has readers, each holding its full share.
        let taken: Vec<_> = std::thread::scope(|s| {
            let handles: Vec<_> = (0..crate::derived_order::spill_pool_slots())
                .map(|_| s.spawn(|| (0..per_reader).map_while(|_| crate::derived_order::take_spill_buffer(&*squeezed)).collect::<Vec<_>>()))
                .collect();
            handles.into_iter().flat_map(|h| h.join().unwrap()).collect()
        });
        assert_eq!(taken.len(), crate::derived_order::spill_pool_slots(), "every pool buffer is lent");
        let sink = squeezed.lookup(&iri("sink").into()).unwrap().unwrap();
        let g1 = squeezed.graph_view(squeezed.lookup(&iri("g1").into()).unwrap().unwrap()).unwrap();
        let err = g1.scan(Perm::Ops, &[sink]).find_map(Result::err).expect("the exhausted pool refuses");
        assert_eq!(err.kind(), std::io::ErrorKind::OutOfMemory, "{err}");
        drop(taken);
        crate::derived_order::merge_predicates_on_this_thread(None);
        assert_eq!(fs::read_dir(&scratch).unwrap().count(), 0, "scratch left by the squeezed passes");
    }
    derived.verify().unwrap();
    crate::derived_order::spill_on_this_thread(None, None);
    for g in full.graph_names() {
        let (f, d) = (full.graph_view(g).unwrap(), derived.graph_view(g).unwrap());
        if rows(&f, Perm::Spo, &[]).len() > 4096 { check(&f, &d, "g1") }
        else {
            for perm in [Perm::Sop, Perm::Ops] { assert_eq!(rows(&d, perm, &[]), rows(&f, perm, &[]), "{g:?} {perm:?}") }
        }
    }
    // A default-graph-only base keeps the same layout without the quad orders and catalog.
    let plain = parent.join("plain");
    crate::external_build::from_dataset_keeping(&plain, &crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples([Triple::new(iri("a"), iri("b"), iri("c"))]))), REQUIRED_ORDERS).unwrap();
    let manifest = fs::read(plain.join("MANIFEST")).unwrap();
    assert_eq!((&manifest[..10], manifest.len()), (&b"RDFSNAP6\x1d\x00"[..], 10 + 32 * 5));
    let plain = DiskSnapshot::open(&plain).unwrap();
    plain.verify().unwrap();
    let [spo] = rows(&plain, Perm::Spo, &[])[..] else { panic!("one triple") };
    assert_eq!(rows(&plain, Perm::Sop, &[]), [[spo[0], spo[2], spo[1]]]);
    // Order sets that drop a required order, use reserved bits or a bad named-graph flag are refused.
    for (orders, named) in [(REQUIRED_ORDERS & !1, 0u8), (REQUIRED_ORDERS & !(1 << 4), 0), (REQUIRED_ORDERS | 0x40, 0), (REQUIRED_ORDERS, 2)] {
        let mut bad = manifest.clone();
        (bad[8], bad[9]) = (orders, named);
        let dir = parent.join(format!("bad-{orders}-{named}"));
        fs::create_dir(&dir).unwrap();
        fs::write(dir.join("MANIFEST"), &bad).unwrap();
        let err = DiskSnapshot::open(&dir).err().expect("refused");
        assert!(err.to_string().contains("order set"), "{orders:#b} {named}: {err}");
    }
    fs::remove_dir_all(&parent).unwrap();
}
/// Persisted statistics (#192, `RDFSNAP8`): with a producer registered, the build opens the staged base, writes
/// `stats` and a manifest naming it, and the opened base returns exactly those bytes; a failing producer publishes
/// the base without statistics; no staged manifest is left behind; a damaged `stats` file reads as absent.
#[test]
fn a_base_built_with_a_statistics_producer_carries_its_statistics() {
    let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
    let parent = std::env::temp_dir().join(format!("rdf-stats-base-{}", std::process::id()));
    let _ = fs::remove_dir_all(&parent);
    fs::create_dir(&parent).unwrap();
    let source = || crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples((0..50).map(|i| Triple::new(iri(&format!("s{i}")), iri("p"), iri(&format!("o{}", i % 7)))))));
    // The producer sees the finished base: here it records the base's SPO row count as its "statistics".
    set_stats_producer_on_this_thread(Some(Box::new(|snap: &DiskSnapshot| Ok(format!("rows={}", snap.count(Perm::Spo, &[])?).into_bytes()))));
    let with = parent.join("with");
    crate::external_build::from_dataset_keeping(&with, &source(), REQUIRED_ORDERS).unwrap();
    assert_eq!(&fs::read(with.join("MANIFEST")).unwrap()[..8], b"RDFSNAP8");
    assert!(!with.join(STAGED_MANIFEST).exists(), "the staged manifest is removed");
    // Its own manager: the process budget is shared with every test running beside this one.
    let base = DiskSnapshot::open_with_memory(&with, crate::memory_manager::MemoryManager::new(crate::disk_index::cache_budget_bytes())).unwrap();
    base.verify().unwrap();
    let before = base.memory().used(crate::memory_manager::Pool::Resident);
    let stats = base.persisted_stats().unwrap();
    assert_eq!(stats.payload(), b"rows=50");
    assert_eq!(stats.held(), stats.payload().len(), "the hold is the payload's bytes");
    assert_eq!(base.memory().used(crate::memory_manager::Pool::Resident), before + stats.payload().len());
    let mut stats = stats;
    // The admission hold retains the encoded bytes until the decoded synopsis is ready.
    assert!(stats.hold_for_decode(1000));
    assert_eq!(stats.payload(), b"rows=50");
    assert_eq!(stats.held(), 1000);
    // Decoded statistics larger than the payload: held exactly, with encoded bytes released.
    assert!(stats.hold_decoded(1000));
    assert!(stats.payload().is_empty());
    assert_eq!((stats.held(), base.memory().used(crate::memory_manager::Pool::Resident)), (1000, before + 1000));
    // Smaller: the hold shrinks to them.
    assert!(stats.hold_decoded(3));
    assert_eq!((stats.held(), base.memory().used(crate::memory_manager::Pool::Resident)), (3, before + 3));
    // Over limit/8 of the budget: refused, nothing changes; dropping releases every hold.
    let cap = stats_cap(base.memory().limit()) as usize;
    assert!(!stats.hold_decoded(cap + 1));
    assert_eq!(stats.held(), 3);
    assert!(stats.hold_decoded(cap), "exactly the cap fits");
    drop(stats);
    assert_eq!(base.memory().used(crate::memory_manager::Pool::Resident), before, "released with the holds");
    // Over limit/8 of the budget: not read, nothing held, the caller recomputes. The budget must still hold the
    // base's startup minimum (directories, I/O headroom, spill pool; an open that cannot is refused), so this case
    // takes that minimum plus 256 KiB as the budget and a payload larger than an eighth of it.
    let startup = {
        let probe = crate::memory_manager::MemoryManager::new(1 << 40);
        let opened = DiskSnapshot::open_with_memory(&with, std::sync::Arc::clone(&probe)).unwrap();
        let fixed = probe.total() - probe.used(crate::memory_manager::Pool::Cache);
        drop(opened);
        fixed
    };
    let budget = startup + (256 << 10);
    let payload = budget / 8 + 4096;
    set_stats_producer_on_this_thread(Some(Box::new(move |_: &DiskSnapshot| Ok(vec![7u8; payload]))));
    let big = parent.join("big");
    crate::external_build::from_dataset_keeping(&big, &source(), REQUIRED_ORDERS).unwrap();
    let small = crate::memory_manager::MemoryManager::new(budget);
    assert!(stats_cap(small.limit()) < payload as u64);
    let capped = DiskSnapshot::open_with_memory(&big, std::sync::Arc::clone(&small)).unwrap();
    let held = small.used(crate::memory_manager::Pool::Resident);
    assert!(capped.persisted_stats().is_none());
    assert_eq!(small.used(crate::memory_manager::Pool::Resident), held);
    assert_eq!(stats_cap(usize::MAX), stats_file::MAX_FILE);
    // A damaged statistics file reads as absent; the base still opens.
    let mut bytes = fs::read(with.join(STATS_FILE)).unwrap();
    *bytes.last_mut().unwrap() ^= 1;
    fs::write(with.join(STATS_FILE), &bytes).unwrap();
    assert_eq!(DiskSnapshot::open(&with).unwrap().persisted_stats().map(|s| s.payload().to_vec()), None);
    // A failing producer: the base is published without statistics.
    set_stats_producer_on_this_thread(Some(Box::new(|_: &DiskSnapshot| Err(io::Error::other("no statistics")))));
    let without = parent.join("without");
    crate::external_build::from_dataset_keeping(&without, &source(), REQUIRED_ORDERS).unwrap();
    assert_eq!(&fs::read(without.join("MANIFEST")).unwrap()[..8], b"RDFSNAP8");
    assert!(!without.join(STATS_FILE).exists() && !without.join(STAGED_MANIFEST).exists());
    assert_eq!(DiskSnapshot::open(&without).unwrap().persisted_stats().map(|s| s.payload().to_vec()), None);
    // No producer: the manifest is RDFSNAP6 exactly as before.
    set_stats_producer_on_this_thread(None);
    let plain = parent.join("plain");
    crate::external_build::from_dataset_keeping(&plain, &source(), REQUIRED_ORDERS).unwrap();
    assert_eq!(&fs::read(plain.join("MANIFEST")).unwrap()[..8], b"RDFSNAP6");
    assert_eq!(DiskSnapshot::open(&plain).unwrap().persisted_stats().map(|s| s.payload().to_vec()), None);
    fs::remove_dir_all(&parent).unwrap();
}
/// A dataset base (`RDFSNAP5`): every named graph view answers like the overlay it was written from (by term)
/// and like a row model of its quad rows (by ID) for every order, prefix and seek; the catalog keeps empty graphs.
#[test]
fn dataset_base_matches_its_source_and_a_row_model() {
    crate::external_build::keep_orders_on_this_thread(crate::ALL_ORDERS); // this test checks the six-order layout
    use crate::model::{Change, DatasetChange, GraphTarget};
    use triplelight_core::storage::DatasetView;
    let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
    let mut changes = Vec::new();
    for i in 0..400u32 {
        let t = Triple::new(iri(&format!("s{}", i % 23)), iri(&format!("p{}", i % 4)), Literal::new_simple_literal(format!("{}", i % 31)));
        let g = ["g1", "g2", "g3"][(i % 3) as usize];
        changes.push(DatasetChange::Quad(GraphTarget::Named(iri(g)), Change::Insert, t.clone()));
        if i % 5 == 0 { changes.push(DatasetChange::Quad(GraphTarget::Default, Change::Insert, t)) }
    }
    changes.push(DatasetChange::Create { graph: iri("empty"), silent: false });
    let source = crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples([]))).with_dataset_changes(&changes).unwrap().0;
    let parent = std::env::temp_dir().join(format!("rdf-dataset-base-{}", std::process::id()));
    let _ = fs::remove_dir_all(&parent);
    fs::create_dir(&parent).unwrap();
    let dir = parent.join("base");
    write_disk_dataset(&dir, &source).unwrap();
    assert_eq!(&fs::read(dir.join("MANIFEST")).unwrap()[..8], b"RDFSNAP5");
    let disk = std::sync::Arc::new(DiskSnapshot::open(&dir).unwrap());
    disk.verify().unwrap();
    let rows_as_text = |view: &dyn Snapshot, perm: Perm| -> Vec<String> {
        let mut v = Vec::new();
        for b in view.scan(perm, &[]) {
            let b = b.unwrap();
            let r = |id: TermId| view.resolve(id).unwrap().to_string();
            for ((&s, &p), &o) in b.cols[0].iter().zip(&b.cols[1]).zip(&b.cols[2]) { v.push(format!("{} {} {}", r(s), r(p), r(o))) }
        }
        v.sort();
        v
    };
    for p in Perm::ALL { assert_eq!(rows_as_text(&*disk, p), rows_as_text(&source, p), "default {p:?}") }
    let names = |ids: Vec<TermId>, d: &dyn Dictionary| -> Vec<String> { let mut v: Vec<String> = ids.into_iter().map(|g| d.resolve(g).unwrap().to_string()).collect(); v.sort(); v };
    assert_eq!(names(disk.graph_names(), &*disk), names(source.graph_names().unwrap(), &source));
    assert_eq!(disk.graph_names().len(), 4, "the empty graph is in the catalog");
    for g in disk.graph_names() {
        let view = disk.graph_view(g).unwrap();
        let src = source.graph(source.lookup(&disk.resolve(g).unwrap()).unwrap().unwrap()).unwrap().unwrap();
        let mut spo: Vec<[TermId; 3]> = Vec::new();
        for b in view.scan(Perm::Spo, &[]) { let b = b.unwrap(); spo.extend((0..b.len()).map(|i| [b.cols[0][i], b.cols[1][i], b.cols[2][i]])) }
        for p in Perm::ALL {
            assert_eq!(rows_as_text(&view, p), rows_as_text(src, p), "graph {g:?} {p:?}");
            let order = p.order();
            let mut rows: Vec<[TermId; 3]> = spo.iter().map(|r| [r[order[0]], r[order[1]], r[order[2]]]).collect();
            rows.sort();
            let mut prefixes: Vec<Vec<TermId>> = vec![vec![], vec![TermId(1)]];
            for r in rows.iter().step_by(7) { for k in 1..=3 { prefixes.push(r[..k].to_vec()) } }
            for prefix in &prefixes {
                let want: Vec<[TermId; 3]> = rows.iter().filter(|r| r[..prefix.len()] == prefix[..]).copied().collect();
                let mut got = Vec::new();
                for b in view.scan(p, prefix) { let b = b.unwrap(); got.extend((0..b.len()).map(|i| [b.cols[0][i], b.cols[1][i], b.cols[2][i]])) }
                assert_eq!(got, want, "{p:?} {prefix:?}");
                assert_eq!(view.count(p, prefix).unwrap(), want.len() as u64);
                if prefix.len() < 3 {
                    for target in want.iter().map(|r| r[prefix.len()]).chain([TermId(0), TermId(u64::MAX)]) {
                        let expect = want.iter().map(|r| r[prefix.len()]).filter(|&v| v >= target).min();
                        assert_eq!(view.seek(p, prefix, target).unwrap(), expect);
                    }
                }
            }
        }
    }
    assert!(disk.graph_view(TermId(1)).is_none());
    // Without named graphs the dataset writer gives exactly the RDFSNAP4 base of the default graph.
    let plain = crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples([]))).with_changes(
        &changes.iter().filter_map(|c| match c { DatasetChange::Quad(GraphTarget::Default, ch, t) => Some((*ch, t.clone())), _ => None }).collect::<Vec<_>>()).unwrap().0;
    let (a, b) = (parent.join("a"), parent.join("b"));
    write_disk_dataset(&a, &plain).unwrap();
    write_disk_snapshot(&b, &plain).unwrap();
    for entry in fs::read_dir(&b).unwrap() {
        let name = entry.unwrap().file_name();
        assert_eq!(fs::read(a.join(&name)).unwrap(), fs::read(b.join(&name)).unwrap(), "{name:?}");
    }
    assert_eq!(&fs::read(a.join("MANIFEST")).unwrap()[..8], b"RDFSNAP4");
    // Corruption: a catalog byte fails open; a quad row swapped in one order fails verify.
    drop(disk);
    let catalog = fs::read(dir.join(CATALOG_FILE)).unwrap();
    let mut bad_catalog = catalog.clone();
    bad_catalog[20] ^= 1;
    fs::write(dir.join(CATALOG_FILE), &bad_catalog).unwrap();
    assert!(DiskSnapshot::open(&dir).is_err());
    fs::write(dir.join(CATALOG_FILE), &catalog).unwrap();
    let gpos = DiskIndex::<4>::open(dir.join("gpos")).unwrap();
    let mut rows: Vec<[TermId; 4]> = (0..gpos.len()).map(|i| gpos.get(i).unwrap()).collect();
    drop(gpos);
    let last = rows.len() - 1;
    rows[last][3] = TermId(rows[last][3].0 + 1); // a row that is in no other order
    rows.sort();
    rows.dedup();
    let mut out = Vec::new();
    crate::disk_index::write_index(&mut out, rows.into_iter()).unwrap();
    fs::write(dir.join("gpos"), &out).unwrap();
    // Keep the manifest's identity in step, so only verify can notice.
    let mut manifest = fs::read(dir.join("MANIFEST")).unwrap();
    let slot = 7 + 3;
    manifest[8 + slot * 32..8 + slot * 32 + 32].copy_from_slice(&DiskIndex::<4>::open(dir.join("gpos")).unwrap().identity());
    fs::write(dir.join("MANIFEST"), &manifest).unwrap();
    let reopened = DiskSnapshot::open(&dir).unwrap();
    assert!(reopened.verify().is_err());
    fs::remove_dir_all(parent).unwrap();
}

/// A dataset whose named graphs are all empty (only `CREATE GRAPH`): the base builds with empty quad orders,
/// lists every graph, verifies, and each view is empty.
/// #45 step 4 store gate: every stored term reads back and is found again by its text, `lookup(resolve(id)) ==
/// Some(id)`, in an in-memory build (`RDFSNAP3`), an external build (`RDFSNAP4`) and a dataset base (`RDFSNAP5`).
/// The term dictionaries search by the text `Display` renders, so a rendering change would make stored terms
/// unfindable while `verify` still passes. The stores are byte-identical to main's (PR #103), so this also covers
/// stores built by main.
#[test]
fn every_stored_term_is_found_by_its_text() {
    crate::external_build::keep_orders_on_this_thread(crate::ALL_ORDERS); // this test checks the six-order layout
    use crate::model::{Change, DatasetChange, GraphTarget};
    use triplelight_core::storage::DatasetView;
    use triplelight_rdf::BlankNode;
    let iri = |s: &str| NamedNode::new(s).unwrap();
    let xsd = |t: &str| iri(&format!("http://www.w3.org/2001/XMLSchema#{t}"));
    let objects: Vec<Term> = vec![
        Literal::new_simple_literal("plain").into(),
        Literal::new_simple_literal("tab\t new\n line\r \"quote\" back\\slash").into(),
        Literal::new_simple_literal("control \u{0} \u{1} \u{1f} \u{7f}").into(),
        Literal::new_simple_literal("é ü 中文 \u{1F600}").into(),
        Literal::new_simple_literal("").into(),
        Literal::new_simple_literal("seven!!").into(), // a short string: an inline ID in memory stores
        Literal::new_language_tagged_literal("hello", "en-GB").unwrap().into(),
        Literal::new_language_tagged_literal("hallo", "DE-at").unwrap().into(),
        Literal::new_typed_literal("0042", xsd("integer")).into(),
        Literal::new_typed_literal("typed string", xsd("string")).into(),
        Literal::new_typed_literal("1.5e3", xsd("double")).into(),
        Literal::new_typed_literal("x", iri("http://ex/custom-type")).into(),
        iri("http://ex/é/%20?q=1#frag").into(),
        iri(&format!("http://ex/long/{}", "seg/".repeat(500))).into(),
        BlankNode::new("b1").unwrap().into(),
        BlankNode::new("a1b2c3d4e5f6a7b8").unwrap().into(), // hex: oxrdf's numeric-ID form
        BlankNode::new("0123").unwrap().into(),
        BlankNode::default().into(),
    ];
    let subjects = [iri("http://ex/s"), iri("http://ex/s2")];
    let mut triples = Vec::new();
    for (i, o) in objects.iter().enumerate() {
        let s: triplelight_rdf::NamedOrBlankNode = if i % 3 == 0 { BlankNode::new(format!("s{i}")).unwrap().into() } else { subjects[i % 2].clone().into() };
        triples.push(Triple::new(s, iri(&format!("http://ex/p{}", i % 4)), o.clone()));
    }
    let check = |label: &str, dir: &Path, named: bool| {
        let disk = std::sync::Arc::new(DiskSnapshot::open(dir).unwrap());
        disk.verify().unwrap();
        let mut ids: Vec<TermId> = Vec::new();
        let mut views: Vec<&dyn Snapshot> = vec![&*disk];
        let graph_views: Vec<DiskGraph> = disk.graph_names().into_iter().filter_map(|g| { ids.push(g); disk.graph_view(g) }).collect();
        for v in &graph_views { views.push(v) }
        for view in views {
            for b in view.scan(Perm::Spo, &[]) { let b = b.unwrap(); for c in &b.cols { ids.extend(c.iter().copied()) } }
        }
        ids.sort_unstable();
        ids.dedup();
        assert!(ids.len() > objects.len(), "{label}: {} IDs", ids.len());
        for &id in &ids {
            let term = disk.resolve(id).unwrap();
            assert_eq!(disk.lookup(&term).unwrap(), Some(id), "{label}: {term} (id {id:?}) is not found by its text");
        }
        assert_eq!(disk.lookup(&Literal::new_simple_literal("never stored").into()).unwrap(), None, "{label}");
        if named { assert_eq!(disk.graph_names().len(), 2, "{label}") }
        assert_eq!(&fs::read(dir.join("MANIFEST")).unwrap()[..8], match (label, named) { ("in-memory", _) => b"RDFSNAP3", (_, false) => b"RDFSNAP4", (_, true) => b"RDFSNAP5" }, "{label}");
    };
    let parent = std::env::temp_dir().join(format!("rdf-lookup-round-trip-{}", std::process::id()));
    let _ = fs::remove_dir_all(&parent);
    fs::create_dir(&parent).unwrap();
    // In-memory build: RDFSNAP3 (two dictionary files).
    let memory = MemorySnapshot::from_triples(triples.clone());
    DiskSnapshot::create(parent.join("memory"), &memory).unwrap();
    check("in-memory", &parent.join("memory"), false);
    // External build: RDFSNAP4 (the unified dictionary).
    write_disk_snapshot(parent.join("external"), &memory).unwrap();
    check("external", &parent.join("external"), false);
    // Dataset base: RDFSNAP5, with the same terms also in named graphs and as graph names.
    let mut changes: Vec<DatasetChange> = triples.iter().map(|t| DatasetChange::Quad(GraphTarget::Default, Change::Insert, t.clone())).collect();
    for (i, t) in triples.iter().enumerate() {
        changes.push(DatasetChange::Quad(GraphTarget::Named(iri(if i % 2 == 0 { "http://ex/g/é" } else { "http://ex/g2" })), Change::Insert, t.clone()));
    }
    let source = crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples([]))).with_dataset_changes(&changes).unwrap().0;
    assert_eq!(source.graph_names().unwrap().len(), 2);
    write_disk_dataset(parent.join("dataset"), &source).unwrap();
    check("dataset", &parent.join("dataset"), true);
    fs::remove_dir_all(parent).unwrap();
}

#[test]
fn dataset_base_with_only_empty_named_graphs() {
    crate::external_build::keep_orders_on_this_thread(crate::ALL_ORDERS); // this test checks the six-order layout
    use crate::model::{Change, DatasetChange, GraphTarget};
    let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
    let changes = vec![
        DatasetChange::Quad(GraphTarget::Default, Change::Insert, Triple::new(iri("s"), iri("p"), Literal::new_simple_literal("o"))),
        DatasetChange::Create { graph: iri("e1"), silent: false },
        DatasetChange::Create { graph: iri("e2"), silent: false },
    ];
    let source = crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples([]))).with_dataset_changes(&changes).unwrap().0;
    let dir = std::env::temp_dir().join(format!("rdf-dataset-empty-graphs-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    write_disk_dataset(&dir, &source).unwrap();
    assert_eq!(&fs::read(dir.join("MANIFEST")).unwrap()[..8], b"RDFSNAP5");
    let disk = std::sync::Arc::new(DiskSnapshot::open(&dir).unwrap());
    disk.verify().unwrap();
    let mut names: Vec<String> = disk.graph_names().into_iter().map(|g| disk.resolve(g).unwrap().to_string()).collect();
    names.sort();
    assert_eq!(names, ["<http://ex/e1>", "<http://ex/e2>"]);
    for g in disk.graph_names() {
        let view = disk.graph_view(g).unwrap();
        for p in Perm::ALL {
            assert_eq!(view.count(p, &[]).unwrap(), 0);
            assert!(view.scan(p, &[]).next().is_none());
            assert_eq!(view.seek(p, &[], TermId(0)).unwrap(), None);
        }
    }
    assert_eq!(disk.count(Perm::Spo, &[]).unwrap(), 1);
    assert!(!dir.join(".quads.raw").exists(), "no scratch is left behind");
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn generic_snapshot_writer_reopens_and_refuses_overwrite() {
    let source = MemorySnapshot::from_triples([Triple::new(
        NamedNode::new("urn:s").unwrap(),
        NamedNode::new("urn:p").unwrap(),
        Literal::new_language_tagged_literal("hello", "en").unwrap(),
    )]);
    let parent = std::env::temp_dir().join(format!("rdf-disk-generic-{}", std::process::id()));
    fs::create_dir(&parent).unwrap();
    let first = parent.join("first");
    let second = parent.join("second");
    write_disk_snapshot(&first, &source).unwrap();
    let disk = DiskSnapshot::open(&first).unwrap();
    write_disk_snapshot(&second, &disk).unwrap();
    assert!(write_disk_snapshot(&second, &disk).is_err());
    let copy = DiskSnapshot::open(&second).unwrap();
    copy.verify().unwrap();
    let q = "SELECT ?s ?p ?o WHERE { ?s ?p ?o }";
    assert_eq!(
        format!("{:?}", crate::exec::query(&source, q).unwrap()),
        format!("{:?}", crate::exec::query(&copy, q).unwrap())
    );
    drop(copy);
    drop(disk);
    fs::remove_dir_all(parent).unwrap();
}
#[test]
fn lazy_dictionary_block_corruption_is_reported_as_query_error() {
    let triple = Triple::new(
        NamedNode::new("urn:s").unwrap(),
        NamedNode::new("urn:p").unwrap(),
        Literal::new_simple_literal("data"),
    );
    let source = MemorySnapshot::from_triples([triple]);
    let dir =
        std::env::temp_dir().join(format!("rdf-lazy-query-corrupt-{}", std::process::id()));
    DiskSnapshot::create(&dir, &source).unwrap();
    let path = dir.join("dictionary.term");
    let mut bytes = fs::read(&path).unwrap();
    bytes[8] ^= 1;
    fs::write(path, bytes).unwrap();
    let disk = DiskSnapshot::open(&dir).unwrap();
    let err = crate::exec::query(&disk, "SELECT ?o WHERE { <urn:s> <urn:p> ?o }").unwrap_err();
    assert_eq!(err.kind, crate::exec::QueryErrorKind::Storage);
    drop(disk);
    fs::remove_dir_all(dir).unwrap();
}
#[test]
fn lazy_dictionary_corruption_aborts_id_serialization() {
    let triple = Triple::new(
        NamedNode::new("urn:s").unwrap(),
        NamedNode::new("urn:p").unwrap(),
        Literal::new_simple_literal("data"),
    );
    let source = MemorySnapshot::from_triples([triple]);
    let dir =
        std::env::temp_dir().join(format!("rdf-lazy-output-corrupt-{}", std::process::id()));
    DiskSnapshot::create(&dir, &source).unwrap();
    let path = dir.join("dictionary.id");
    let mut bytes = fs::read(&path).unwrap();
    bytes[8] ^= 1;
    fs::write(path, bytes).unwrap();
    let disk = DiskSnapshot::open(&dir).unwrap();
    let opts = crate::exec::Options {
        raw_ids: true,
        ..Default::default()
    };
    let crate::exec::QueryResult::Ids(result) =
        crate::exec::query_with(&disk, "SELECT ?s ?p ?o WHERE { ?s ?p ?o }", &opts).unwrap()
    else {
        panic!("expected IDs")
    };
    assert!(crate::exec::results::serialize_ids(&result, &disk).is_err());
    drop(disk);
    fs::remove_dir_all(dir).unwrap();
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
    let mut out = File::create(dir.join("sop")).unwrap();
    write_index(&mut out, source.index_rows(0)).unwrap();
    drop(out);
    let mut manifest = fs::read(dir.join("MANIFEST")).unwrap();
    let offset = 8 + 3 * 32;
    manifest[offset..offset + 32]
        .copy_from_slice(&DiskIndex::<3>::open(dir.join("sop")).unwrap().identity());
    fs::write(dir.join("MANIFEST"), manifest).unwrap();
    let disk = DiskSnapshot::open(&dir).unwrap();
    assert!(disk.verify_permutations().is_err());
    drop(disk);
    fs::remove_dir_all(dir).unwrap();
}
/// Three triples whose IDs are all in the dictionary, written as a fresh snapshot in `dir`.
fn three_triple_snapshot(dir: &Path) -> MemorySnapshot {
    let p = NamedNode::new("urn:p").unwrap();
    let source = MemorySnapshot::from_triples((0..3).map(|i| {
        Triple::new(NamedNode::new(format!("urn:s{i}")).unwrap(), p.clone(), Literal::new_simple_literal(format!("value number {i}")))
    }));
    DiskSnapshot::create(dir, &source).unwrap();
    source
}
/// Replace one manifest slot's file: slot 0 term dictionary, 1 ID dictionary, 2.. the six orders of `Perm::ALL`.
fn replace_manifest_identity(dir: &Path, slot: usize, identity: [u8; 32]) {
    let mut manifest = fs::read(dir.join("MANIFEST")).unwrap();
    manifest[8 + slot * 32..8 + (slot + 1) * 32].copy_from_slice(&identity);
    fs::write(dir.join("MANIFEST"), manifest).unwrap();
}
fn rewrite_order(dir: &Path, perm: Perm, mut rows: Vec<[TermId; 3]>) {
    rows.sort_unstable();
    let name = FILES[1 + Perm::ALL.iter().position(|x| *x == perm).unwrap()];
    fs::remove_file(dir.join(name)).unwrap();
    let mut out = File::create(dir.join(name)).unwrap();
    write_index(&mut out, rows.into_iter()).unwrap();
    drop(out);
    let slot = 2 + Perm::ALL.iter().position(|x| *x == perm).unwrap();
    replace_manifest_identity(dir, slot, DiskIndex::<3>::open(dir.join(name)).unwrap().identity());
}
fn verify_error(dir: &Path) -> String {
    let disk = DiskSnapshot::open(dir).unwrap();
    let err = disk.verify().expect_err("verify must fail").to_string();
    drop(disk);
    fs::remove_dir_all(dir).unwrap();
    err
}
#[test]
fn verify_rejects_a_non_spo_order_with_one_triple_swapped_for_another_valid_triple() {
    // Same count, still sorted, every ID valid, but one row is a triple SPO does not contain (Kaiming 0b631830):
    // exactly the case the SPO-only reference check depends on the permutation phase to catch.
    let dir = std::env::temp_dir().join(format!("rdf-verify-swap-{}", std::process::id()));
    let source = three_triple_snapshot(&dir);
    let spo: Vec<[TermId; 3]> = source.index_rows(0).collect();
    let order = Perm::Osp.order();
    let mut osp: Vec<_> = spo.iter().map(|r| [r[order[0]], r[order[1]], r[order[2]]]).collect();
    let foreign = [spo[0][0], spo[0][1], spo[1][2]]; // s0 p o1: valid IDs, not a stored triple
    osp[2] = [foreign[order[0]], foreign[order[1]], foreign[order[2]]];
    rewrite_order(&dir, Perm::Osp, osp);
    assert!(verify_error(&dir).contains("permutation contents disagree"));
}
#[test]
fn verify_rejects_an_id_missing_from_the_dictionary_that_only_a_non_spo_order_contains() {
    let dir = std::env::temp_dir().join(format!("rdf-verify-unknown-{}", std::process::id()));
    let source = three_triple_snapshot(&dir);
    let spo: Vec<[TermId; 3]> = source.index_rows(0).collect();
    let order = Perm::Pos.order();
    let mut pos: Vec<_> = spo.iter().map(|r| [r[order[0]], r[order[1]], r[order[2]]]).collect();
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
    let by_term = super::super::lazy_dictionary::LazyIndex::open(&dir.join("dictionary.term"), super::super::lazy_dictionary::Order::Term).unwrap();
    let mut rows = Vec::new();
    by_term.for_each(&mut |id, term| { rows.push((id, term.clone())); Ok(()) }).unwrap();
    drop(by_term);
    // Swap the IDs of the first two terms: still a valid, sorted term index, but it disagrees with the ID index.
    let (a, b) = (rows[0].0, rows[1].0);
    rows[0].0 = b;
    rows[1].0 = a;
    rows.sort_by(|x, y| x.1.to_string().cmp(&y.1.to_string()).then(x.0.cmp(&y.0)));
    fs::remove_file(dir.join("dictionary.term")).unwrap();
    super::super::lazy_dictionary::write_index(&dir.join("dictionary.term"), super::super::lazy_dictionary::Order::Term, rows.into_iter().map(Ok)).unwrap();
    let identity = super::super::lazy_dictionary::LazyIndex::open(&dir.join("dictionary.term"), super::super::lazy_dictionary::Order::Term).unwrap().identity();
    replace_manifest_identity(&dir, 0, identity);
    assert!(verify_error(&dir).contains("dictionary index disagreement"));
}
#[test]
fn a_term_index_cannot_repeat_a_term_under_two_ids() {
    // Term-order keys are the term text alone, and both the writer and every block decode require strictly
    // increasing keys, so a repeated term is unrepresentable; `verify` keeps an explicit guard as well.
    let dir = std::env::temp_dir().join(format!("rdf-verify-dict-dup-{}", std::process::id()));
    three_triple_snapshot(&dir);
    let by_term = super::super::lazy_dictionary::LazyIndex::open(&dir.join("dictionary.term"), super::super::lazy_dictionary::Order::Term).unwrap();
    let mut rows = Vec::new();
    by_term.for_each(&mut |id, term| { rows.push((id, term.clone())); Ok(()) }).unwrap();
    drop(by_term);
    rows[1].1 = rows[0].1.clone();
    rows.sort_by(|x, y| x.1.to_string().cmp(&y.1.to_string()).then(x.0.cmp(&y.0)));
    let path = dir.join("dictionary.term.dup");
    let err = super::super::lazy_dictionary::write_index(&path, super::super::lazy_dictionary::Order::Term, rows.into_iter().map(Ok)).unwrap_err();
    assert!(err.to_string().contains("not unique"), "{err}");
    fs::remove_dir_all(dir).unwrap();
}
// ---- RDFSNAP4 (external-build) stores: the verify corruption cases of the RDFSNAP3 tests above ----
/// Builds a three-triple store through the external build (manifest RDFSNAP4) and returns its SPO rows.
fn unified_snapshot(dir: &Path) -> Vec<[TermId; 3]> {
    let nt = dir.with_extension("nt");
    let text: String = (0..3).map(|i| format!("<urn:s{i}> <urn:p> \"value number {i}\" .\n")).collect();
    fs::write(&nt, text).unwrap();
    super::super::external_build::from_nt(dir, Some(&nt)).unwrap();
    fs::remove_file(&nt).unwrap();
    let disk = DiskSnapshot::open(dir).unwrap();
    assert_eq!(&fs::read(dir.join("MANIFEST")).unwrap()[..8], b"RDFSNAP4");
    let spo = disk.index(Perm::Spo);
    (0..spo.len()).map(|i| spo.get(i).unwrap()).collect()
}
/// RDFSNAP4 manifest slots: 0 the unified dictionary, 1.. the six orders of `Perm::ALL`.
fn replace_identity4(dir: &Path, slot: usize, identity: [u8; 32]) {
    let mut manifest = fs::read(dir.join("MANIFEST")).unwrap();
    manifest[8 + slot * 32..8 + (slot + 1) * 32].copy_from_slice(&identity);
    fs::write(dir.join("MANIFEST"), manifest).unwrap();
}
fn rewrite_order4(dir: &Path, perm: Perm, mut rows: Vec<[TermId; 3]>) {
    rows.sort_unstable();
    let pos = Perm::ALL.iter().position(|x| *x == perm).unwrap();
    let name = FILES[1 + pos];
    fs::remove_file(dir.join(name)).unwrap();
    let mut out = File::create(dir.join(name)).unwrap();
    write_index(&mut out, rows.into_iter()).unwrap();
    drop(out);
    replace_identity4(dir, 1 + pos, DiskIndex::<3>::open(dir.join(name)).unwrap().identity());
}
#[test]
fn unified_verify_rejects_a_non_spo_order_with_one_triple_swapped() {
    crate::external_build::keep_orders_on_this_thread(crate::ALL_ORDERS); // this test checks the six-order layout
    let dir = std::env::temp_dir().join(format!("rdf-verify4-swap-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    let spo = unified_snapshot(&dir);
    let order = Perm::Osp.order();
    let mut osp: Vec<_> = spo.iter().map(|r| [r[order[0]], r[order[1]], r[order[2]]]).collect();
    let foreign = [spo[0][0], spo[0][1], spo[1][2]];
    osp[2] = [foreign[order[0]], foreign[order[1]], foreign[order[2]]];
    rewrite_order4(&dir, Perm::Osp, osp);
    assert!(verify_error(&dir).contains("permutation contents disagree"));
}
#[test]
fn unified_verify_rejects_an_id_missing_from_the_dictionary() {
    crate::external_build::keep_orders_on_this_thread(crate::ALL_ORDERS); // this test checks the six-order layout
    let dir = std::env::temp_dir().join(format!("rdf-verify4-unknown-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    let spo = unified_snapshot(&dir);
    let order = Perm::Pos.order();
    let mut pos: Vec<_> = spo.iter().map(|r| [r[order[0]], r[order[1]], r[order[2]]]).collect();
    let unknown = TermId((1 << 60) | 0x0fff_ffff_ffff_fff0);
    let foreign = [unknown, spo[0][1], spo[0][2]];
    pos[1] = [foreign[order[0]], foreign[order[1]], foreign[order[2]]];
    rewrite_order4(&dir, Perm::Pos, pos);
    assert!(verify_error(&dir).contains("permutation contents disagree"));
}
mod corruption;
#[test]
fn roundtrip_prefix_seek_and_checksum() {
    let p = NamedNode::new("urn:p").unwrap();
    let triples: Vec<_> = (0..600)
        .map(|i| {
            Triple::new(
                NamedNode::new(format!("urn:s{i}")).unwrap(),
                p.clone(),
                Literal::new_simple_literal(format!("v{}", i % 4)),
            )
        })
        .collect();
    let source = MemorySnapshot::from_triples(triples.clone());
    let dir = std::env::temp_dir().join(format!("rdf-disk-snapshot-{}", std::process::id()));
    DiskSnapshot::create(&dir, &source).unwrap();
    let disk = DiskSnapshot::open(&dir).unwrap();
    disk.verify_permutations().unwrap();
    for perm in Perm::ALL {
        let src: Vec<_> = source
            .scan(perm, &[])
            .map(|b| b.unwrap())
            .flat_map(|b| {
                (0..b.len())
                    .map(|i| [b.cols[0][i], b.cols[1][i], b.cols[2][i]])
                    .collect::<Vec<_>>()
            })
            .collect();
        let dst: Vec<_> = disk
            .scan(perm, &[])
            .map(|b| b.unwrap())
            .flat_map(|b| {
                (0..b.len())
                    .map(|i| [b.cols[0][i], b.cols[1][i], b.cols[2][i]])
                    .collect::<Vec<_>>()
            })
            .collect();
        assert_eq!(src, dst);
        for row in src.iter().step_by(17) {
            for n in 0..=3 {
                let prefix = &row[..n];
                assert_eq!(
                    source.count(perm, prefix).unwrap(),
                    disk.count(perm, prefix).unwrap()
                );
                if n < 3 {
                    assert_eq!(
                        source.seek(perm, prefix, row[n]).unwrap(),
                        disk.seek(perm, prefix, row[n]).unwrap()
                    );
                }
            }
        }
    }
    for query in [
        "SELECT ?s ?o WHERE { ?s <urn:p> ?o } ORDER BY ?s LIMIT 25",
        "ASK { <urn:s5> <urn:p> \"v1\" }",
        "SELECT ?s WHERE { ?s <urn:p> \"v2\" } ORDER BY ?s LIMIT 10",
    ] {
        let memory = crate::exec::query(&source, query).unwrap();
        let persisted = crate::exec::query(&disk, query).unwrap();
        assert_eq!(
            crate::exec::results::serialize(&memory),
            crate::exec::results::serialize(&persisted)
        );
    }
    let t: Term = triples[7].object.clone();
    assert_eq!(disk.lookup(&t).unwrap(), source.lookup(&t).unwrap());
    assert_eq!(disk.resolve(disk.lookup(&t).unwrap().unwrap()).unwrap(), t);
    drop(disk);
    let path = dir.join("spo");
    let mut bytes = fs::read(&path).unwrap();
    *bytes.last_mut().unwrap() ^= 1;
    fs::write(path, bytes).unwrap();
    assert!(DiskSnapshot::open(&dir).is_err());
    fs::remove_dir_all(dir).unwrap();
}

/// #236: leapfrog joins over a disk base, whose probes resume across seeks (same block, gallop, or a full search when
/// a seek goes backward or switches prefix), answer exactly as over the in-memory source, whose probes are stateless.
/// Every order holds thousands of rows (many 256-row blocks), and the cyclic patterns walk each pattern's index at
/// several trie depths, so all three search branches run: the row, count and grouped-count leapfrog paths.
#[test]
fn leapfrog_over_a_disk_base_answers_like_memory() {
    let e = NamedNode::new("urn:e").unwrap();
    let f = NamedNode::new("urn:f").unwrap();
    let node = |i: usize| NamedNode::new(format!("urn:n{i}")).unwrap();
    let mut triples = Vec::new();
    for i in 0..150usize {
        for j in 0..150usize {
            if i != j && (i * 7 + j * 13) % 5 == 0 { triples.push(Triple::new(node(i), e.clone(), node(j))) }
            if i != j && (i * 3 + j * 11) % 7 == 0 { triples.push(Triple::new(node(i), f.clone(), node(j))) }
        }
    }
    assert!(triples.len() > 4 * 256 * 3, "several blocks per order");
    let source = MemorySnapshot::from_triples(triples);
    let dir = std::env::temp_dir().join(format!("rdf-leapfrog-disk-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    DiskSnapshot::create(&dir, &source).unwrap();
    let disk = DiskSnapshot::open(&dir).unwrap();
    for query in [
        "SELECT ?a ?b ?c WHERE { ?a <urn:e> ?b . ?b <urn:e> ?c . ?c <urn:e> ?a } ORDER BY ?a ?b ?c",
        "SELECT ?a ?b ?c WHERE { ?a <urn:e> ?b . ?b <urn:f> ?c . ?a <urn:f> ?c } ORDER BY ?a ?b ?c",
        "SELECT (COUNT(*) AS ?n) WHERE { ?a <urn:e> ?b . ?b <urn:e> ?c . ?c <urn:f> ?a }",
        "SELECT ?a (COUNT(*) AS ?n) WHERE { ?a <urn:f> ?b . ?b <urn:e> ?c . ?c <urn:e> ?a } GROUP BY ?a ORDER BY ?a",
    ] {
        let memory = crate::exec::query(&source, query).unwrap();
        let persisted = crate::exec::query(&disk, query).unwrap();
        assert_eq!(crate::exec::results::serialize(&memory), crate::exec::results::serialize(&persisted), "{query}");
    }
    drop(disk);
    fs::remove_dir_all(dir).unwrap();
}

/// A disk base keeps its wide tables beside it: the first `with_tables` builds and writes `tables.v1`, the next
/// reads it, and a read-only one writes nothing.
#[test]
fn a_disk_base_keeps_its_wide_tables_beside_it() {
    use crate::wide_tables::{BuildOptions, Rebuild, TablesSource};
    let dir = std::env::temp_dir().join(format!("rdf-base-tables-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    let ty = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>";
    let nt: String = (0..50).map(|i| format!("<urn:s{i}> {ty} <urn:T> .\n<urn:s{i}> <urn:p> <urn:o{}> .\n", i % 5)).collect();
    write_disk_snapshot(&dir, &MemorySnapshot::from_ntriples(nt.as_bytes()).unwrap()).unwrap();
    let options = BuildOptions { min_fill: 0.5, min_share: 0.0 };
    let (_, source) = DiskSnapshot::open(&dir).unwrap().with_tables(options, false).unwrap();
    assert_eq!(source, TablesSource::BuiltUnsaved { reason: Rebuild::Missing });
    assert!(!dir.join(crate::wide_tables::TABLE_FILE).exists(), "read-only: nothing written");
    let (built, source) = DiskSnapshot::open(&dir).unwrap().with_tables(options, true).unwrap();
    assert_eq!(source, TablesSource::Built { reason: Rebuild::Missing });
    assert!(built.table_count() > 0);
    let (loaded, source) = DiskSnapshot::open(&dir).unwrap().with_tables(options, true).unwrap();
    assert_eq!(source, TablesSource::Loaded);
    assert_eq!((loaded.table_count(), loaded.table_triples()), (built.table_count(), built.table_triples()));
    fs::remove_dir_all(&dir).unwrap();
}
/// Views v2 (#192): every snapshot of a disk store can open a view's rows inside its base's block budget, after a
/// write and after a compaction (then in the new base's budget); a snapshot over a memory base has none to join. A
/// view opened before a compaction keeps the old base's budget (the join holds only that budget), so it still reads
/// after the swap and after the store is gone, and its bytes go back to that budget when it drops.
#[cfg(unix)]
#[test]
fn snapshots_join_their_disk_base_block_budget() {
    use crate::store::{Change, Overlay, Store};
    let dir = std::env::temp_dir().join(format!("rdf-join-budget-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    let store = Store::open_with(&dir, None, Box::new(DiskBase { workers: 1 })).unwrap();
    let rows = dir.with_extension("rows");
    write_index(File::create(&rows).unwrap(), (1..601usize).map(|i| [TermId(i as u64), TermId(1), TermId(2)])).unwrap();
    let joined = |o: &Overlay| o.join_block_budget(&rows).expect("a disk base has a budget to join").unwrap();
    let before = joined(&store.snapshot());
    assert_eq!(before.len(), 600);
    let t = Triple::new(NamedNode::new("http://ex/a").unwrap(), NamedNode::new("http://ex/p").unwrap(), Literal::new_simple_literal("1"));
    store.commit(&[(Change::Insert, t)]).unwrap();
    assert_eq!(joined(&store.snapshot()).len(), 600, "carried to the next snapshot");
    store.compact().unwrap();
    assert_eq!(joined(&store.snapshot()).len(), 600, "and to the new base's");
    drop(store);
    assert_eq!(before.get(599).unwrap()[0], TermId(600), "the old budget outlives its base for the view");
    drop(before);
    assert!(Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples([]))).join_block_budget(&rows).is_none());
    std::fs::remove_file(&rows).unwrap();
    std::fs::remove_dir_all(&dir).unwrap();
}
/// The base swap behind `snapshots_join_their_disk_base_block_budget`, with its accounting: a view opened through the
/// old base's join keeps charging the old base's budget after that base is dropped, and gives every byte back to it
/// when the view drops, while the new base's budget never changes.
#[test]
fn a_view_stays_in_the_old_base_budget_across_a_swap() {
    let dir = std::env::temp_dir().join(format!("rdf-join-swap-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir(&dir).unwrap();
    let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
    for name in ["old", "new"] {
        let triples: Vec<Triple> = (0..500).map(|i| Triple::new(iri(&format!("s{i}")), iri("p"), iri(name))).collect();
        let src = crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples(triples)));
        crate::external_build::from_dataset_keeping(&dir.join(name), &src, REQUIRED_ORDERS).unwrap();
    }
    let rows = dir.join("rows");
    write_index(File::create(&rows).unwrap(), (1..2001usize).map(|i| [TermId(i as u64), TermId(1), TermId(2)])).unwrap();
    // Both bases on one manager, as the process budget puts them; its own here, so parallel tests cannot move it.
    let memory = crate::memory_manager::MemoryManager::new(crate::disk_index::cache_budget_bytes());
    let old = DiskSnapshot::open_with_memory(dir.join("old"), std::sync::Arc::clone(&memory)).unwrap();
    let new = DiskSnapshot::open_with_memory(dir.join("new"), std::sync::Arc::clone(&memory)).unwrap();
    let cache = || memory.used(crate::memory_manager::Pool::Cache);
    let (old_budget, new_budget) = (std::sync::Arc::clone(&old.block_budget.0), std::sync::Arc::clone(&new.block_budget.0));
    // The swap's order: a query still holds the old base's join when the compaction drops that base.
    let join = old.block_budget_join();
    drop(old);
    let (old_baseline, new_baseline, cache_baseline) = (old_budget.used(), new_budget.used(), cache());
    let view = join(&rows).unwrap();
    for i in (0..2000).step_by(256) { assert_eq!(view.get(i).unwrap()[0], TermId(i + 1), "the view reads after its base is gone") }
    assert!(old_budget.used() > old_baseline, "its blocks are charged to the old budget: {} of {old_baseline}", old_budget.used());
    assert_eq!(new_budget.used(), new_baseline, "and not to the new one");
    assert_eq!(cache() - cache_baseline, (old_budget.used() - old_baseline) as usize, "the manager holds exactly the view's bytes");
    drop(view);
    assert_eq!(old_budget.used(), old_baseline, "dropping the view gives its bytes back to the old budget");
    assert_eq!(new_budget.used(), new_baseline);
    assert_eq!(cache(), cache_baseline, "and to the manager");
    drop(new);
    fs::remove_dir_all(&dir).unwrap();
}
/// Reads every row of every kept order and resolves every term, so both the index and the dictionary caches fill.
fn touch_everything(snap: &dyn Snapshot) {
    for perm in Perm::ALL {
        for batch in snap.scan(perm, &[]) {
            let batch = batch.unwrap();
            for col in &batch.cols { for &id in col.iter() { snap.resolve(id).unwrap(); } }
        }
    }
}
/// L3 step 2 on gen-7: two bases opened on one manager both charge it, the dictionary included (its blocks are
/// cached only into what the manager has free), and each gives its bytes back when it drops.
#[test]
fn two_bases_draw_on_one_memory_budget_dictionary_included() {
    use crate::memory_manager::{MemoryManager, Pool};
    let dir = std::env::temp_dir().join(format!("rdf-one-budget-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir(&dir).unwrap();
    let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
    for name in ["a", "b"] {
        let triples: Vec<Triple> = (0..3000).map(|i| Triple::new(iri(&format!("{name}{i}")), iri("p"), Literal::new_simple_literal(format!("v{i}")))).collect();
        let src = crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples(triples)));
        crate::external_build::from_dataset_keeping(&dir.join(name), &src, REQUIRED_ORDERS).unwrap();
    }
    let memory = MemoryManager::new(crate::disk_index::cache_budget_bytes());
    let a = DiskSnapshot::open_with_memory(dir.join("a"), std::sync::Arc::clone(&memory)).unwrap();
    let resident_a = memory.used(Pool::Resident);
    touch_everything(&a);
    let cache_a = memory.used(Pool::Cache);
    let (indexes_a, _, _) = &a.block_budget;
    assert!(cache_a > indexes_a.used() as usize, "the dictionary's blocks are charged too: {cache_a} vs index {}", indexes_a.used());
    let b = DiskSnapshot::open_with_memory(dir.join("b"), std::sync::Arc::clone(&memory)).unwrap();
    touch_everything(&b);
    assert!(memory.used(Pool::Cache) > cache_a && memory.used(Pool::Resident) > resident_a, "both bases charge the one budget");
    assert!(memory.total() <= memory.limit());
    let both = memory.used(Pool::Cache);
    drop(a);
    assert!(memory.used(Pool::Cache) + cache_a / 2 <= both, "a dropped base gives its cache bytes back: {} of {both}", memory.used(Pool::Cache));
    drop(b);
    assert_eq!((memory.used(Pool::Cache), memory.used(Pool::Resident)), (0, 0), "and nothing is left once both are gone");
    fs::remove_dir_all(&dir).unwrap();
}
/// Kaiming's condition (#192 21ca420a): the first commit that shares one manager across compactions brings a
/// store-level test. A store whose bases all open on one manager compacts several times, reading everything between
/// compactions: the manager holds only the live base (it never grows by a base per compaction), and closing the store
/// gives every byte back.
#[cfg(unix)]
#[test]
fn compactions_on_one_memory_budget_hold_only_the_live_base() {
    use crate::memory_manager::{MemoryManager, Pool};
    use crate::store::{BaseFormat, Change, Overlay, Store};
    struct OneBudget(std::sync::Arc<MemoryManager>);
    impl BaseFormat for OneBudget {
        fn write(&self, dir: &Path, src: &dyn Snapshot) -> io::Result<()> { DiskBase { workers: 1 }.write(dir, src) }
        fn import(&self, dir: &Path, ntriples: Option<&Path>) -> io::Result<()> { DiskBase { workers: 1 }.import(dir, ntriples) }
        fn open(&self, dir: &Path) -> io::Result<std::sync::Arc<dyn Snapshot>> {
            Ok(std::sync::Arc::new(DiskSnapshot::open_with_memory(dir, std::sync::Arc::clone(&self.0))?))
        }
        fn rewrite(&self, previous: &Path, dir: &Path, src: &Overlay, dataset: bool) -> io::Result<()> {
            DiskBase { workers: 1 }.rewrite(previous, dir, src, dataset)
        }
    }
    let dir = std::env::temp_dir().join(format!("rdf-compact-one-budget-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    let memory = MemoryManager::new(crate::disk_index::cache_budget_bytes());
    let store = Store::open_with(&dir, None, Box::new(OneBudget(std::sync::Arc::clone(&memory)))).unwrap();
    let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
    let rows: Vec<(Change, Triple)> = (0..2000).map(|i| (Change::Insert, Triple::new(iri(&format!("s{i}")), iri("p"), Literal::new_simple_literal(format!("v{i}"))))).collect();
    store.commit(&rows).unwrap();
    let mut after_first = 0;
    for round in 0..4 {
        store.commit(&[(Change::Insert, Triple::new(iri(&format!("r{round}")), iri("p"), Literal::new_simple_literal("x")))]).unwrap();
        store.compact().unwrap();
        touch_everything(&*store.snapshot());
        let held = memory.used(Pool::Cache) + memory.used(Pool::Resident);
        if round == 0 { after_first = held } else {
            // One extra triple per round: the live base barely grows, a leaked base would double the charge.
            assert!(held < after_first + after_first / 4, "round {round}: {held} bytes held, {after_first} after the first compaction");
        }
    }
    drop(store);
    assert_eq!((memory.used(Pool::Cache), memory.used(Pool::Resident)), (0, 0), "a closed store holds nothing");
    fs::remove_dir_all(&dir).unwrap();
}
/// D2 under the process budget (#192 f68bcf88): a base's dictionary borrows against its own cache budget, so a busy
/// base B on the same manager never makes base A repay. A's index files refill from cold while A is within its budget
/// and B's caches hold more than a whole base's budget: A's dictionary keeps every borrowed byte.
#[test]
fn a_busy_base_does_not_recall_another_bases_borrowed_dictionary() {
    use crate::memory_manager::{MemoryManager, Pool};
    let dir = std::env::temp_dir().join(format!("rdf-two-base-recall-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir(&dir).unwrap();
    let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
    for name in ["a", "b"] {
        // Long distinct literals: a dictionary larger than the index rows that use it.
        let triples: Vec<Triple> = (0..3000).map(|i| Triple::new(iri(&format!("{name}{i}")), iri("p"), Literal::new_simple_literal(format!("{name} value {i} {}", "x".repeat(60))))).collect();
        let src = crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples(triples)));
        crate::external_build::from_dataset_keeping(&dir.join(name), &src, REQUIRED_ORDERS).unwrap();
    }
    let unlimited = 1usize << 40;
    let (dictionary, indexes) = {
        let probe = DiskSnapshot::open_in(&dir.join("a"), "MANIFEST", MemoryManager::new(unlimited), unlimited).unwrap();
        touch_everything(&probe);
        (probe.dictionary_cache_bytes(), probe.block_budget.0.used() as usize)
    };
    // Room for all of A with a quarter to spare, though its dictionary's three of nine shares hold less than it.
    let cache_bytes = (dictionary + indexes) * 5 / 4;
    let share = cache_bytes * 3 / crate::disk_index::DEFAULT_SHARES;
    assert!(share < dictionary, "the dictionary must need to borrow: {dictionary} bytes, share {share}");
    let memory = MemoryManager::new(unlimited);
    let a = DiskSnapshot::open_in(&dir.join("a"), "MANIFEST", std::sync::Arc::clone(&memory), cache_bytes).unwrap();
    touch_everything(&a);
    let borrowed = a.dictionary_cache_bytes();
    assert!(borrowed > share, "A's dictionary borrowed beyond its share: {borrowed} of {share}");
    let b = DiskSnapshot::open_in(&dir.join("b"), "MANIFEST", std::sync::Arc::clone(&memory), cache_bytes).unwrap();
    touch_everything(&b);
    assert!(memory.used(Pool::Cache) > cache_bytes, "B's caches put the process pool past one base's budget");
    for index in a.indexes.iter().flatten() { index.clear_cache().unwrap(); }
    for perm in Perm::ALL { for batch in a.scan(perm, &[]) { batch.unwrap(); } }
    assert!(a.block_budget.0.used() > 0, "A's index files inserted again");
    assert_eq!(a.dictionary_cache_bytes(), borrowed, "B's caches do not make A's dictionary repay");
    drop((a, b));
    assert_eq!(memory.used(Pool::Cache), 0);
    fs::remove_dir_all(&dir).unwrap();
}
/// `--cache-mb` bounds one serving base's caches (#192): with a cache budget smaller than what a base would cache,
/// each base stays within it; while a compaction swaps bases the old and the new one together stay within twice it
/// and within the process limit; and once the old base drops the pool is back within one budget.
#[test]
fn a_swap_holds_at_most_two_cache_budgets_and_one_after() {
    use crate::memory_manager::{MemoryManager, Pool};
    let dir = std::env::temp_dir().join(format!("rdf-swap-cap-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir(&dir).unwrap();
    let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
    for name in ["old", "new"] {
        let triples: Vec<Triple> = (0..4000).map(|i| Triple::new(iri(&format!("s{i}")), iri(&format!("p{}", i % 5)), Literal::new_simple_literal(format!("{name} {i} {}", "y".repeat(40))))).collect();
        let src = crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples(triples)));
        crate::external_build::from_dataset_keeping(&dir.join(name), &src, REQUIRED_ORDERS).unwrap();
    }
    let unlimited = 1usize << 40;
    let whole = {
        let probe = DiskSnapshot::open_in(&dir.join("old"), "MANIFEST", MemoryManager::new(unlimited), unlimited).unwrap();
        touch_everything(&probe);
        probe.memory().used(Pool::Cache)
    };
    // Half of what a base would cache, so both caches must evict; a little slack for the index files' bounded
    // overshoot (a block per concurrent miss) and whole-block eviction.
    let cache_bytes = whole / 2;
    let slack = cache_bytes / 50 + (64 << 10);
    let memory = MemoryManager::new(unlimited);
    let old = DiskSnapshot::open_in(&dir.join("old"), "MANIFEST", std::sync::Arc::clone(&memory), cache_bytes).unwrap();
    touch_everything(&old);
    assert!(memory.used(Pool::Cache) <= cache_bytes + slack, "one base: {} of {cache_bytes}", memory.used(Pool::Cache));
    let new = DiskSnapshot::open_in(&dir.join("new"), "MANIFEST", std::sync::Arc::clone(&memory), cache_bytes).unwrap();
    touch_everything(&new);
    touch_everything(&old);
    let both = memory.used(Pool::Cache);
    assert!(both > cache_bytes, "the swap holds both bases' caches: {both}");
    assert!(both <= 2 * (cache_bytes + slack), "two bases: {both} of 2 x {cache_bytes}");
    assert!(memory.total() <= memory.limit());
    drop(old);
    assert!(memory.used(Pool::Cache) <= cache_bytes + slack, "after the old base drops: {} of {cache_bytes}", memory.used(Pool::Cache));
    drop(new);
    assert_eq!(memory.used(Pool::Cache), 0);
    fs::remove_dir_all(&dir).unwrap();
}
/// #228: while an old reader still holds the old base after a compaction swap, misses in the new base keep the
/// charged total within the process limit. The old base caches all it can first, so the new base's inserts fit only
/// if they take room from the old base's caches. Twice: scans that resolve every term (both caches fill), and scans
/// of the index files alone (no dictionary to give room back); each with a cache budget equal to the limit and with
/// one far above it, which the base caps at the limit (above it, the index files' floors alone passed the limit).
/// The charge is read after every batch and every resolved term (one thread, so each read is settled: no insert is
/// in flight), and the highest read must stay within the limit, with no slack.
#[test]
fn misses_in_a_new_base_stay_within_the_limit_while_the_old_base_is_held() {
    use crate::memory_manager::{MemoryManager, Pool};
    let dir = std::env::temp_dir().join(format!("rdf-swap-limit-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir(&dir).unwrap();
    let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
    for name in ["old", "new"] {
        let triples: Vec<Triple> = (0..4000).map(|i| Triple::new(iri(&format!("s{i}")), iri(&format!("p{}", i % 5)), Literal::new_simple_literal(format!("{name} {i} {}", "y".repeat(40))))).collect();
        let src = crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples(triples)));
        crate::external_build::from_dataset_keeping(&dir.join(name), &src, REQUIRED_ORDERS).unwrap();
    }
    // Stored orders only: a derived order sorts in the resident pool, which recalls from the caches by design.
    let touch = |snap: &DiskSnapshot, resolve: bool, step: &mut dyn FnMut()| for (slot, &perm) in Perm::ALL.iter().enumerate() {
        if REQUIRED_ORDERS & (1 << slot) == 0 { continue }
        for batch in snap.scan(perm, &[]) {
            let batch = batch.unwrap();
            step();
            if resolve { for col in &batch.cols { for &id in col.iter() { snap.resolve(id).unwrap(); step(); } } }
        }
    };
    let unlimited = 1usize << 40;
    for (resolve, above) in [(true, false), (false, false), (true, true), (false, true)] {
        let (whole, startup) = {
            let shared = MemoryManager::new(unlimited);
            let probe = DiskSnapshot::open_in(&dir.join("old"), "MANIFEST", std::sync::Arc::clone(&shared), unlimited).unwrap();
            // What both opens charge together on one budget (each base's directories and spill pool, one shared I/O
            // headroom): the startup minimum of the two bases held at once, before any cache.
            let second = DiskSnapshot::open_in(&dir.join("new"), "MANIFEST", std::sync::Arc::clone(&shared), unlimited).unwrap();
            let startup = shared.total() - shared.used(Pool::Cache);
            drop(second);
            touch(&probe, resolve, &mut || {});
            (probe.memory().used(Pool::Cache), startup)
        };
        // The four-order default layout (two orders derived, so each base holds a spill pool): both bases' startup
        // minimum plus a little above what the old base caches, so it fills its caches and still fits.
        let memory = MemoryManager::new(startup + whole + whole / 50 + (64 << 10));
        let limit = memory.limit();
        let budget = if above { unlimited } else { limit };
        let mut peak = 0;
        let old = DiskSnapshot::open_in(&dir.join("old"), "MANIFEST", std::sync::Arc::clone(&memory), budget).unwrap();
        touch(&old, resolve, &mut || peak = peak.max(memory.total()));
        let held = memory.total();
        let new = DiskSnapshot::open_in(&dir.join("new"), "MANIFEST", std::sync::Arc::clone(&memory), budget).unwrap();
        touch(&new, resolve, &mut || peak = peak.max(memory.total()));
        // Multi-cursor seeks across many blocks with the pool full (q9-shaped: three cursors on one thread): no hang,
        // within the limit, a block read within the I/O headroom never kept by a cursor.
        {
            use crate::model::TermId;
            let rows: Vec<[TermId; 3]> = new.scan(Perm::Spo, &[]).flat_map(|b| {
                let b = b.unwrap();
                (0..b.len()).map(|i| [b.cols[0][i], b.cols[1][i], b.cols[2][i]]).collect::<Vec<_>>()
            }).collect();
            let (mut spo, mut pso, mut osp) = (new.probe(Perm::Spo), new.probe(Perm::Pso), new.probe(Perm::Osp));
            for r in rows.iter().step_by(7) {
                assert!(spo.count(&[r[0]]).unwrap() >= 1);
                assert!(pso.count(&[r[1], r[0]]).unwrap() >= 1);
                assert!(osp.count(&[r[2]]).unwrap() >= 1);
                peak = peak.max(memory.total());
            }
        }
        let total = memory.total();
        eprintln!("#228 resolve={resolve} above={above}: fixed charges {startup}, cache allowance {}, cache of the old base alone {whole}",
            limit - startup);
        eprintln!("#228 resolve={resolve} above={above}: reading threads effective {}, reserved headroom slots {}, spill slots {} (old {} bytes, new {} bytes)",
            crate::reading_threads(), new.block_budget.0.headroom_slots(), new.spill_min_reserved() / crate::derived_order::SPILL_SORT_FLOOR,
            old.spill_min_reserved(), new.spill_min_reserved());
        eprintln!("#228 resolve={resolve} above={above}: limit {limit}, old base settled {held}, peak {peak}, final {total} (old index {}, new index {})",
            old.block_budget.0.used(), new.block_budget.0.used());
        assert!(peak <= limit && held <= limit && total <= limit, "resolve={resolve} above={above}: peak {peak}, old base {held}, final {total} of limit {limit}");
        let headroom = new.block_budget.0.headroom_uses();
        eprintln!("#228 resolve={resolve} above={above}: I/O headroom uses {headroom:?}, largest decoded-rows bound shortfall {}",
            crate::lazy_dictionary::BOUND_SHORTFALL_MAX.load(std::sync::atomic::Ordering::Relaxed));
        drop((old, new));
        assert_eq!(memory.used(Pool::Cache), 0);
    }
    fs::remove_dir_all(&dir).unwrap();
}


/// #243: with every byte the limit has left taken by an operator and nothing cached, index misses read within the
/// thread's index slot through the real probe entry (three cursors on one thread), answer exactly as an unpressured
/// base does, and never pass the limit.
#[test]
fn a_full_pool_reads_within_the_headroom_and_answers_exactly() {
    use crate::memory_manager::{MemoryManager, Policy, Pool};
    use crate::model::TermId;
    let dir = std::env::temp_dir().join(format!("rdf-full-pool-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir(&dir).unwrap();
    let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
    let triples: Vec<Triple> = (0..20_000).map(|i| Triple::new(iri(&format!("s{}", i % 3000)), iri(&format!("p{}", i % 7)), iri(&format!("o{}", i % 1500)))).collect();
    let src = crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples(triples)));
    crate::external_build::from_dataset_keeping(&dir.join("b"), &src, REQUIRED_ORDERS).unwrap();
    let reference = DiskSnapshot::open_with_memory(dir.join("b"), MemoryManager::new(1 << 30)).unwrap();
    let rows: Vec<[TermId; 3]> = reference.scan(Perm::Spo, &[]).flat_map(|b| {
        let b = b.unwrap();
        (0..b.len()).map(|i| [b.cols[0][i], b.cols[1][i], b.cols[2][i]]).collect::<Vec<_>>()
    }).collect();
    let counts = |snap: &DiskSnapshot, peak: &mut usize, memory: Option<&MemoryManager>| -> Vec<u64> {
        let (mut spo, mut pso, mut osp) = (snap.probe(Perm::Spo), snap.probe(Perm::Pso), snap.probe(Perm::Osp));
        let mut out = Vec::new();
        for r in rows.iter().step_by(11) {
            out.push(spo.count(&[r[0]]).unwrap());
            out.push(pso.count(&[r[1], r[0]]).unwrap());
            out.push(osp.count(&[r[2]]).unwrap());
            if let Some(m) = memory { *peak = (*peak).max(m.total()); }
        }
        out
    };
    let want = counts(&reference, &mut 0, None);
    drop(reference);
    let memory = MemoryManager::with_policy(64 << 20, Policy::IndexRecallOff, 0);
    let snap = DiskSnapshot::open_with_memory(dir.join("b"), std::sync::Arc::clone(&memory)).unwrap();
    // The baseline after open: the open's own context probe used the dictionary slot; only query-time uses count.
    let before = snap.block_budget.0.headroom_uses().0;
    let squeeze = memory.reserve(Pool::Operator, memory.free()).unwrap();
    assert_eq!(memory.free(), 0, "every byte the limit has left is taken");
    let mut peak = 0;
    let got = counts(&snap, &mut peak, Some(&memory));
    assert_eq!(got, want, "answers match the unpressured base");
    assert!(snap.block_budget.0.headroom_uses().0 > before, "query-time misses read within the index slot");
    assert!(peak <= memory.limit(), "peak {peak} within the limit {}", memory.limit());
    drop((squeeze, snap));
    assert_eq!(memory.total(), 0);
    fs::remove_dir_all(&dir).unwrap();
}

/// #243: a compressed literal block whose term is far larger than a thread's I/O headroom slot is read under a
/// reservation, not the slot, and comes back intact; small blocks and the I/O headroom stay inside the limit.
#[test]
fn a_long_literal_reads_under_a_reservation_within_the_limit() {
    use crate::memory_manager::{MemoryManager, Pool};
    use triplelight_rdf::Term;
    let dir = std::env::temp_dir().join(format!("rdf-long-literal-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir(&dir).unwrap();
    let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
    let long = "z".repeat(4 << 20); // 4 MiB: compresses to a small frame that unpacks past any slot
    let mut triples: Vec<Triple> = (0..2000).map(|i| Triple::new(iri(&format!("s{i}")), iri("p"), Literal::new_simple_literal(format!("v{i} {}", "y".repeat(40))))).collect();
    triples.push(Triple::new(iri("long"), iri("p"), Literal::new_simple_literal(long.clone())));
    let src = crate::store::Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples(triples)));
    crate::external_build::from_dataset_keeping(&dir.join("b"), &src, REQUIRED_ORDERS).unwrap();
    let memory = MemoryManager::new(64 << 20);
    let snap = DiskSnapshot::open_in(&dir.join("b"), "MANIFEST", std::sync::Arc::clone(&memory), 64 << 20).unwrap();
    let headroom = snap.block_budget.0.headroom_bytes();
    assert!(headroom > 0 && headroom <= memory.used(Pool::Pipeline), "the I/O headroom is charged at open");
    assert!(headroom / crate::disk_index::reading_threads() < long.len(), "the long literal passes one slot");
    let long_id = snap.lookup(&Term::Literal(Literal::new_simple_literal(long.clone()))).unwrap().expect("stored");
    match snap.resolve(long_id).unwrap() {
        Term::Literal(l) => assert!(l.value() == long, "delivered intact"),
        other => panic!("not the literal: {other:?}"),
    }
    // Every block decoded so far, compressed ones included, weighed no more than what was held for it before decoding.
    assert_eq!(crate::lazy_dictionary::BOUND_SHORTFALL_MAX.load(std::sync::atomic::Ordering::Relaxed), 0, "decoded rows within their bound");
    assert!(memory.total() <= memory.limit(), "within the limit: {} of {}", memory.total(), memory.limit());
    // Squeezed by an operator after the cache filled: everything stays within the limit.
    let small_id = snap.lookup(&Term::Literal(Literal::new_simple_literal(format!("v7 {}", "y".repeat(40))))).unwrap().expect("stored");
    snap.resolve(small_id).unwrap();
    let squeeze = memory.reserve(Pool::Operator, memory.free() + memory.used(Pool::Cache) / 2);
    assert!(memory.total() <= memory.limit(), "squeezed within the limit: {} of {}", memory.total(), memory.limit());
    drop(squeeze);
    drop(snap);
    assert_eq!(memory.used(Pool::Cache), 0);
    assert_eq!(memory.total(), 0, "nothing stays charged once the base is gone");
    fs::remove_dir_all(&dir).unwrap();
}

/// #177 (Kaiming 6b69023a, Jianlin d7b22f80, Andy 5764526f): a sealed build writes `RDFSNAP9` with `dictionary.seal`;
/// the base opens and verifies; it refuses to open with the seal missing, of another verifier version, or copied from
/// a base with the identical dictionary; a dictionary block changed after sealing fails on read (verify); and a
/// compaction of the sealed base publishes a sealed base that keeps the order set.
#[test]
fn a_sealed_base_opens_only_with_its_own_seal() {
    use crate::base_format::seal_file;
    use crate::model::Change;
    use crate::store::{Overlay, Store};
    use sha2::{Digest, Sha256};
    seal_file::seal_on_this_thread(true);
    set_stats_producer_on_this_thread(Some(Box::new(|snap: &DiskSnapshot| Ok(format!("rows={}", snap.count(Perm::Spo, &[])?).into_bytes()))));
    let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
    let lit = |s: &str| Literal::new_simple_literal(s);
    let dir = std::env::temp_dir().join(format!("rdf-sealed-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir(&dir).unwrap();
    // Two bases over the same terms, so the same dictionary, but different triples (so different cores).
    let terms = |flip: bool| -> Vec<Triple> {
        (0..400).map(|i| if flip { Triple::new(iri(&format!("s{}", 399 - i)), iri("p"), lit(&format!("value {i:04}"))) }
                         else { Triple::new(iri(&format!("s{i}")), iri("p"), lit(&format!("value {i:04}"))) }).collect()
    };
    for (name, flip) in [("a", false), ("b", true)] {
        let src = Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples(terms(flip))));
        crate::external_build::from_dataset_keeping(&dir.join(name), &src, REQUIRED_ORDERS).unwrap();
        assert_eq!(&fs::read(dir.join(name).join("MANIFEST")).unwrap()[..8], b"RDFSNAP9", "{name}");
    }
    assert_eq!(fs::read(dir.join("a/dictionary.unified")).unwrap(), fs::read(dir.join("b/dictionary.unified")).unwrap(), "same dictionary");
    assert_ne!(fs::read(dir.join("a/dictionary.seal")).unwrap(), fs::read(dir.join("b/dictionary.seal")).unwrap(), "seals bind the base");
    let base = DiskSnapshot::open(dir.join("a")).unwrap();
    base.verify().unwrap();
    // The producer ran on the staged base: a sealed base carries its statistics exactly as an unsealed one does.
    assert!(dir.join("a").join(STATS_FILE).exists() && !dir.join("a").join(STAGED_MANIFEST).exists());
    assert_eq!(base.persisted_stats().map(|s| s.payload().to_vec()), Some(b"rows=400".to_vec()));
    // On the published bytes: RDFSNAP9, a present statistics trailer, and the seal trailer (length and SHA-256 of
    // `dictionary.seal`) as the manifest's last 40 bytes.
    let manifest = fs::read(dir.join("a/MANIFEST")).unwrap();
    let seal = fs::read(dir.join("a/dictionary.seal")).unwrap();
    assert_eq!(&manifest[..8], b"RDFSNAP9");
    assert_eq!(&manifest[manifest.len() - 40..manifest.len() - 32], &(seal.len() as u64).to_le_bytes());
    assert_eq!(&manifest[manifest.len() - 32..], Sha256::digest(&seal).as_slice());
    assert_eq!(manifest[manifest.len() - 40 - 41], 1, "statistics trailer present");
    drop(base);
    // A copy of `a` with `edit` applied to it must fail to open, with `why` in the error.
    let copy = |label: &str| -> std::path::PathBuf {
        let to = dir.join(format!("a-{label}"));
        fs::create_dir(&to).unwrap();
        for e in fs::read_dir(dir.join("a")).unwrap() { let e = e.unwrap(); fs::copy(e.path(), to.join(e.file_name())).unwrap(); }
        to
    };
    // The manifest's last 40 bytes are the seal trailer: the seal file's length and SHA-256.
    let retrail = |d: &std::path::Path, seal: &[u8]| {
        let mut m = fs::read(d.join("MANIFEST")).unwrap();
        let at = m.len() - 40;
        m[at..at + 8].copy_from_slice(&(seal.len() as u64).to_le_bytes());
        m[at + 8..].copy_from_slice(&Sha256::digest(seal));
        fs::write(d.join("MANIFEST"), m).unwrap();
        fs::write(d.join("dictionary.seal"), seal).unwrap();
    };
    let missing = copy("missing");
    fs::remove_file(missing.join("dictionary.seal")).unwrap();
    assert!(DiskSnapshot::open(&missing).is_err(), "missing seal");
    let version = copy("version");
    let mut seal = fs::read(version.join("dictionary.seal")).unwrap();
    seal[8..12].copy_from_slice(&2u32.to_le_bytes());
    retrail(&version, &seal);
    let e = DiskSnapshot::open(&version).err().expect("another verifier version").to_string();
    assert!(e.contains("verifier version"), "{e}");
    let copied = copy("copied");
    retrail(&copied, &fs::read(dir.join("b/dictionary.seal")).unwrap());
    let e = DiskSnapshot::open(&copied).err().expect("a seal copied from another base").to_string();
    assert!(e.contains("not this base's dictionary"), "{e}");
    let tampered = copy("tampered");
    let mut seal = fs::read(tampered.join("dictionary.seal")).unwrap();
    seal[16] ^= 1;
    fs::write(tampered.join("dictionary.seal"), &seal).unwrap();
    assert!(DiskSnapshot::open(&tampered).is_err(), "a seal that does not match the manifest trailer");
    let changed = copy("changed");
    let mut dictionary = fs::read(changed.join("dictionary.unified")).unwrap();
    dictionary[12] ^= 1;
    fs::write(changed.join("dictionary.unified"), dictionary).unwrap();
    let opened = DiskSnapshot::open(&changed).unwrap();
    assert!(opened.verify().is_err(), "a block changed after sealing fails its checksum on read");
    drop(opened);
    // Compaction publishes a sealed base with the same order set.
    let store_dir = dir.join("store");
    fs::create_dir(&store_dir).unwrap();
    fs::rename(dir.join("a"), store_dir.join("base-0")).unwrap();
    fs::write(store_dir.join("CURRENT"), "base-0\n").unwrap();
    let store = Store::open_with(&store_dir, None, Box::new(DiskBase { workers: 1 })).unwrap();
    store.commit(&[(Change::Insert, Triple::new(iri("x"), iri("p"), lit("late")))]).unwrap();
    store.compact().unwrap();
    assert_eq!(&fs::read(store_dir.join("base-1/MANIFEST")).unwrap()[..8], b"RDFSNAP9");
    assert_eq!(kept_orders(&store_dir.join("base-1")).unwrap(), REQUIRED_ORDERS);
    DiskSnapshot::open(store_dir.join("base-1")).unwrap().verify().unwrap();
    drop(store);
    seal_file::seal_on_this_thread(false);
    set_stats_producer_on_this_thread(None);
    fs::remove_dir_all(&dir).unwrap();
}
