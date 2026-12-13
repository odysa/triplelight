use super::*;
#[test]
fn fallible_stream_propagates_errors_and_rejects_wrong_count() {
    let row = [TermId(1), TermId(2), TermId(3)];
    let input = vec![Ok(row), Err(io::Error::other("source failed"))];
    let err = write_index_stream(Vec::new(), 2, input.into_iter()).unwrap_err();
    assert!(err.to_string().contains("source failed"));
    assert!(write_index_stream(Vec::new(), 2, [Ok(row)].into_iter()).is_err());
}
#[test]
fn block_boundaries_cache_and_late_short_read() {
    let path = std::env::temp_dir().join(format!("rdf-cache-{}", std::process::id()));
    let rows: Vec<_> = (1..=700)
        .map(|i| [TermId(i), TermId(1), TermId(2)])
        .collect();
    let mut bytes = Vec::new();
    write_index(&mut bytes, rows.clone().into_iter()).unwrap();
    std::fs::write(&path, &bytes).unwrap();
    let index = DiskIndex::<3>::open(&path).unwrap();
    for n in [1, 255, 256, 257, 512, 513, 700, 701] {
        let start = (n - 1).min(700);
        assert_eq!(
            index.range(&[TermId(n)]).unwrap(),
            start..(start + u64::from(n <= 700))
        );
    }
    // Cached blocks remain usable by design; a miss after external truncation reports an error.
    drop(index);
    std::fs::write(&path, &bytes).unwrap();
    let index = DiskIndex::<3>::open(&path).unwrap();
    let (offset, len) = index.block_span(2).unwrap();
    let cut = offset as usize + len / 2;
    std::fs::write(&path, &bytes[..cut]).unwrap();
    assert!(index.get(699).is_err());
    std::fs::remove_file(path).unwrap();
}
/// #162: `directory_bytes` is the resident block directory, one `BlockMeta` per block, and grows with the file.
#[test]
fn directory_bytes_count_one_entry_per_block() {
    let path = std::env::temp_dir().join(format!("rdf-dir-bytes-{}", std::process::id()));
    for rows in [1u64, 256, 257, 5_000] {
        let data: Vec<[TermId; 3]> = (1..=rows).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
        let mut bytes = Vec::new();
        write_index(&mut bytes, data.into_iter()).unwrap();
        std::fs::write(&path, &bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        assert_eq!(index.dir.len() as u64, rows.div_ceil(BLOCK_ROWS));
        if matches!(index.dir, Directory::Flat(_)) {
            assert!(index.directory_bytes() >= index.dir.len() * std::mem::size_of::<BlockMeta<3>>(), "{rows} rows");
        }
    }
    std::fs::remove_file(path).unwrap();
}
#[test]
fn first_keys_match_a_scan_across_block_boundaries_and_check_corruption() {
    let path = std::env::temp_dir().join(format!("rdf-first-keys-{}", std::process::id()));
    // Runs of 1..=300 rows per key, so keys span block boundaries (256 rows) in every way: a key ending a block,
    // starting the next, and one covering whole blocks.
    let rows: Vec<[TermId; 3]> = (1..=200u64)
        .flat_map(|k| (1..=(k * 37) % 301 + 1).map(move |j| [TermId(k * 3), TermId(1), TermId(j)]))
        .collect();
    let mut bytes = Vec::new();
    write_index(&mut bytes, rows.clone().into_iter()).unwrap();
    std::fs::write(&path, &bytes).unwrap();
    let index = DiskIndex::<3>::open(&path).unwrap();
    assert!(index.dir.len() > 64, "enough blocks to split across threads");
    let mut expected: Vec<TermId> = rows.iter().map(|r| r[0]).collect();
    expected.dedup();
    assert_eq!(index.first_keys().unwrap(), expected);
    // Every block is verified, as by a scan.
    drop(index);
    let mut bad = bytes.clone();
    let index = DiskIndex::<3>::open(&path).unwrap();
    let at = index.block_span(70).unwrap().0 as usize + 3;
    bad[at] ^= 0xff;
    std::fs::write(&path, &bad).unwrap();
    assert!(index.first_keys().is_err());
    std::fs::remove_file(path).unwrap();
}
#[test]
fn uncached_stats_blocks_do_not_pollute_cache_and_check_corruption() {
    let path = std::env::temp_dir().join(format!("rdf-stats-uncached-{}", std::process::id()));
    let rows: Vec<_> = (1..=700).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
    let mut bytes = Vec::new();
    write_index(&mut bytes, rows.clone().into_iter()).unwrap();
    std::fs::write(&path, &bytes).unwrap();
    let index = DiskIndex::<3>::open(&path).unwrap();
    assert_eq!(index.block_slice_uncached(256, 512).unwrap(), rows[256..512]);
    assert_eq!(index.cache.used(), 0);
    let mut bad = bytes;
    bad[index.block_span(1).unwrap().0 as usize + 3] ^= 0xff;
    std::fs::write(&path, bad).unwrap();
    assert!(index.block_slice_uncached(256, 512).is_err());
    std::fs::remove_file(path).unwrap();
}
/// Two index files in one shared budget: the one being read grows past half the budget (its old fixed share)
/// by taking the idle file's cold blocks, the idle one keeps its floor, and the total stays within the budget.
#[test]
fn a_shared_budget_gives_a_hot_file_the_idle_files_room_down_to_its_floor() {
    let dir = std::env::temp_dir().join(format!("rdf-shared-budget-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let rows: Vec<[TermId; 3]> = (1..=40 * BLOCK_ROWS).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
    let block = BlockCache::<3>::BLOCK_BYTES;
    // room for 20 blocks in all; each file's old share would be 10, its floor is 4
    let budget = SharedBlockBudget::new(20 * block);
    let open = |name: &str| {
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows.clone().into_iter()).unwrap();
        std::fs::write(dir.join(name), &bytes).unwrap();
        DiskIndex::<3>::open_in_budget(dir.join(name), 2, &budget, 4 * block).unwrap()
    };
    let (hot, idle) = (open("hot"), open("idle"));
    budget.seal();
    // the idle file is read once, end to end, on another thread (whose block memo, which holds blocks it read,
    // ends with it): it fills its half, and nothing holds its blocks afterwards
    std::thread::scope(|t| { t.spawn(|| for i in 0..10 { idle.get(i * BLOCK_ROWS).unwrap(); }); });
    // the hot file reads 16 blocks over and over (more than its old share of 10)
    for _ in 0..4 { for i in 0..16 { hot.block_shared(i).unwrap(); } }
    let (h, d) = (hot.cache.used() / block, idle.cache.used() / block);
    assert!(h >= 15, "the hot file grew past its old share: {h} blocks (idle {d})");
    assert!(d >= 4, "the idle file kept its floor: {d} blocks");
    assert!(h + d <= 20 + 1, "the budget holds: {h} + {d}");
    // clearing a file returns its bytes to the budget
    hot.clear_cache().unwrap();
    assert_eq!(budget.used(), idle.cache.used());
    std::fs::remove_dir_all(&dir).unwrap();
}
/// A hot file above its floor evicts mostly its own blocks, but a file below its floor still gets its floor back
/// from it: the budget stays shared (#144).
#[test]
fn a_file_below_its_floor_takes_room_from_a_hot_file_that_evicts_locally() {
    let dir = std::env::temp_dir().join(format!("rdf-shared-floor-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let rows: Vec<[TermId; 3]> = (1..=40 * BLOCK_ROWS).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
    let block = BlockCache::<3>::BLOCK_BYTES;
    let budget = SharedBlockBudget::new(20 * block);
    let open = |name: &str| {
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows.clone().into_iter()).unwrap();
        std::fs::write(dir.join(name), &bytes).unwrap();
        DiskIndex::<3>::open_in_budget(dir.join(name), 2, &budget, 4 * block).unwrap()
    };
    let (hot, late) = (open("hot"), open("late"));
    budget.seal();
    // the hot file fills the whole budget and churns over 40 blocks
    for _ in 0..3 { for i in 0..40 { hot.block_shared(i).unwrap(); } }
    assert!(late.cache.used() == 0 && hot.cache.used() >= 19 * block);
    // the late file reads 6 blocks twice: below its floor it takes room from the hot file every miss
    for _ in 0..2 { for i in 0..6 { late.block_shared(i).unwrap(); } }
    let (h, l) = (hot.cache.used() / block, late.cache.used() / block);
    assert!(l >= 4, "the late file reached its floor: {l} blocks (hot {h})");
    assert!(h + l <= 20 + 1, "the budget holds: {h} + {l}");
    std::fs::remove_dir_all(&dir).unwrap();
}
/// A searchable file in a shared budget, as a base opens it: `n` blocks of 256 rows.
fn searchable_in_budget(dir: &Path, name: &str, n: u64, budget: &Arc<SharedBlockBudget>, floor: u64) -> DiskIndex<3> {
    let rows: Vec<[TermId; 3]> = (1..=n * BLOCK_ROWS).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
    let mut bytes = Vec::new();
    write_index_format(&mut bytes, rows.len() as u64, rows.into_iter().map(Ok), Format::Searchable, None).unwrap();
    std::fs::write(dir.join(name), &bytes).unwrap();
    DiskIndex::<3>::open_in_budget(dir.join(name), 2, budget, floor).unwrap()
}
/// Views v2 (#192): a file opened after `seal` joins the base's budget as a late member. The global hand takes room
/// from it like from a base file, and dropping it gives back every byte, to the budget, its D count and the memory
/// manager; a base file dropped with its manager still alive gives its bytes back too.
#[test]
fn a_late_member_shares_the_budget_and_gives_its_bytes_back_when_dropped() {
    let dir = std::env::temp_dir().join(format!("rdf-late-member-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let block = BlockCache::<3>::BLOCK_BYTES;
    let memory = crate::memory_manager::MemoryManager::new((1024 * block) as usize);
    // Searchable files cache each block encoded (E, far below `block`), plus a decoded copy (D, `block`) on a miss
    // while D is under its share of the budget (10%). So the same 48 blocks charge more in a roomy budget, which
    // keeps D for all of them, than in a small one, which keeps it for few: a block's E and D charges are the same
    // in both, only how many D copies are kept differs.
    let encoded_bytes = |capacity: u64, name: &str| {
        let budget = SharedBlockBudget::in_memory(capacity, Arc::clone(&memory));
        let index = searchable_in_budget(&dir, name, 48, &budget, 0);
        budget.seal();
        for b in 0..48 { index.block_shared(b).unwrap(); }
        assert_eq!(budget.used(), index.cache.used(), "no other member, no eviction");
        assert!(budget.decoded_fits(0) && budget.decoded_level().0.is_multiple_of(block), "D within its share, whole blocks");
        let (used, decoded) = (index.cache.used(), budget.decoded_level().0);
        drop(index);
        (used - decoded, decoded)
    };
    let (roomy, roomy_d) = encoded_bytes(1024 * block, "roomy");
    assert_eq!(roomy_d, 48 * block, "a roomy budget keeps D for every block");
    let (snug, snug_d) = encoded_bytes(roomy + 2 * block, "snug");
    assert!(snug_d < roomy_d, "a small budget keeps fewer D copies: {snug_d}");
    assert_eq!(snug, roomy, "and charges the same E bytes for the same blocks");
    // Half the base's E bytes: the base alone overfills the budget (and keeps no D copy, its share is below a block).
    let cap = roomy / 2;
    assert!(cap / 100 * decoded_share_percent() < block);
    let budget = SharedBlockBudget::in_memory(cap, Arc::clone(&memory));
    let base = searchable_in_budget(&dir, "spo", 48, &budget, 0);
    budget.seal();
    for b in 0..48 { base.block_shared(b).unwrap(); }
    let base_used = base.cache.used();
    assert!(base_used > 0 && budget.used() + block >= cap && budget.used() <= cap + block, "the base fills the budget: {} of {cap}", budget.used());
    let view = searchable_in_budget(&dir, "view", 48, &budget, 0);
    assert_eq!(budget.late_count.load(Ordering::Relaxed), 1, "joined after seal");
    for b in 0..48 { assert_eq!(view.block_shared(b).unwrap()[0][0], TermId(b * BLOCK_ROWS + 1)); }
    assert!(view.cache.used() > 0, "the view caches blocks");
    assert!(base.cache.used() < base_used, "room for the view came from the base through the global hand");
    assert!(budget.used() <= cap + 2 * block, "one budget for both: {} of {cap}", budget.used());
    let (budget_before, memory_before, decoded_before) = (budget.used(), memory.used(crate::memory_manager::Pool::Cache), budget.decoded_level().0);
    let (view_used, view_decoded) = (view.cache.used(), (0..48).filter(|&b| view.cache.holds_decoded(b)).count() as u64 * block);
    drop(view);
    assert_eq!(budget.used(), budget_before - view_used, "the budget gets the view's bytes back");
    assert_eq!(memory.used(crate::memory_manager::Pool::Cache), memory_before - view_used as usize, "so does the memory manager");
    assert_eq!(budget.decoded_level().0, decoded_before - view_decoded, "and the D count");
    // A dropped member is pruned on the next join, and the hand skips it until then.
    let again = searchable_in_budget(&dir, "view2", 4, &budget, 0);
    assert_eq!(budget.late_count.load(Ordering::Relaxed), 1);
    drop(again);
    drop(base);
    assert_eq!((budget.used(), memory.used(crate::memory_manager::Pool::Cache)), (0, 0), "nothing stays charged");
    std::fs::remove_dir_all(&dir).unwrap();
}
/// D on miss (#144 report): while D is under its cap, a miss keeps the rows it decoded as D too, so the block's
/// next hits decode nothing. Once D is full, a miss caches E only, as below.
#[test]
fn a_miss_keeps_its_decoded_rows_while_d_has_room() {
    let dir = std::env::temp_dir().join(format!("rdf-d-on-miss-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let budget = SharedBlockBudget::new(64 * BlockCache::<3>::BLOCK_BYTES);
    let index = searchable_in_budget(&dir, "spo", 48, &budget, 0);
    budget.seal();
    let first = index.block_shared(3).unwrap();
    assert!(index.cache.holds_decoded(3), "a miss with D room keeps the rows");
    assert_eq!(budget.decoded_level().0, BlockCache::<3>::BLOCK_BYTES);
    assert_eq!(*index.block_shared(3).unwrap(), *first, "a D hit, no decode");
    // Fill D to its cap: from then on misses are E only.
    for b in 0..48 { index.block_shared(b).unwrap(); }
    assert!(budget.decoded_level().0 <= budget.decoded_level().1, "D never passes its cap");
    let e_only = (0..48).filter(|&b| index.cache.cache_holds(b) && !index.cache.holds_decoded(b)).count();
    assert!(e_only > 0, "misses past the cap are cached E only");
    index.clear_cache().unwrap();
    assert_eq!((budget.used(), budget.decoded_level().0), (0, 0), "a clear returns both tiers");
    std::fs::remove_dir_all(&dir).unwrap();
}
/// #187: `block_span` gives each block's contiguous byte range (and `None` past the end); `is_cached` is a peek
/// that never counts as a hit: any number of peeks between a miss and the first hit leave promotion at the second.
#[test]
fn read_ahead_peeks_neither_touch_nor_promote_and_spans_are_contiguous() {
    let dir = std::env::temp_dir().join(format!("rdf-peek-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let budget = SharedBlockBudget::new(64 * BlockCache::<3>::BLOCK_BYTES);
    let index = searchable_in_budget(&dir, "spo", 48, &budget, 0);
    budget.seal();
    let n = index.dir.len() as u64;
    for b in 0..n - 1 {
        let (o, l) = index.block_span(b).unwrap();
        assert_eq!(o + l as u64, index.block_span(b + 1).unwrap().0, "block {b} ends where {} starts", b + 1);
    }
    assert_eq!(index.block_span(n), None);
    assert_eq!(index.block_span(u64::MAX), None);
    let mut b = 0;
    while budget.decoded_level().0 + BlockCache::<3>::BLOCK_BYTES <= budget.decoded_level().1 { index.block_shared(b).unwrap(); b += 1; }
    let id = b;
    assert!(!index.is_cached(id));
    index.block_shared(id).unwrap();
    assert!(index.cache.cache_holds(id) && !index.cache.holds_decoded(id), "E only after the miss");
    for _ in 0..5 { assert!(index.is_cached(id)) }
    index.block_shared(id).unwrap();
    assert!(!index.cache.holds_decoded(id), "peeks did not count as the first hit");
    index.block_shared(id).unwrap();
    assert!(index.cache.holds_decoded(id), "the second real hit still promotes");
    let _ = std::fs::remove_dir_all(&dir);
}
/// #187: a block this thread memoized stays readable from memory after the shared cache drops it: `is_cached`
/// says no, `is_cached_here` says yes on this thread and no on another; `clear_cache` ends it.
#[test]
fn is_cached_here_sees_this_threads_memo_after_eviction() {
    let dir = std::env::temp_dir().join(format!("rdf-peek-memo-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let budget = SharedBlockBudget::new(64 * BlockCache::<3>::BLOCK_BYTES);
    let index = searchable_in_budget(&dir, "spo", 48, &budget, 0);
    budget.seal();
    index.block_ref(5).unwrap();
    assert!(index.is_cached(5) && index.is_cached_here(5));
    index.cache.shard(5).write().unwrap().entries.remove(&5);   // as a CLOCK eviction would
    assert!(!index.is_cached(5), "gone from the shared cache");
    assert!(index.is_cached_here(5), "still in this thread's memo");
    std::thread::scope(|s| s.spawn(|| assert!(!index.is_cached_here(5), "another thread has its own memo")).join().unwrap());
    index.clear_cache().unwrap();
    assert!(!index.is_cached_here(5), "clear_cache retires the memo");
    let _ = std::fs::remove_dir_all(&dir);
}
/// Two tiers (#144): once D is full, a miss caches the block encoded only; the first hit decodes it from memory
/// without promoting; the second keeps it decoded too (demoting D's oldest). The answers are the same at every step.
#[test]
fn a_searchable_block_is_cached_encoded_and_promoted_on_its_second_hit() {
    let dir = std::env::temp_dir().join(format!("rdf-two-tier-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let budget = SharedBlockBudget::new(64 * BlockCache::<3>::BLOCK_BYTES);
    let index = searchable_in_budget(&dir, "spo", 48, &budget, 0);
    budget.seal();
    assert!(index.cache.encoded, "a searchable file in a shared budget has two tiers");
    // Fill D first (D on miss), so the next miss goes to E.
    let mut b = 0;
    while budget.decoded_level().0 + BlockCache::<3>::BLOCK_BYTES <= budget.decoded_level().1 { index.block_shared(b).unwrap(); b += 1; }
    let id = b;
    let before = index.cache.used();
    let first = index.block_shared(id).unwrap();
    assert!(index.cache.cache_holds(id) && !index.cache.holds_decoded(id), "a miss past D's cap caches E only");
    let encoded_bytes = index.cache.used() - before;
    assert!(encoded_bytes < BlockCache::<3>::BLOCK_BYTES, "an E entry costs less than a decoded block: {encoded_bytes}");
    assert_eq!(*index.block_shared(id).unwrap(), *first);
    assert!(!index.cache.holds_decoded(id), "the first hit decodes without promoting");
    assert_eq!(*index.block_shared(id).unwrap(), *first);
    assert!(index.cache.holds_decoded(id), "the second hit promotes");
    assert!(budget.decoded_level().0 <= budget.decoded_level().1 + BlockCache::<3>::BLOCK_BYTES);
    assert_eq!(*index.block_shared(id).unwrap(), *first, "a D hit");
    index.clear_cache().unwrap();
    assert_eq!((budget.used(), budget.decoded_level().0), (0, 0), "a clear returns both tiers");
    std::fs::remove_dir_all(&dir).unwrap();
}
/// The reader paths search an E block in place (#143/#144): `get`, `range`, `seek_value` and a cursor give the
/// same answers on encoded blocks as on decoded rows, for every prefix length and for keys on, between and past
/// rows, and an E hit stays encoded (no decode, no promotion) until its second touch.
#[test]
fn seeks_on_encoded_blocks_answer_as_decoded_blocks_do() {
    // Runs of equal subjects and predicates (the run-table layout) and spread objects (frame of reference).
    let mut rows: Vec<[TermId; 3]> = (0..40 * BLOCK_ROWS).map(|i| [TermId(1 + i / 7), TermId(1 + (i * 13) % 5), TermId(1 + (i * 7919) % 100_000)]).collect();
    rows.sort_unstable();
    rows.dedup();
    seeks_on_encoded_blocks_match(Format::Searchable, None, &rows, super::super::block_codec::v6::TAG_RUNS);
    // pso-shaped (dense subjects and objects inside each predicate): generation 7 writes delta blocks.
    let pso: Vec<[TermId; 3]> = (0..40 * BLOCK_ROWS).map(|i| [TermId(1 + i / 500), TermId(1000 + i / 2), TermId(5000 + i)]).collect();
    seeks_on_encoded_blocks_match(Format::Generation7, Some(crate::model::Perm::Pso), &pso, super::super::block_codec::v6::TAG_DELTA);
}
/// Range, count, seek and slice answers from a two-tier (encoded) file equal a decoded file's, for a file written
/// as `format` for `order` whose first block has layout `tag`.
fn seeks_on_encoded_blocks_match(format: Format, order: Option<crate::model::Perm>, rows: &[[TermId; 3]], tag: u8) {
    let dir = std::env::temp_dir().join(format!("rdf-view-seeks-{tag}-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let path = dir.join("spo");
    let mut bytes = Vec::new();
    write_index_format(&mut bytes, rows.len() as u64, rows.iter().copied().map(Ok), format, order).unwrap();
    assert_eq!(bytes[HEADER as usize], tag, "first block's layout");
    std::fs::write(&path, &bytes).unwrap();
    let budget = SharedBlockBudget::new(64 * BlockCache::<3>::BLOCK_BYTES);
    let enc = DiskIndex::<3>::open_in_budget(&path, 2, &budget, 0).unwrap();
    budget.seal();
    let plain = DiskIndex::<3>::open(&path).unwrap();
    assert!(enc.cache.encoded && !plain.cache.encoded);
    // One miss per block caches it encoded; a later lookup outside the memo is an E hit.
    let blocks = enc.dir.len() as u64;
    for b in 0..blocks { enc.block_shared(b).unwrap(); }
    // D on miss keeps the first blocks decoded until D's cap; pick one cached E only.
    let e = (0..blocks).find(|&b| enc.cache.cache_holds(b) && !enc.cache.holds_decoded(b)).expect("some block past D's cap");
    assert!(matches!(enc.block_ref(e).unwrap(), BlockRef::Encoded(_)), "an E hit is searched in place");
    assert!(!enc.cache.holds_decoded(e), "and is neither decoded nor promoted");
    let mut keys: Vec<Vec<TermId>> = vec![vec![], vec![TermId(1)], vec![TermId(u64::MAX)]];
    for r in rows.iter().step_by(37) {
        for k in 1..=3 {
            keys.push(r[..k].to_vec());
            let mut next = r[..k].to_vec();
            next[k - 1] = TermId(next[k - 1].0 + 1);
            keys.push(next);
        }
    }
    let (mut ce, mut cp) = (enc.cursor(), plain.cursor());
    for key in &keys {
        assert_eq!(enc.range(key).unwrap(), plain.range(key).unwrap(), "range {key:?}");
        assert_eq!(ce.count(key).unwrap(), cp.count(key).unwrap(), "cursor count {key:?}");
        if let Some((target, prefix)) = key.split_last() {
            for t in [Some(*target), target.0.checked_add(1).map(TermId)].into_iter().flatten() {
                assert_eq!(enc.seek_value(prefix, t).unwrap(), plain.seek_value(prefix, t).unwrap(), "seek {prefix:?} {t:?}");
                assert_eq!(ce.seek_value(prefix, t).unwrap(), cp.seek_value(prefix, t).unwrap(), "cursor seek {prefix:?} {t:?}");
            }
        }
    }
    for i in (0..rows.len() as u64).step_by(53) { assert_eq!(enc.get(i).unwrap(), plain.get(i).unwrap(), "get {i}") }
    assert_eq!(enc.block_slice(256, 300).unwrap(), rows[256..300], "a slice decodes");
    std::fs::remove_dir_all(&dir).unwrap();
}
/// The decoded tier stays near its share of the budget: promotions past it demote the shard's oldest decoded
/// blocks, which stay cached encoded, and the total stays within the budget.
#[test]
fn promotions_past_the_decoded_share_demote_and_keep_the_block_encoded() {
    let dir = std::env::temp_dir().join(format!("rdf-two-tier-cap-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let block = BlockCache::<3>::BLOCK_BYTES;
    let budget = SharedBlockBudget::new(320 * block);
    let cap = budget.decoded_level().1;
    let index = searchable_in_budget(&dir, "spo", 160, &budget, 0);
    budget.seal();
    let want: Vec<_> = (0..160).map(|i| index.read_block(i).unwrap()).collect();
    for _ in 0..3 { for i in 0..160 { assert_eq!(*index.block_shared(i).unwrap(), want[i as usize]); } }
    let decoded = budget.decoded_level().0;
    assert!(decoded <= cap + CACHE_SHARDS as u64 * block, "D {decoded} stays near its cap {cap}");
    assert!((0..160).all(|i| index.cache.cache_holds(i)), "every block stays cached, demoted ones encoded");
    assert!(budget.used() <= budget.capacity + block, "the budget holds: {} of {}", budget.used(), budget.capacity);
    std::fs::remove_dir_all(&dir).unwrap();
}
/// Two threads promoting one block at once charge its decoded rows once.
#[test]
fn concurrent_promotions_of_one_block_charge_it_once() {
    let dir = std::env::temp_dir().join(format!("rdf-two-tier-race-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let budget = SharedBlockBudget::new(64 * BlockCache::<3>::BLOCK_BYTES);
    let index = searchable_in_budget(&dir, "spo", 4, &budget, 0);
    budget.seal();
    index.block_shared(1).unwrap();
    index.block_shared(1).unwrap();
    let rows = Arc::new(index.read_block(1).unwrap());
    std::thread::scope(|s| { for _ in 0..8 { s.spawn(|| index.cache.promote(1, &rows).unwrap()); } });
    assert_eq!(budget.decoded_level().0, BlockCache::<3>::BLOCK_BYTES);
    std::fs::remove_dir_all(&dir).unwrap();
}
#[test]
fn clear_cache_invalidates_thread_memo() {
    // Warm a block on this thread, corrupt it on disk, clear caches: the next read must hit disk and fail.
    let path = std::env::temp_dir().join(format!("rdf-memo-{}", std::process::id()));
    let rows: Vec<_> = (1..=700).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
    let mut bytes = Vec::new();
    write_index(&mut bytes, rows.into_iter()).unwrap();
    std::fs::write(&path, &bytes).unwrap();
    let index = DiskIndex::<3>::open(&path).unwrap();
    assert!(index.get(300).is_ok());
    let mut bad = bytes.clone();
    let pos = index.block_span(1).unwrap().0 as usize + 3;
    bad[pos] ^= 0xff;
    std::fs::write(&path, &bad).unwrap();
    assert!(index.get(300).is_ok(), "memoized/cached read before invalidation");
    index.clear_cache().unwrap();
    assert!(index.get(300).is_err(), "corruption must be detected after clear_cache");
    std::fs::remove_file(path).unwrap();
}
#[test]
fn read_between_shard_clear_and_epoch_bump_leaves_no_usable_memo() {
    // The race window: a reader runs after the shards are emptied but before the epoch bump, while the file is
    // already corrupt. Whatever it gets, nothing it memoizes may survive the bump.
    let path = std::env::temp_dir().join(format!("rdf-memo-race-{}", std::process::id()));
    let rows: Vec<_> = (1..=700).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
    let mut bytes = Vec::new();
    write_index(&mut bytes, rows.into_iter()).unwrap();
    std::fs::write(&path, &bytes).unwrap();
    let index = DiskIndex::<3>::open(&path).unwrap();
    assert!(index.get(300).is_ok());
    let mut bad = bytes.clone();
    bad[index.block_span(1).unwrap().0 as usize + 3] ^= 0xff;
    std::fs::write(&path, &bad).unwrap();
    CLEAR_HOOK.with(|h| *h.borrow_mut() = Some(Box::new(|ix: &dyn std::any::Any| {
        let ix = ix.downcast_ref::<DiskIndex>().unwrap();
        let _ = ix.get(300); // old-epoch reader inside the window (may be served from its old memo)
        let _ = ix.get(301);
    })));
    index.clear_cache().unwrap();
    assert!(index.get(300).is_err(), "a block memoized inside the clear window must not survive the epoch bump");
    std::fs::remove_file(path).unwrap();
}
#[test]
fn clear_during_inflight_miss_does_not_repopulate_shard() {
    // A miss reads a block, then (before inserting) a clear_cache runs: the cleared shard must stay empty.
    let path = std::env::temp_dir().join(format!("rdf-miss-race-{}", std::process::id()));
    let rows: Vec<_> = (1..=700).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
    let mut bytes = Vec::new();
    write_index(&mut bytes, rows.into_iter()).unwrap();
    std::fs::write(&path, &bytes).unwrap();
    let index = DiskIndex::<3>::open(&path).unwrap();
    MISS_HOOK.with(|h| *h.borrow_mut() = Some(Box::new(|ix: &dyn std::any::Any| ix.downcast_ref::<DiskIndex>().unwrap().clear_cache().unwrap())));
    assert!(index.block_shared(1).is_ok());
    assert!(!index.cache.cache_holds(1), "pre-clear read must not repopulate the cleared shard");
    // Without a concurrent clear, a miss is cached as usual.
    assert!(index.block_shared(2).is_ok());
    assert!(index.cache.cache_holds(2));
    std::fs::remove_file(path).unwrap();
}
/// `RDFIDX03` files (no rotated columns) stay readable, and `RDFIDX04` stores mixed-tag columns in less space.
#[test]
fn older_and_current_formats_read_the_same_rows_and_mixed_tags_shrink() {
    // Objects mix IRIs (tag 1), literals (tag 3) and inline numbers (tag 0xf), as in an SPO order.
    let tag = |t: u64, rank: u64| TermId((t << 60) | rank);
    let rows: Vec<[TermId; 3]> = (0..2000u64)
        .map(|i| [tag(1, 10 + i / 6), tag(1, 3 + i % 6), tag([1, 3, 0xf][(i % 3) as usize], 1 + i * 37)])
        .collect();
    let (mut current, mut older) = (Vec::new(), Vec::new());
    write_index_format(&mut current, rows.len() as u64, rows.iter().copied().map(Ok), Format::Current, None).unwrap();
    write_index_format(&mut older, rows.len() as u64, rows.iter().copied().map(Ok), Format::Older, None).unwrap();
    assert_eq!(&current[..8], MAGIC_V5);
    assert_eq!(&older[..8], MAGIC_V3);
    let mut searchable = Vec::new();
    write_index_format(&mut searchable, rows.len() as u64, rows.iter().copied().map(Ok), Format::Searchable, None).unwrap();
    assert_eq!(&searchable[..8], MAGIC_V6);
    assert!(current.len() * 3 < older.len() * 2, "rotated object columns: {} against {} bytes", current.len(), older.len());
    for (name, bytes) in [("current", &current), ("older", &older), ("searchable", &searchable)] {
        let path = std::env::temp_dir().join(format!("rdf-index-format-{name}-{}", std::process::id()));
        std::fs::write(&path, bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        index.validate().unwrap();
        let got: Vec<[TermId; 3]> = (0..index.len()).map(|i| index.get(i).unwrap()).collect();
        assert_eq!(got, rows, "{name}");
        let r = index.range(&[rows[700][0]]).unwrap(); assert_eq!(r.end - r.start, 6, "{name}");
        std::fs::remove_file(&path).unwrap();
    }
}
/// Generation 7 (#177 L2 arms D and DE): an spo index is `RDFIDX07` and uses the dictionary layout where it is
/// smallest, pso, pos and osp the delta layout; an `RDFIDX06` file holds neither, and quads write
/// `RDFQIX04`. Every file reads back the same rows.
#[test]
fn generation7_puts_the_dictionary_layout_on_spo_and_delta_on_the_other_orders() {
    use crate::model::Perm;
    // spo-shaped: 16 rows per subject, four predicates, each predicate's objects narrow but far apart.
    let rows: Vec<[TermId; 3]> = (0..2000u64).map(|i| {
        let (s, j) = (10 + i / 16, i % 16);
        let p = 100 * (1 + j / 4);
        [TermId(s), TermId(p), TermId((p << 40) | (j % 4 + 1))]
    }).collect();
    let write = |format, order| {
        let mut out = Vec::new();
        write_index_format(&mut out, rows.len() as u64, rows.iter().copied().map(Ok), format, order).unwrap();
        out
    };
    // The first block starts right after the 24-byte header; its first byte is the layout tag.
    let first_tag = |bytes: &[u8]| bytes[HEADER as usize];
    let spo = write(Format::Generation7, Some(Perm::Spo));
    assert_eq!(&spo[..8], MAGIC_V7);
    assert_eq!(first_tag(&spo), super::super::block_codec::v6::TAG_DICT);
    let pos = write(Format::Generation7, Some(Perm::Pos));
    assert_eq!(&pos[..8], MAGIC_V7);
    assert_ne!(first_tag(&pos), super::super::block_codec::v6::TAG_DICT);
    let v6 = write(Format::Searchable, Some(Perm::Spo));
    assert_eq!(&v6[..8], MAGIC_V6);
    assert_ne!(first_tag(&v6), super::super::block_codec::v6::TAG_DICT);
    assert!(spo.len() < v6.len(), "dictionary blocks: {} against {} bytes", spo.len(), v6.len());
    for (name, bytes) in [("spo", &spo), ("pos", &pos), ("v6", &v6)] {
        let path = std::env::temp_dir().join(format!("rdf-index-gen7-{name}-{}", std::process::id()));
        std::fs::write(&path, bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        index.validate().unwrap();
        let got: Vec<[TermId; 3]> = (0..index.len()).map(|i| index.get(i).unwrap()).collect();
        assert_eq!(got, rows, "{name}");
        std::fs::remove_file(&path).unwrap();
    }
    // Dense inside each first value: delta is the smallest layout, and pso, pos and osp use it.
    let dense: Vec<[TermId; 3]> = (0..2000u64).map(|i| [TermId(1 + i / 500), TermId(1000 + i / 2), TermId(5000 + i)]).collect();
    let tag_of = |format, order| {
        let mut out = Vec::new();
        write_index_format(&mut out, dense.len() as u64, dense.iter().copied().map(Ok), format, Some(order)).unwrap();
        first_tag(&out)
    };
    let delta = super::super::block_codec::v6::TAG_DELTA;
    assert_eq!(tag_of(Format::Generation7, Perm::Pso), delta);
    assert_eq!(tag_of(Format::Generation7, Perm::Osp), delta);
    assert_eq!(tag_of(Format::Generation7, Perm::Pos), delta);
    assert_ne!(tag_of(Format::Generation7, Perm::Spo), delta);
    assert_ne!(tag_of(Format::Searchable, Perm::Pso), delta);
    let quads: Vec<[TermId; 4]> = rows.iter().map(|r| [TermId(1), r[0], r[1], r[2]]).collect();
    let mut out = Vec::new();
    write_index_format(&mut out, quads.len() as u64, quads.iter().copied().map(Ok), Format::Generation7, None).unwrap();
    assert_eq!(&out[..8], MAGIC_QUAD_V4);
}
/// Each readable format (`RDFIDX03`, `RDFIDX04` with SHA-256, `RDFIDX05` with CRC-32C, `RDFIDX06` searchable) reads
/// back the same rows, and
/// in each one a single flipped byte in a block is caught when that block is read (#143).
#[test]
fn every_format_reads_the_same_rows_and_rejects_a_flipped_block_byte() {
    let rows: Vec<[TermId; 3]> = (0..1500u64).map(|i| [TermId(1 + i / 5), TermId(2 + i % 5), TermId(7 + i * 3)]).collect();
    for (format, magic, entry) in [(Format::Older, MAGIC_V3, 24 + 40), (Format::ShaRotated, MAGIC_V4, 24 + 40), (Format::Current, MAGIC_V5, 24 + 12), (Format::Searchable, MAGIC_V6, 24 + 12), (Format::SearchableSha, MAGIC_V6_SHA, 24 + 40)] {
        let mut bytes = Vec::new();
        write_index_format(&mut bytes, rows.len() as u64, rows.iter().copied().map(Ok), format, None).unwrap();
        assert_eq!(&bytes[..8], magic, "{format:?}");
        let path = std::env::temp_dir().join(format!("rdf-index-flip-{format:?}-{}", std::process::id()));
        std::fs::write(&path, &bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        assert_eq!(index.dir.len(), rows.len().div_ceil(BLOCK_ROWS as usize), "{format:?}");
        // The directory sits before the 32-byte footer: one entry per block, of this format's size.
        let directory = bytes.len() - 32 - index.dir.len() * entry;
        assert_eq!(directory as u64, index.data_end, "{format:?} entry size");
        index.validate().unwrap();
        assert_eq!((0..index.len()).map(|i| index.get(i).unwrap()).collect::<Vec<_>>(), rows, "{format:?}");
        // Flip one byte in the middle of block 2's encoded bytes: reading that block fails, the others still read.
        let (offset, len) = index.block_span(2).unwrap();
        drop(index);
        let mut bad = bytes.clone();
        bad[(offset as usize) + len / 2] ^= 0x10;
        std::fs::write(&path, &bad).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        let err = index.get(2 * BLOCK_ROWS).unwrap_err();
        assert!(err.to_string().contains("checksum mismatch"), "{format:?}: {err}");
        assert_eq!(index.get(0).unwrap(), rows[0], "{format:?}: block 0 is intact");
        std::fs::remove_file(&path).unwrap();
    }
}
/// A cursor answers every count and seek as a sorted-row model does (and as the stateless `range`), for probe sequences
/// that mostly ascend (landing in the same block, galloping ahead across many blocks) and sometimes jump back.
#[test]
fn a_cursor_answers_like_the_stateless_searches() {
    let path = std::env::temp_dir().join(format!("rdf-index-cursor-{}", std::process::id()));
    // Three predicates, subjects with 0-4 objects each: groups straddle block boundaries.
    let mut rows: Vec<[TermId; 3]> = Vec::new();
    for p in 1..=3u64 {
        for s in 1..=900u64 {
            for o in 0..(s * p) % 5 { rows.push([TermId(p), TermId(s * 2), TermId(o + 1)]) }
        }
    }
    assert!(rows.len() > 20 * BLOCK_ROWS as usize, "spans many blocks: {}", rows.len());
    let mut bytes = Vec::new();
    write_index(&mut bytes, rows.clone().into_iter()).unwrap();
    std::fs::write(&path, &bytes).unwrap();
    let index = DiskIndex::<3>::open(&path).unwrap();
    let mut cursor = index.cursor();
    // An oracle independent of the block search: the sorted rows themselves.
    let model_count = |prefix: &[TermId]| rows.iter().filter(|r| r[..prefix.len()] == *prefix).count() as u64;
    let model_seek = |prefix: &[TermId], target: TermId| {
        rows.iter().filter(|r| r[..prefix.len()] == *prefix && r[prefix.len()] >= target).map(|r| r[prefix.len()]).min()
    };
    let mut state = 0x9e37_79b9_7f4a_7c15u64;
    let mut next = |m: u64| { state = state.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407); (state >> 33) % m };
    let (mut p, mut s) = (1u64, 0u64);
    for _ in 0..20_000 {
        match next(100) {
            0 => { p = 1 + next(3); s = next(1900) }      // jump anywhere, often backwards
            1..=4 => s += 50 + next(400),                    // far ahead: gallops over several blocks
            _ => s += next(4),                               // the next few subjects: usually the same block
        }
        if s > 1900 { p = p % 3 + 1; s = next(10) }
        let (pid, sid) = (TermId(p), TermId(s));
        for prefix in [vec![pid], vec![pid, sid], vec![pid, sid, TermId(1 + next(4))]] {
            let want = index.range(&prefix).unwrap();
            assert_eq!(want.end - want.start, model_count(&prefix), "stateless count {prefix:?}");
            assert_eq!(cursor.count(&prefix).unwrap(), want.end - want.start, "count {prefix:?}");
        }
        assert_eq!(cursor.seek_value(&[pid], sid).unwrap(), model_seek(&[pid], sid), "seek {p} {s}");
        let target = TermId(next(6));
        assert_eq!(cursor.seek_value(&[pid, sid], target).unwrap(), model_seek(&[pid, sid], target), "seek {p} {s} {target:?}");
    }
    std::fs::remove_file(&path).unwrap();
}

/// #236: a leapfrog restarts its walk under an unchanged prefix (each new parent value seeks the prefix's first value
/// again, behind where the cursor stands) and then climbs in small steps within a block. Those searches resume from the
/// anchor block of the last full search and from the row the previous search landed on; every answer must still equal
/// the sorted-row model, also when the restart lands rows or blocks behind, or the prefix changes in between. Run over
/// the flat directory and over paged ones of 1-, 3- and 4-entry leaves (a gallop from the anchor crosses leaves).
#[test]
fn a_cursor_restarting_under_one_prefix_answers_like_the_model() {
    let path = std::env::temp_dir().join(format!("rdf-index-restart-{}", std::process::id()));
    // One wide prefix (predicate 1: 3000 subjects, many blocks) and a narrow one (predicate 2: every 7th subject).
    let mut rows: Vec<[TermId; 3]> = Vec::new();
    for s in 1..=3000u64 { rows.push([TermId(1), TermId(s * 3), TermId(1 + s % 4)]) }
    for s in (1..=3000u64).step_by(7) { rows.push([TermId(2), TermId(s * 3), TermId(1)]) }
    let mut bytes = Vec::new();
    write_index(&mut bytes, rows.clone().into_iter()).unwrap();
    std::fs::write(&path, &bytes).unwrap();
    let model = |prefix: &[TermId], target: TermId| {
        rows.iter().filter(|r| r[..prefix.len()] == *prefix && r[prefix.len()] >= target).map(|r| r[prefix.len()]).min()
    };
    for (k, cap) in [(0, 0), (1, 2), (3, 2), (4, 0)] {
        let index = open_paged(&path, k, cap);
        let mut cursor = index.cursor();
        let mut state = 0x2545_f491_4f6c_dd1du64;
        let mut next = |m: u64| { state = state.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407); (state >> 33) % m };
        for _ in 0..400 {
            let p = TermId(1 + next(2));
            // A restart: back to the prefix's first value, then a climb of small and occasional larger steps.
            let mut t = TermId(next(3));
            for _ in 0..(5 + next(60)) {
                assert_eq!(cursor.seek_value(&[p], t).unwrap(), model(&[p], t), "leaf {k}: seek {p:?} {t:?}");
                t = TermId(t.0 + if next(10) == 0 { 300 + next(2000) } else { 1 + next(9) });
            }
            // Sometimes a deeper seek under a value of this prefix, as the next trie depth would do.
            if next(3) == 0 {
                let s = TermId(3 * (1 + next(3000)));
                let o = TermId(next(6));
                assert_eq!(cursor.seek_value(&[p, s], o).unwrap(), model(&[p, s], o), "leaf {k}: seek {p:?} {s:?} {o:?}");
            }
        }
    }
    std::fs::remove_file(&path).unwrap();
}
/// A graph-first quad index answers `range`, `seek_value`, `get` and block reads like a sorted row model, across
/// block boundaries, and each width refuses the other's files.
#[test]
fn quad_index_matches_a_row_model_and_widths_do_not_mix() {
    let path = std::env::temp_dir().join(format!("rdf-quad-index-{}", std::process::id()));
    let mut rows: Vec<[TermId; 4]> = Vec::new();
    for g in 1..=4u64 {
        for s in 1..=12u64 {
            for p in 1..=4u64 {
                for o in 1..=(1 + (g * s + p) % 5) { rows.push([TermId(g * 10), TermId(s), TermId(p), TermId(o * 7)]) }
            }
        }
    }
    assert!(rows.len() > 2 * BLOCK_ROWS as usize, "spans several blocks: {}", rows.len());
    let mut bytes = Vec::new();
    write_index(&mut bytes, rows.clone().into_iter()).unwrap();
    assert_eq!(&bytes[..8], MAGIC_QUAD_V3);
    std::fs::write(&path, &bytes).unwrap();
    let index = DiskIndex::<4>::open(&path).unwrap();
    index.validate().unwrap();
    assert_eq!(index.len(), rows.len() as u64);
    let mut prefixes: Vec<Vec<TermId>> = vec![vec![], vec![TermId(5)], vec![TermId(20), TermId(100)], vec![TermId(u64::MAX)]];
    for r in rows.iter().step_by(13) { for k in 1..=4 { prefixes.push(r[..k].to_vec()) } }
    for prefix in &prefixes {
        let want: Vec<usize> = (0..rows.len()).filter(|&i| rows[i][..prefix.len()] == prefix[..]).collect();
        let range = index.range(prefix).unwrap();
        match (want.first(), want.last()) {
            (Some(&a), Some(&b)) => assert_eq!(range, a as u64..b as u64 + 1, "{prefix:?}"),
            _ => assert!(range.is_empty(), "{prefix:?}"),
        }
        if prefix.len() < 4 {
            for target in [TermId(0), TermId(3), TermId(7), TermId(30), TermId(u64::MAX)] {
                let expect = want.iter().map(|&i| rows[i][prefix.len()]).filter(|&v| v >= target).min();
                assert_eq!(index.seek_value(prefix, target).unwrap(), expect, "{prefix:?} {target:?}");
            }
        }
    }
    for i in [0, 255, 256, rows.len() - 1] { assert_eq!(index.get(i as u64).unwrap(), rows[i]) }
    assert_eq!(index.block_slice(250, 260).unwrap(), rows[250..256]);
    assert!(index.range(&[TermId(1); 5]).is_err());
    // Widths do not mix: a quad file is not a triple index and vice versa.
    assert!(DiskIndex::<3>::open(&path).is_err());
    let triples: Vec<[TermId; 3]> = (1..=10).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
    let mut tbytes = Vec::new();
    write_index(&mut tbytes, triples.into_iter()).unwrap();
    std::fs::write(&path, &tbytes).unwrap();
    assert!(DiskIndex::<4>::open(&path).is_err());
    // Block corruption is detected on read.
    let mut bad = bytes.clone();
    bad[index.block_span(1).unwrap().0 as usize + 5] ^= 0xff;
    std::fs::write(&path, &bad).unwrap();
    let corrupt = DiskIndex::<4>::open(&path).unwrap();
    assert!(corrupt.validate().is_err());
    std::fs::remove_file(path).unwrap();
}
#[test]
fn range_and_corruption() {
    let rows = vec![
        [TermId(1), TermId(2), TermId(3)],
        [TermId(1), TermId(3), TermId(4)],
        [TermId(2), TermId(1), TermId(5)],
    ];
    let path = std::env::temp_dir().join(format!(
        "rdf-index-{}-{}",
        std::process::id(),
        std::thread::current().name().unwrap_or("test")
    ));
    let mut data = Vec::new();
    write_index_v2(&mut data, rows.clone().into_iter()).unwrap();
    std::fs::write(&path, &data).unwrap();
    let index = DiskIndex::<3>::open(&path).unwrap();
    index.validate().unwrap();
    assert_eq!(index.range(&[]).unwrap(), 0..3);
    assert_eq!(index.range(&[TermId(1)]).unwrap(), 0..2);
    assert_eq!(index.range(&[TermId(1), TermId(3)]).unwrap(), 1..2);
    assert_eq!(
        index.range(&[TermId(1), TermId(3), TermId(4)]).unwrap(),
        1..2
    );
    assert_eq!(index.range(&[TermId(3)]).unwrap(), 3..3);
    assert_eq!(index.get(1).unwrap(), rows[1]);
    assert!(index.range(&[TermId(1); 4]).is_err());
    drop(index);
    std::fs::write(&path, &data[..data.len() - 1]).unwrap();
    assert!(DiskIndex::<3>::open(&path).is_err());
    std::fs::remove_file(path).unwrap();
    assert!(write_index(Vec::new(), [rows[0], rows[0]].into_iter()).is_err());
}

/// #192: a batch of probe prefixes reads each distinct uncached block once, in parallel, and never more than half the
/// cache budget; the probes then answer exactly as without it.
#[test]
fn prefetch_reads_each_probe_block_once_within_half_the_budget() {
    let dir = std::env::temp_dir().join(format!("rdf-prefetch-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let rows: Vec<[TermId; 3]> = (1..=40 * BLOCK_ROWS).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
    let mut bytes = Vec::new();
    write_index(&mut bytes, rows.clone().into_iter()).unwrap();
    std::fs::write(dir.join("f"), &bytes).unwrap();
    let block = BlockCache::<3>::BLOCK_BYTES;
    let budget = SharedBlockBudget::new(20 * block);
    let index = DiskIndex::<3>::open_in_budget(dir.join("f"), 1, &budget, 0).unwrap();
    budget.seal();
    // Probes into 6 distinct blocks, two of them twice: 6 reads.
    let keys: Vec<[TermId; 1]> = [3u64, 5, 7, 9, 11, 13, 5, 9].iter().map(|b| [TermId(b * BLOCK_ROWS + 1)]).collect();
    let prefixes: Vec<&[TermId]> = keys.iter().map(|k| k.as_slice()).collect();
    assert_eq!(index.prefetch_prefixes(&prefixes, 4), 6);
    for k in &keys { assert!(index.is_cached(k[0].0.div_ceil(BLOCK_ROWS) - 1)); }
    // Already cached: nothing to read.
    assert_eq!(index.prefetch_prefixes(&prefixes, 4), 0);
    // A batch over 30 blocks reads at most half of the 20-block budget.
    let wide: Vec<[TermId; 1]> = (10..40u64).map(|b| [TermId(b * BLOCK_ROWS + 1)]).collect();
    let wide: Vec<&[TermId]> = wide.iter().map(|k| k.as_slice()).collect();
    assert!(index.prefetch_prefixes(&wide, 8) <= 10);
    // Answers are those of the file.
    for k in &keys { let r = index.range(&[k[0]]).unwrap(); assert_eq!(r.end - r.start, 1); }
    std::fs::remove_dir_all(&dir).unwrap();
}
/// A dropped base returns its index caches' bytes to the process's memory budget (L3): without this, every
/// reopen (a server reloading its base) left the old caches charged, and later caches evicted early.
#[test]
fn dropping_a_base_uncharges_its_block_caches() {
    let dir = std::env::temp_dir().join(format!("rdf-budget-drop-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let memory = crate::memory_manager::MemoryManager::new(1 << 30);
    let budget = SharedBlockBudget::in_memory(64 * BlockCache::<3>::BLOCK_BYTES, Arc::clone(&memory));
    let index = searchable_in_budget(&dir, "spo", 16, &budget, 0);
    budget.seal();
    for b in 0..16 { index.block_shared(b).unwrap(); }
    assert!(memory.total() > 0, "cached blocks are charged");
    drop(index);
    drop(budget);
    assert_eq!(memory.total(), 0, "nothing stays charged once the base is gone");
    std::fs::remove_dir_all(&dir).unwrap();
}
#[test]
fn io_totals_count_every_pread_without_tracing() {
    let path = std::env::temp_dir().join(format!("rdf-io-totals-{}", std::process::id()));
    std::fs::write(&path, vec![7u8; 10_000]).unwrap();
    let file = File::open(&path).unwrap();
    let before = io_totals();
    let mut buf = vec![0u8; 4096];
    read_exact_at(&file, &mut buf, 100).unwrap();
    let after = io_totals();
    // Other tests read in parallel, so the totals can only have grown by at least this read.
    assert!(after[IO_PREADS] > before[IO_PREADS]);
    assert!(after[IO_PREAD_BYTES] - before[IO_PREAD_BYTES] >= 4096);
    std::fs::remove_file(&path).unwrap();
}

/// #243: one I/O headroom slot per class per thread: while an index block read within it is live, a second index
/// read on the same thread is refused rather than sharing the slot, while a dictionary read still has its own; once
/// the first drops, the slot is free again; a lease dropped on another thread frees its owner's slot.
#[test]
fn a_thread_holds_one_headroom_slot_per_class_at_a_time() {
    let memory = crate::memory_manager::MemoryManager::new(64 << 20);
    let context = crate::term_block_codec::decompressor_bytes();
    let headroom = memory.read_headroom(2, [READ_SLOT_BYTES, 8192], context).unwrap();
    assert_eq!(memory.total(), 2 * (READ_SLOT_BYTES + 8192 + context), "charged inside the limit at once");
    let mut index = SlotLease::take(&headroom, SlotClass::Index, 1024).unwrap();
    assert!(index.grow(READ_SLOT_BYTES - 1024).is_ok(), "the index payload covers the widest index block read and decoded");
    assert!(index.grow(1).is_err(), "nothing past the payload");
    let refusals = SLOT_REFUSALS.load(Ordering::Relaxed);
    assert!(SlotLease::take(&headroom, SlotClass::Index, 16).is_err(), "a second index read on this thread is refused");
    assert_eq!(SLOT_REFUSALS.load(Ordering::Relaxed), refusals + 1, "and counted");
    let dictionary = SlotLease::take(&headroom, SlotClass::Dictionary, 8192).expect("the dictionary slot is its own");
    drop(index);
    let again = SlotLease::take(&headroom, SlotClass::Index, 16).expect("free once the first dropped");
    // Dropped on another thread: the owner's slot frees, not that thread's.
    std::thread::spawn(move || drop(again)).join().unwrap();
    let after = SlotLease::take(&headroom, SlotClass::Index, 16).expect("the owner's slot was freed by the remote drop");
    drop((after, dictionary));
    assert_eq!(headroom.uses().0, 4);
    drop(headroom);
    assert_eq!(memory.total(), 0, "released with the last holder");
}

/// #243: the headroom's slot count is fixed at open. With more threads reading than it reserved for (a read pool grown
/// after the open), the extra thread is refused a slot instead of reading from bytes nobody reserved, and is served
/// again once a slot frees.
#[test]
fn threads_beyond_the_reserved_count_are_refused_a_slot() {
    let memory = crate::memory_manager::MemoryManager::new(64 << 20);
    let headroom = memory.read_headroom(2, [READ_SLOT_BYTES, 8192], 0).unwrap();
    let (taken_tx, taken_rx) = std::sync::mpsc::channel();
    let (done_tx, done_rx) = std::sync::mpsc::channel::<()>();
    let done_rx = std::sync::Arc::new(std::sync::Mutex::new(done_rx));
    let holders: Vec<_> = (0..2).map(|_| {
        let (h, tx, rx) = (std::sync::Arc::clone(&headroom), taken_tx.clone(), std::sync::Arc::clone(&done_rx));
        std::thread::spawn(move || {
            let lease = SlotLease::take(&h, SlotClass::Index, 16).expect("one of the two reserved slots");
            tx.send(()).unwrap();
            let _ = rx.lock().unwrap().recv();
            drop(lease);
        })
    }).collect();
    taken_rx.recv().unwrap();
    taken_rx.recv().unwrap();
    let h = std::sync::Arc::clone(&headroom);
    assert!(std::thread::spawn(move || SlotLease::take(&h, SlotClass::Index, 16).is_err()).join().unwrap(),
        "a third reading thread is refused while both reserved slots are in use");
    for _ in 0..2 { done_tx.send(()).unwrap() }
    for t in holders { t.join().unwrap() }
    let h = std::sync::Arc::clone(&headroom);
    assert!(std::thread::spawn(move || SlotLease::take(&h, SlotClass::Index, 16).is_ok()).join().unwrap(), "served once a slot frees");
}

/// Opens `path` with a paged directory of `k` entries per leaf and a cache of `cap` leaves (0: the default), or flat
/// for `k == 0`, whatever the environment says.
fn open_paged(path: &Path, k: usize, cap: usize) -> DiskIndex<3> {
    paged_directory_on_this_thread(Some((k, cap)));
    let index = DiskIndex::<3>::open(path);
    paged_directory_on_this_thread(None);
    index.unwrap()
}
/// A paged directory (resident fences, leaves read on demand) answers every lookup as the flat one does, over CRC-32C
/// and SHA-256 files of several 4-entry leaves with a partial last one, through a 2-leaf cache: single rows, spans,
/// prefix ranges, first-column ranges, seeks, and cursors probing ahead, galloping and jumping back.
#[test]
fn a_paged_directory_answers_like_the_flat_one() {
    let path = std::env::temp_dir().join(format!("rdf-paged-dir-{}", std::process::id()));
    let mut rows: Vec<[TermId; 3]> = Vec::new();
    for p in 1..=3u64 {
        for s in 1..=900u64 {
            for o in 0..(s * p) % 5 { rows.push([TermId(p), TermId(s * 2), TermId(o + 1)]) }
        }
    }
    // A CRC-32C file, then a SHA-256 one, whose paged leaves carry the digests that the flat directory keeps in `sha`.
    for sha in [false, true] {
        let mut bytes = Vec::new();
        if sha {
            write_index_format(&mut bytes, rows.len() as u64, rows.iter().copied().map(Ok), Format::ShaRotated, None).unwrap();
        } else {
            write_index(&mut bytes, rows.clone().into_iter()).unwrap();
        }
        std::fs::write(&path, &bytes).unwrap();
        let (flat, paged) = (open_paged(&path, 0, 0), open_paged(&path, 4, 2));
        assert!(matches!(flat.dir, Directory::Flat(_)) && matches!(paged.dir, Directory::Paged(_)), "sha {sha}");
        assert!(paged.sha.is_empty() && flat.sha.is_empty() != sha, "sha {sha}");
        let n = flat.dir.len();
        assert!(n > 5 * 4 && n % 4 != 0, "several leaves, the last one partial: {n} blocks");
        assert_eq!(paged.dir.len(), n);
        for b in 0..n as u64 + 2 { assert_eq!(paged.block_span(b), flat.block_span(b), "span {b}") }
        assert_eq!(paged.block_span(u64::MAX), None);
        let last = flat.len() - 1;
        for i in (0..flat.len()).step_by(7).chain([0, 255, 256, 257, 4 * 256 - 1, 4 * 256, last]) {
            assert_eq!(paged.get(i).unwrap(), flat.get(i).unwrap(), "row {i}");
            assert_eq!(paged.get(i).unwrap(), rows[i as usize], "row {i}");
        }
        for p in 0..=4u64 {
            for s in (0..1810u64).step_by(3) {
                let (pid, sid) = (TermId(p), TermId(s));
                for prefix in [vec![pid], vec![pid, sid], vec![pid, sid, TermId(1 + s % 4)]] {
                    assert_eq!(paged.range(&prefix).unwrap(), flat.range(&prefix).unwrap(), "range {prefix:?}");
                }
                assert_eq!(paged.seek_value(&[pid], sid).unwrap(), flat.seek_value(&[pid], sid).unwrap(), "seek {p} {s}");
                let target = TermId(s % 6);
                assert_eq!(paged.seek_value(&[pid, sid], target).unwrap(), flat.seek_value(&[pid, sid], target).unwrap(), "seek {p} {s} {target:?}");
            }
        }
        for lo in 0..=4u64 {
            for hi in 0..=4u64 {
                assert_eq!(paged.range_between(TermId(lo), TermId(hi)).unwrap(), flat.range_between(TermId(lo), TermId(hi)).unwrap(), "{lo}..{hi}");
            }
        }
        let (mut fc, mut pc) = (flat.cursor(), paged.cursor());
        let mut state = 0x9e37_79b9_7f4a_7c15u64;
        let mut next = |m: u64| { state = state.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407); (state >> 33) % m };
        let (mut p, mut s) = (1u64, 0u64);
        for round in 0..20_000 {
            // The first quarter ascends only (the same block, or a gallop within or past a leaf); then jumps back too.
            match next(100) {
                0 if round > 5_000 => { p = 1 + next(3); s = next(1900) }
                0..=4 => s += 50 + next(400),
                _ => s += next(4),
            }
            if s > 1900 { p = p % 3 + 1; s = next(10) }
            let (pid, sid) = (TermId(p), TermId(s));
            for prefix in [vec![pid], vec![pid, sid], vec![pid, sid, TermId(1 + next(4))]] {
                assert_eq!(pc.count(&prefix).unwrap(), fc.count(&prefix).unwrap(), "count {prefix:?}");
            }
            assert_eq!(pc.seek_value(&[pid], sid).unwrap(), fc.seek_value(&[pid], sid).unwrap(), "seek {p} {s}");
            let target = TermId(next(6));
            assert_eq!(pc.seek_value(&[pid, sid], target).unwrap(), fc.seek_value(&[pid, sid], target).unwrap(), "seek {p} {s} {target:?}");
        }
        assert_eq!(paged.first_keys().unwrap(), flat.first_keys().unwrap());
        paged.validate().unwrap();
    }
    std::fs::remove_file(&path).unwrap();
}
/// A leaf is checked against the CRC-32C its fence took at open: a leaf changed on disk after open and read only then
/// is an error, never a wrong block. (Before open, the footer catches the change.)
#[test]
fn a_paged_directory_rejects_a_leaf_changed_after_open() {
    let path = std::env::temp_dir().join(format!("rdf-paged-leaf-crc-{}", std::process::id()));
    let rows: Vec<[TermId; 3]> = (1..=40 * BLOCK_ROWS).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
    let mut bytes = Vec::new();
    write_index(&mut bytes, rows.clone().into_iter()).unwrap();
    std::fs::write(&path, &bytes).unwrap();
    let index = open_paged(&path, 4, 1);
    assert!(matches!(index.dir, Directory::Paged(_)));
    // Opening reads no leaf; this reads leaf 0 only (block 0's entry). Leaf 5 holds blocks 20-23.
    assert_eq!(index.get(0).unwrap(), rows[0]);
    let entry = 24 + 4 + 8;
    let directory = bytes.len() - 32 - index.dir.len() * entry;
    assert_eq!(directory as u64, index.data_end);
    let mut bad = bytes.clone();
    bad[directory + 21 * entry + 2] ^= 0x01; // block 21's last row
    std::fs::write(&path, &bad).unwrap();
    let err = index.get(21 * BLOCK_ROWS).unwrap_err();
    assert!(err.to_string().contains("leaf checksum mismatch"), "{err}");
    assert!(index.range(&[TermId(21 * BLOCK_ROWS + 7)]).is_err(), "a search through the leaf fails too");
    assert_eq!(index.block_span(21), None, "read-ahead plans nothing there");
    assert_eq!(index.get(1).unwrap(), rows[1], "block 0 still reads");
    assert!(DiskIndex::<3>::open(&path).is_err(), "the footer refuses the changed directory at open");
    std::fs::remove_file(&path).unwrap();
}
/// A paged directory keeps its fences and a bounded leaf cache resident: far below the flat directory of a many-leaf
/// file, also after every block has been read; for SHA-256 formats also without the flat directory's digests. A
/// block corrupted on disk is still caught through the digest its leaf carries.
#[test]
fn a_paged_directory_keeps_far_less_resident() {
    let path = std::env::temp_dir().join(format!("rdf-paged-bytes-{}", std::process::id()));
    let rows: Vec<[TermId; 3]> = (1..=200 * BLOCK_ROWS).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
    let mut bytes = Vec::new();
    write_index(&mut bytes, rows.clone().into_iter()).unwrap();
    std::fs::write(&path, &bytes).unwrap();
    let (flat, paged) = (open_paged(&path, 0, 0), open_paged(&path, 16, 2));
    let full = flat.directory_bytes();
    assert!(full >= 200 * std::mem::size_of::<BlockMeta<3>>());
    let resident = paged.directory_bytes();
    assert!(resident * 3 < full, "fences + a two-leaf cache: {resident} of {full}");
    assert!(resident >= 2 * leaf_bytes::<3>(16, false), "the leaf cache counts at its capacity: {resident}");
    paged.validate().unwrap();
    for i in (0..paged.len()).step_by(97) { assert_eq!(paged.get(i).unwrap(), rows[i as usize]) }
    // Charged once at open and returned on drop, so it must not move as leaves are read and evicted.
    assert_eq!(paged.directory_bytes(), resident);
    let mut sha = Vec::new();
    write_index_format(&mut sha, rows.len() as u64, rows.iter().copied().map(Ok), Format::ShaRotated, None).unwrap();
    std::fs::write(&path, &sha).unwrap();
    let (flat, paged) = (open_paged(&path, 0, 0), open_paged(&path, 16, 2));
    assert!(matches!(flat.dir, Directory::Flat(_)) && matches!(paged.dir, Directory::Paged(_)));
    let full = flat.directory_bytes();
    assert!(full >= 200 * (std::mem::size_of::<BlockMeta<3>>() + 32), "entries + digests: {full}");
    assert!(paged.sha.is_empty(), "the digests leave memory");
    let resident = paged.directory_bytes();
    assert!(resident * 3 < full, "fences + a two-leaf cache: {resident} of {full}");
    assert!(resident >= 2 * leaf_bytes::<3>(16, true), "cached leaves count their digests: {resident}");
    paged.validate().unwrap();
    for i in (0..paged.len()).step_by(97) { assert_eq!(paged.get(i).unwrap(), rows[i as usize]) }
    assert_eq!(paged.directory_bytes(), resident);
    // Flip a byte inside block 37 on disk; a fresh open has neither the block nor its leaf cached.
    let (offset, len) = paged.block_span(37).unwrap();
    drop((flat, paged));
    let mut bad = sha.clone();
    bad[offset as usize + len / 2] ^= 0x10;
    std::fs::write(&path, &bad).unwrap();
    let paged = open_paged(&path, 16, 2);
    assert!(matches!(paged.dir, Directory::Paged(_)));
    let err = paged.get(37 * BLOCK_ROWS).unwrap_err();
    assert!(err.to_string().contains("index block checksum mismatch"), "{err}");
    assert_eq!(paged.get(36 * BLOCK_ROWS).unwrap(), rows[36 * BLOCK_ROWS as usize], "its neighbours still read");
    assert_eq!(paged.get(38 * BLOCK_ROWS).unwrap(), rows[38 * BLOCK_ROWS as usize]);
    std::fs::remove_file(&path).unwrap();
}
