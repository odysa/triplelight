use super::*;

#[test]
fn rank_and_guard_preserve_sparse_and_tagged_keys() {
    let mut table = Layout::plan(4096).unwrap().allocate(|| {}).unwrap();
    let mut rows = Vec::new();
    for page in [0, 1, 57, 64, 1 << 54, u64::MAX >> 8] {
        for offset in 0..256 {
            let key = TermId((page << 8) | offset);
            let mut labels = 1u128 << (offset % 128);
            if offset % 5 == 1 {
                labels |= (1 << 127) | 1;
            }
            if offset % 3 == 0 {
                table.append(key, labels).unwrap();
            } else {
                labels = 0;
            }
            rows.push((key, labels));
        }
    }
    for &(key, labels) in &rows {
        assert_eq!(table.get(key, false), labels);
        assert_eq!(table.get(key, true), 0);
        if key.0 & 1 != 0 {
            table.mark(key);
            table.mark(key);
        }
    }
    for &(key, labels) in rows.iter().rev() {
        assert_eq!(table.get(key, false), labels);
        assert_eq!(
            table.get(key, true),
            if key.0 & 1 == 0 { 0 } else { labels }
        );
    }
    assert_eq!(table.get(TermId(1977), false), 0);
}

#[test]
fn bounded_tables_fail_without_exposing_partial_codes() {
    assert!(Layout::plan(u64::MAX).is_none());
    assert!(Layout::plan(0).is_none());
    let mut sparse = Layout::plan(4096).unwrap().allocate(|| {}).unwrap();
    assert!(sparse.append(TermId(1), 0).is_none());
    sparse.append(TermId(2), 1).unwrap();
    assert!(sparse.append(TermId(2), 2).is_none());
    assert!(sparse.append(TermId(1), 4).is_none());
    let stop = (1..4096)
        .find(|i| sparse.append(TermId(i << 8), 6).is_none())
        .unwrap();
    assert_eq!(sparse.get(TermId(stop << 8), false), 0);
    assert_eq!(sparse.get(TermId((stop - 1) << 8), false), 6);
    let mut multi = Layout::plan(40000).unwrap().allocate(|| {}).unwrap();
    for i in 1..=32640 {
        multi.append(TermId(i), 3).unwrap();
    }
    assert!(multi.append(TermId(32641), 3).is_none());
    assert_eq!(multi.get(TermId(32641), false), 0);
    multi.append(TermId(32641), 1 << 127).unwrap();
    multi.mark(TermId(32640));
    assert_eq!(multi.get(TermId(32640), true), 3);
    assert_eq!(multi.get(TermId(32641), false), 1 << 127);
}

#[test]
fn every_small_relation_keeps_the_scalar_first_use_order_and_bags() {
    for edges in 0..512u32 {
        let mut table = Relations::default();
        let mut reference = Vec::new();
        let mut tested = Vec::new();
        for bits in [5, 1, 7, 0, 2, 6, 3, 4] {
            for i in [2, 0, 1, 0] {
                let mut expected = 0u128;
                for j in 0..3 {
                    if bits & (1 << j) != 0 {
                        if !reference.contains(&(i, j)) {
                            reference.push((i, j));
                        }
                        if edges & (1 << (i * 3 + j)) != 0 {
                            expected |= 1 << j;
                        }
                    }
                }
                let actual = table
                    .resolve(i, bits, Policy::Bits, |j| {
                        tested.push((i, j));
                        Some(edges & (1 << (i * 3 + j)) != 0)
                    })
                    .unwrap();
                assert_eq!(actual, expected);
                assert_eq!(tested, reference);
            }
        }
    }
}

#[test]
fn undecided_pair_aborts_the_stage() {
    for policy in [Policy::Bits, Policy::Scalar] {
        let mut table = Relations::default();
        let mut visited = Vec::new();
        assert!(
            table
                .resolve(127, 1 | (1 << 127), policy, |j| {
                    visited.push(j);
                    (j != 127).then_some(true)
                })
                .is_none()
        );
        assert_eq!(visited, [0, 127]);
    }
}

fn fit(layout: &mut Layout, keys: &[TermId]) -> usize {
    let mut calls = 0;
    layout.fit_span(|t| {
        calls += 1;
        keys.get(keys.partition_point(|k| k.0 < t.0)).copied()
    });
    calls
}

#[test]
fn two_sided_rank_preserves_both_boundaries_across_gaps_and_tags() {
    for base in [0, 1 << 62, u64::MAX - 2047] {
        let mut layout = Layout::plan(2048).unwrap();
        let keys = (0..2048)
            .filter(|i| *i < 512 || (*i >= 1024 && (*i % 5 == 0 || *i == 2047)))
            .map(|i| TermId(base + i))
            .collect::<Vec<_>>();
        assert!(fit(&mut layout, &keys) <= 16);
        assert_eq!(layout.span_pages(), 4);
        assert_eq!(layout.bytes(), 4 * 68 + 4 + 2048 * 18);
        let mut column = layout.allocate(|| {}).unwrap();
        let mut expected = [0; 2048];
        for (ordinal, &id) in keys.iter().enumerate() {
            let bits = 1u128 << (ordinal % 128) | 1;
            expected[(id.0 - base) as usize] = bits;
            column.append(id, bits).unwrap();
            assert_eq!(column.get(id, false), bits);
        }
        for (i, &bits) in expected.iter().enumerate().rev() {
            let id = TermId(base + i as u64);
            assert_eq!(column.get(id, false), bits);
            assert_eq!(column.get(id, true), 0);
            column.mark(id);
            assert_eq!(column.get(id, true), bits);
        }
        if base != 0 {
            assert_eq!(column.get(TermId(base - 1), false), 0);
        }
        if let Some(end) = base.checked_add(2048) {
            assert_eq!(column.get(TermId(end), false), 0);
            assert!(column.append(TermId(end), 1).is_none());
        }
    }
}

