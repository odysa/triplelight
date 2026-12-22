use super::*;
use std::collections::BTreeSet;

fn check(input: &[u64], policy: Policy) -> Cost {
    let reference = input.iter().copied().collect::<BTreeSet<_>>();
    let mut labels = input.to_vec();
    let cap = labels.capacity();
    let mut unordered = Ordering::Less;
    for pair in labels.windows(2) {
        unordered = unordered.max(pair[0].cmp(&pair[1]));
    }
    let cost = arrange(&mut labels, policy, unordered, 8 * cap, allocate);
    assert!(labels.into_iter().eq(reference), "{input:?}");
    assert_eq!(cost.labels, input.len());
    assert!(cost.sorted <= cost.labels);
    assert!(cost.bitmap_bytes <= 6 * input.len());
    assert_eq!(cost.peak_arrays, 8 * cap + CHUNK.max(cost.bitmap_bytes));
    cost
}

#[test]
fn exhaustive_small_inputs_match_the_independent_sorted_set() {
    let alphabet = [0, 63, 64, 1 << 59, u64::MAX];
    for n in 0..=6 {
        for mut word in 0..alphabet.len().pow(n) {
            let ids = (0..n)
                .map(|_| {
                    let x = alphabet[word % alphabet.len()];
                    word /= alphabet.len();
                    x
                })
                .collect::<Vec<_>>();
            for mode in [Policy::Sort, Policy::Ordered, Policy::Bitmap, Policy::Mixed] {
                check(&ids, mode);
            }
        }
    }
}

#[test]
fn tagged_interval_sizes_have_a_sharp_admission_threshold() {
    for (last, accepted) in [(191, true), (192, false)] {
        let cost = check(&[last, 2, 1, 0], Policy::Bitmap);
        assert_eq!(cost.requested_words, if accepted { 3 } else { 4 });
        assert_eq!(cost.selected_tags, u16::from(accepted));
        assert_eq!(cost.sorted, if accepted { 0 } else { 4 });
    }
    let top = u64::MAX;
    let ids = [top, top - 71, top - 1, 1 << 60, 0, 1, 1, 64, 71];
    let cost = check(&ids, Policy::Bitmap);
    assert_eq!(cost.selected_tags, 0x8003);
    assert_eq!(cost.sorted, 0);
    assert_eq!(cost.bitmap_bytes, 40);
    assert_eq!(cost.method, "bitmap");
}

#[test]
fn holes_cannot_force_a_large_allocation_or_wrap_the_maximum_id() {
    let mut ids = Vec::new();
    for t in (0..16).rev() {
        ids.extend([t << 60, (t << 60) | ((1 << 60) - 1)]);
    }
    let mut labels = ids.clone();
    let cost = arrange(&mut labels, Policy::Mixed, Ordering::Greater, 0, |_| {
        panic!("sparse labels reached allocation")
    });
    assert_eq!(cost.method, "sparse");
    assert_eq!(cost.requested_words, 1 << 58);
    assert_eq!(cost.bitmap_bytes, 0);
    assert_eq!(cost.sorted, 32);
    ids.sort_unstable();
    assert_eq!(labels, ids);
}

#[test]
fn mixed_tags_deduplicate_the_sorted_residual_and_fill_backwards() {
    let mut input = vec![];
    for t in (0u64..16).rev() {
        let base = t << 60;
        let gap = if t % 2 == 0 { 1 << 59 } else { 63 };
        input.extend([base + gap, base + 1, base + gap, base, base + 1]);
    }
    let sorted = check(&input, Policy::Bitmap);
    assert_eq!(sorted.method, "sparse");
    assert_eq!(sorted.sorted, 80);
    let partial = check(&input, Policy::Mixed);
    assert_eq!(partial.method, "mixed");
    assert_eq!(partial.selected_tags, 0xaaaa);
    assert_eq!(partial.sorted, 40);
    assert_eq!(partial.bitmap_bytes, 64);
}

#[test]
fn allocation_refusal_falls_back_before_reordering_any_id() {
    let mut ids = vec![17, 3, 5, 7, 0, 3, 0, 17];
    let cost = arrange(&mut ids, Policy::Bitmap, Ordering::Greater, 0, |words| {
        assert_eq!(words, 1);
        None
    });
    assert_eq!(cost.method, "allocation");
    assert_eq!(cost.sorted, 8);
    assert_eq!(cost.selected_tags, 0);
    assert_eq!(cost.bitmap_bytes, 0);
    assert_eq!(ids, [0, 3, 5, 7, 17]);
}

#[test]
fn strict_and_adjacent_run_shortcuts_do_not_construct_a_cover() {
    for (ids, method) in [
        (vec![], "strict"),
        (vec![0, 2, u64::MAX], "strict"),
        (vec![0, 2, 2, 2, u64::MAX], "ordered"),
    ] {
        let cost = check(&ids, Policy::Mixed);
        assert_eq!(cost.method, method);
        assert_eq!(cost.sorted, 0);
        assert_eq!(cost.requested_words, 0);
    }
}

#[test]
fn input_chunk_and_temporary_bitmap_are_separate_lifetimes() {
    let input = (0..65_540).rev().map(|i| 7 + 48 * i).collect::<Vec<u64>>();
    let cost = check(&input, Policy::Bitmap);
    assert_eq!(cost.bitmap_bytes, 6 * input.len());
    assert!(cost.bitmap_bytes > CHUNK);
    assert_eq!(cost.peak_arrays, 14 * input.len());
}
