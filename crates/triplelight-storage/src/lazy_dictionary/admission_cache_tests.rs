use super::*;
fn rows() -> Arc<Vec<(TermId, Term)>> { Arc::new(Vec::new()) }

#[test]
fn budget_is_never_exceeded_and_full_shards_admit_about_one_in_four() {
    let mut c = Cache::new(3);
    for i in 0..10 { c.insert((7, i), &rows(), 10, 100).unwrap(); }
    assert_eq!((c.used, c.keys.len()), (100, 10), "a shard with room admits every miss");
    let mut admitted = 0;
    for i in 10..4010 {
        let before = c.entries.contains_key(&(7, i));
        assert!(!before);
        c.insert((7, i), &rows(), 10, 100).unwrap();
        admitted += u32::from(c.entries.contains_key(&(7, i)));
        assert!(c.used <= 100 && c.keys.len() == c.entries.len());
        for (pos, key) in c.keys.iter().enumerate() { assert_eq!(c.entries[key].pos, pos) }
    }
    assert!((850..=1150).contains(&admitted), "admitted {admitted} of 4000, expected about 1000");
    assert_eq!(c.insert((7, 99_999), &rows(), 101, 100).unwrap(), 0, "a block larger than the shard is never cached");
}

#[test]
fn a_second_miss_on_a_rejected_block_is_admitted_and_one_shot_passes_stay_at_one_in_four() {
    let mut c = Cache::new(5);
    for i in 0..10 { c.insert((7, i), &rows(), 10, 100).unwrap(); }
    // A repeated set of 40 blocks into a full shard: every block is resident after its second miss at the latest.
    for _ in 0..2 { for i in 100..140 { c.insert((7, i), &rows(), 10, 100).unwrap(); } }
    let resident = (100..140).filter(|i| c.entries.contains_key(&(7, *i))).count();
    assert!(resident >= 10 - 1, "the shard holds 10 blocks and they are now the repeated ones: {resident}");
    // Single misses on fresh keys are still admitted about one time in four.
    let mut admitted = 0;
    for i in 1000..5000 { c.insert((7, i), &rows(), 10, 100).unwrap(); admitted += u32::from(c.entries.contains_key(&(7, i))); }
    assert!((850..=1150).contains(&admitted), "admitted {admitted} of 4000");
    assert!(c.ghost.len() <= GHOST_MIN.max(c.keys.len() * GHOST_PER_RESIDENT));
    assert!(c.ghost_order.len() <= 4 * GHOST_MIN, "ghost queue stays bounded: {}", c.ghost_order.len());
    c.clear();
    assert!(c.ghost.is_empty() && c.ghost_order.is_empty());
}

#[test]
fn a_referenced_block_survives_an_eviction_sample_sweep() {
    let mut c = Cache::new(0);
    for i in 0..8 { c.insert((7, i), &rows(), 10, 80).unwrap(); }
    assert!(c.get((7, 0)).is_some());
    // Every resident except block 0 is unreferenced, so one eviction never picks block 0 unless all eight
    // samples land on it, in which case its bit is cleared and it is the fallback victim.
    let mut survived = 0;
    for trial in 0..200 {
        let mut d = Cache::new(trial);
        for i in 0..8 { d.insert((7, i), &rows(), 10, 80).unwrap(); }
        d.get((7, 0));
        d.used -= d.evict_one().unwrap();
        survived += u32::from(d.entries.contains_key(&(7, 0)));
    }
    assert!(survived >= 199, "referenced block evicted in {} of 200 sweeps", 200 - survived);
}

#[test]
fn a_pool_release_counts_its_evictions_without_tracing() {
    let mut c = Cache::new(5);
    for i in 0..10 { c.insert((6, i), &rows(), 10, 100).unwrap(); }
    let before = crate::disk_index::io_totals()[crate::disk_index::IO_EVICTIONS];
    // What `Evictable::release` and `repay` do for each shard when the pool takes cache back.
    assert_eq!(c.release(35), 40);
    let after = crate::disk_index::io_totals()[crate::disk_index::IO_EVICTIONS];
    assert!(after - before >= 4, "four 10-byte blocks evicted, counted with tracing off");
}

/// Every resident block held by a reader (here all entries share one `Arc`, as a caller holding the rows can make
/// them): nothing can be evicted, so a new block is not placed, nothing is evicted and the budget holds.
#[test]
fn a_shard_whose_blocks_are_all_held_refuses_admission_cleanly() {
    let mut c = Cache::new(5);
    // A reader holds every resident block's rows (its own clones of the cached Arcs).
    let held: Vec<_> = (0..10).map(|_| rows()).collect();
    for (i, r) in held.iter().enumerate() { c.place((7, i), r, 10, 100).unwrap(); }
    assert_eq!(c.used, 100);
    let before = c.keys.len();
    assert_eq!(c.place((7, 500), &rows(), 10, 100).unwrap(), 0, "nothing evicted");
    assert!(!c.entries.contains_key(&(7, 500)), "the new block is not placed");
    assert_eq!((c.used, c.keys.len()), (100, before), "the budget holds and the residents stay");
    assert_eq!(c.release(50), 0, "a pool release frees nothing held");
    drop(held);
    assert_eq!(c.release(50), 50, "once the reader drops them they go");
}

/// Every resident entry aliasing one `Arc` (a caller that places the same rows under many keys): all stay held as
/// long as the alias does, so a new block is refused cleanly, nothing is evicted and the budget holds.
#[test]
fn entries_aliasing_one_arc_refuse_admission_cleanly() {
    let mut c = Cache::new(5);
    let shared = rows();
    for i in 0..10 { c.place((7, i), &shared, 10, 100).unwrap(); }
    drop(shared);
    assert_eq!(c.place((7, 500), &rows(), 10, 100).unwrap(), 0, "nothing evicted");
    assert!(!c.entries.contains_key(&(7, 500)) && c.used == 100, "refused, and the budget holds");
    assert_eq!(c.release(50), 0, "a pool release frees nothing that is held");
}

#[test]
fn clear_resets_contents_and_the_generator() {
    let mut c = Cache::new(5);
    for i in 0..50 { c.insert((6, i), &rows(), 10, 100).unwrap(); }
    let first: Vec<_> = (0..20).map(|_| c.next()).collect();
    c.clear();
    assert!(c.entries.is_empty() && c.keys.is_empty() && c.used == 0);
    let again: Vec<_> = (0..20).map(|_| c.next()).collect();
    assert_ne!(first, again, "the generator advanced before the first sample");
    c.clear();
    let mut fresh = Cache::new(5);
    assert_eq!((0..20).map(|_| c.next()).collect::<Vec<_>>(), (0..20).map(|_| fresh.next()).collect::<Vec<_>>());
}