#[test]
fn range_selection_is_exact_and_never_increases_the_charge() {
    for n in [1, 2, 5, 10, 512, 4096, 130560, 130561, 3_082_525] {
        let bytes = Layout::plan(n).unwrap().bytes();
        let limit = (bytes - 2 * n - 16 * n.min(32640) - 4) / 68;
        for pages in [1, limit.max(1), limit + 1, 1 << 54] {
            let mut layout = Layout::plan(n).unwrap();
            let keys = [TermId(17), TermId((pages << 9) - 1)];
            assert!(fit(&mut layout, &keys) <= 32);
            assert_eq!(
                layout.span_pages(),
                if pages > limit { 0 } else { pages as usize }
            );
            assert!(layout.bytes() <= bytes);
            let before = layout.bytes();
            layout.fit_bytes(127);
            assert!(layout.bytes() <= before);
            assert_eq!(layout.code_width(), if n > 2 { 1 } else { 2 });
            layout.fit_bytes(128);
            assert_eq!(layout.bytes(), before);
            assert_eq!(layout.code_width(), 2);
        }
    }
}

#[test]
fn exception_codes_remain_ordered_and_bounded_under_guard_marking() {
    for span in [false, true] {
        let mut layout = Layout::plan(131072).unwrap();
        if span {
            fit(&mut layout, &[TermId(1), TermId(65283)]);
        }
        layout.fit_bytes(127);
        assert_eq!(layout.code_width(), 1);
        let mut column = layout.allocate(|| {}).unwrap();
        let mask = |i| (1u128 << (i % 126 + 1)) | (i & 1) as u128;
        for i in 1..=65280 {
            column.append(TermId(i), mask(i)).unwrap();
        }
        // The last multi-label ordinal was admitted. The next one
        // must decline before mutating either the bitmap or codes.
        assert!(column.append(TermId(65281), 3).is_none());
        assert!(column.append(TermId(65281), 1 << 127).is_none());
        assert_eq!(column.get(TermId(65281), false), 0);
        column.append(TermId(65281), 1 << 126).unwrap();
        column.mark(TermId(65281));
        assert_eq!(column.get(TermId(65281), true), 1 << 126);
        for i in (1..=65280).rev() {
            let id = TermId(i);
            assert_eq!(column.get(id, false), mask(i));
            if i % 3 == 0 {
                column.mark(id);
                column.mark(id);
            }
            assert_eq!(column.get(id, true), if i % 3 == 0 { mask(i) } else { 0 });
        }
    }
}

#[test]
fn sorted_low_bytes_rank_full_groups_holes_and_tagged_ends() {
    let extent = 3000 * 512;
    let full = 127 * 256;
    for base in [0, 1 << 62, u64::MAX - (extent - 1)] {
        let start = TermId(base);
        let last = TermId(base + (extent - 1));
        let mut layout = Layout::plan(full + 8).unwrap();
        fit(&mut layout, &[start, last]);
        layout.fit_low();
        layout.fit_bytes(127);
        assert_eq!(layout.span_pages(), 3000);
        assert_eq!(layout.low_groups(), 48);
        let mut column = layout.allocate(|| {}).unwrap();
        let mask = |i| (1u128 << (i % 126 + 1)) | (i & 1) as u128;
        for i in (0..=full).chain([full + 3, full + 514, extent - 2, extent - 1]) {
            let id = TermId(base + i);
            column.append(id, mask(i)).unwrap();
            assert_eq!(column.get(id, false), mask(i));
            if i % 3 == 0 {
                column.mark(id);
            }
        }
        for i in (0..=full)
            .rev()
            .chain([full + 3, full + 514, extent - 2, extent - 1])
        {
            let id = TermId(base + i);
            assert_eq!(column.get(id, false), mask(i));
            assert_eq!(column.get(id, true), if i % 3 == 0 { mask(i) } else { 0 });
        }
        for i in [
            full + 1,
            full + 255,
            full + 256,
            full + 512,
            5 * full,
            extent - 3,
        ] {
            column.mark(TermId(base + i));
            assert_eq!(column.get(TermId(base + i), false), 0);
        }
        if base != 0 {
            assert_eq!(column.get(TermId(base - 1), false), 0);
        }
        if let Some(next) = base.checked_add(extent) {
            assert_eq!(column.get(TermId(next), false), 0);
            // The final physical group has unused pages beyond the verified span.
            assert!(column.append(TermId(next), 1).is_none());
        }
    }
}

#[test]
fn sorted_low_bytes_only_replace_a_more_expensive_verified_span() {
    for pages in [1, 4, 64, 127, 512, 3000, 180_669, 1 << 53] {
        let n = 3_082_525;
        let mut layout = Layout::plan(n).unwrap();
        fit(&mut layout, &[TermId(0), TermId((pages << 9) - 1)]);
        let old = layout.bytes();
        layout.fit_low();
        let groups = (2 * pages).div_ceil(127);
        let delta = (68 * pages + 4).saturating_sub(260 * groups + n);
        if delta > 0 && layout.span_pages() != 0 {
            assert_eq!(layout.low_groups(), groups as usize);
            assert_eq!(layout.bytes(), old - delta);
        } else {
            assert_eq!(layout.low_groups(), 0);
            assert_eq!(layout.bytes(), old);
        }
        if pages == 180_669 {
            layout.fit_bytes(114);
            assert_eq!(layout.bytes() + 65536 * 8 + 2 * 56, 8_047_980);
        }
    }
}
