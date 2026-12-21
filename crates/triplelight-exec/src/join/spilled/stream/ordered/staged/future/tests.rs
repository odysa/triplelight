use super::super::super::super::{reader_fixed, reader_window};
use super::{Future, Layout, SpillGrowth, minimum_reader, packed};
use crate::MemoryBudget;

#[test]
fn reader_threshold_is_exact_at_both_clamps_and_every_remainder() {
    for width in 0..=65536 {
        let f = minimum_reader(width);
        let fits = |free: u128| free >= reader_fixed(width) + reader_window(free as u64) as u128;
        assert!(fits(f));
        assert!(!fits(f - 1));
    }
}

#[test]
fn ordinal_floor_matches_explicit_lanes_and_all_seven_boundaries() {
    let mut total = 0;
    for n in 0u64..=8193 {
        for width in [1, 3, 12] {
            assert_eq!(
                packed::ordinal_minimum(n, width),
                total * (width as u128 + 1)
            );
        }
        total += (64 - (n << 3).leading_zeros()).div_ceil(8).max(1) as u128;
    }
    for k in 1..8 {
        let n = 1u64 << (8 * k - 3);
        let floor = |n| packed::ordinal_minimum(n, 3);
        assert_eq!(floor(n) - floor(n - 1), 4 * k as u128);
        assert_eq!(floor(n + 1) - floor(n), 4 * (k + 1) as u128);
    }
    assert!(packed::ordinal_minimum(u64::MAX, usize::MAX) > u64::MAX as u128);
    #[cfg(target_pointer_width = "64")]
    assert_eq!(packed::ordinal_minimum(u64::MAX, usize::MAX), u128::MAX);
}

#[test]
fn last_pair_reaches_every_single_move_bound() {
    for width in [1, 2, 3, 11, 128] {
        let layout = Layout::new(width);
        for start in 0u128..=20 {
            for goal in start + 1..=96 {
                let exact = layout.peak(start, goal);
                for room in [exact - 1, exact] {
                    let reachable = if room == exact { goal } else { goal - 1 };
                    let mut n = start;
                    while n < reachable {
                        let j = Future::Last.target(&layout, n, room, None);
                        assert!(n < j && j <= reachable);
                        assert!(layout.peak(n, j) <= room);
                        // For a 64-bit layout and at least one ID,
                        // even the final jump uses fewer than eight
                        // times as many slots as the required length.
                        assert!(j < 8 * (n + 1));
                        n = j;
                    }
                    let j = Future::Last.target(&layout, n, room, None);
                    assert_eq!(j, n + 1);
                    assert!(layout.peak(n, j) > room);
                }
            }
        }
    }
}

#[test]
fn file_counts_protect_both_extremes_and_ignore_empty_pairs() {
    let budget = MemoryBudget::new(64089)
        .with_accounting()
        .with_certified_spill_growth(true)
        .with_packed_join_index();
    let _metadata = budget.try_charge(40).unwrap();
    let layout = Layout::new(3);
    let choose = |counts: &[u64]| {
        let next = Future::plan(&budget, 0, 3, counts.iter().map(|&n| (n, None)));
        next.target(&layout, 257, 38086, Some(7294))
    };
    assert_eq!(choose(&[0, 0]), 528);
    assert_eq!(choose(&[412]), 528);
    assert_eq!(choose(&[468]), 514);
    assert_eq!(choose(&[185]), 514);
    assert_eq!(choose(&[412, 445, 0, 397]), 526);
    assert_eq!(choose(&[397, 445, 0, 412]), 526);
    assert_eq!(choose(&[412, 445, 0, 185]), 514);
    assert_eq!(choose(&[0, u64::MAX]), 514);
    assert_eq!(budget.report().unwrap().refusals, 0);
    assert_eq!(budget.used(), 40);
}

#[test]
fn certifying_only_the_final_pair_never_evaluates_the_rest_of_the_iterator() {
    let budget = MemoryBudget::new(65536)
        .with_certified_spill_growth(false)
        .with_staged_spill_growth();
    assert_eq!(budget.spill_growth(), SpillGrowth::Terminal);
    let counts = [(0, None), (1, None)]
        .into_iter()
        .chain(std::iter::from_fn(|| panic!("other pair inspected")));
    assert!(matches!(Future::plan(&budget, 0, 3, counts), Future::Keep));
    let budget = MemoryBudget::new(65536);
    let counts = std::iter::from_fn(|| panic!("legacy policy inspected future files"));
    assert!(matches!(Future::plan(&budget, 0, 3, counts), Future::Keep));
}

#[test]
fn exact_costs_and_count_only_fallbacks_bound_the_same_remaining_files() {
    let budget = MemoryBudget::new(64089)
        .with_spill_length_growth(false)
        .with_packed_join_index();
    let _metadata = budget.try_charge(40).unwrap();
    let layout = Layout::new(3);
    let choose = |files: &[(u64, Option<u64>)]| {
        let plan = Future::plan(&budget, 0, 3, files.iter().copied());
        plan.target(&layout, 257, 38086, Some(7294))
    };
    assert_eq!(choose(&[(256, None)]), 514);
    assert_eq!(choose(&[(256, Some(8192))]), 528);
    assert_eq!(choose(&[(256, Some(3616))]), 514);
    assert_eq!(choose(&[(256, Some(8192)), (445, None)]), 526);
    assert_eq!(choose(&[(445, None), (256, Some(8192))]), 526);
    assert_eq!(choose(&[(412, Some(13184)), (256, None)]), 514);
}
