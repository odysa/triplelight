use super::*;

#[test]
fn ordinal_gaps_decode_every_shift_at_word_boundaries() {
    let mut shape = Shape::default();
    let mut bins = vec![];
    let mut base = 0;
    for count in [1, 2, 3, 31, 63, 64, 65, 129, 337] {
        for gap in [
            0,
            1,
            31,
            64,
            65,
            129,
            256,
            4096,
            8191,
            1 << 24,
            (u32::MAX as usize) - count,
        ] {
            let bin = shape.assign(count + gap, base..base + count);
            bins.push((count, bin));
            base += count;
        }
    }
    let mut data = Data::new(&shape);
    let subject = |bin: Bin, i: usize, g: usize| {
        let k = if g == 1 {
            bin.gap as usize
        } else {
            (bin.gap as usize * i) / (g - 1)
        };
        (k + i) as u32
    };
    let mut price = PackedWork::default();
    // X visits leaves in bit order rather than ascending predicate order.
    for &(count, bin) in bins.iter().rev() {
        for i in 0..count {
            assert!(data.put(
                bin,
                bin.base as usize + i,
                subject(bin, i, count),
                &mut price
            ));
        }
    }
    for &(count, bin) in &bins {
        for i in (0..count).rev() {
            assert_eq!(
                data.get(bin, bin.base as usize + i, &mut price),
                Some(subject(bin, i, count))
            );
        }
    }
    assert!(price.lower > base as u64 / 3 && price.upper > 0);
    assert!(price.anchors >= shape.anchors as u64);
    assert!(price.stores <= 4 * base as u64);
}

#[test]
fn tight_domains_have_no_bits_and_impossible_subjects_are_rejected() {
    let mut shape = Shape::default();
    let bin = shape.assign(65537, 11..65548);
    assert_eq!((shape.words, shape.anchors), (0, 0));
    let mut data = Data::new(&shape);
    let mut price = PackedWork::default();
    assert!(!data.put(bin, 11, 1, &mut price));
    assert!(!data.put(bin, 12, 0, &mut price));
    for i in 0..65537 {
        assert!(data.put(bin, 11 + i, i as u32, &mut price));
        assert_eq!(data.get(bin, 11 + i, &mut price), Some(i as u32));
    }
    assert_eq!(price.stores + price.anchors + price.upper + price.lower, 0);
}

#[test]
fn word_horizon_declines_a_large_gap_then_recovers_at_the_next_anchor() {
    let mut shape = Shape::default();
    let bin = shape.assign(131072, 7..8199);
    let mut data = Data::new(&shape);
    let mut price = PackedWork::default();
    let subject = |i: usize| {
        if i <= 4096 {
            i as u32
        } else {
            i as u32 + bin.gap
        }
    };
    for i in 0..8192 {
        assert!(data.put(bin, i + 7, subject(i), &mut price));
    }
    for i in 0..8192 {
        let before = price.upper;
        let result = data.get(bin, i + 7, &mut price);
        assert!(price.upper - before <= SCAN as u64);
        if (4097..4160).contains(&i) {
            assert_eq!(result, None);
            assert_eq!(price.upper - before, SCAN as u64);
        } else {
            assert_eq!(result, Some(subject(i)));
        }
    }
}

#[test]
fn maximum_group_count_keeps_word_and_sample_offsets_representable() {
    let m = u32::MAX as usize;
    let count = 65536;
    let mut shape = Shape::default();
    for p in 0..count {
        let bin = shape.assign(m, p * m / count..(p + 1) * m / count);
        assert_ne!(bin.sample, NONE);
        assert!(shape.words <= 34 * m / 64 + 2 * count);
        assert!(shape.anchors <= m / 64 + count);
    }
    assert_eq!(size_of::<Bin>(), 24);
}

#[test]
fn the_two_slab_axes_cost_less_than_the_rank_samples() {
    for count in (1..=8192).chain([65535, 65536, 65537, u32::MAX as usize / 3]) {
        for high in [1, count, 2 * count - 1] {
            assert!(Slab::count(count, high) < count.div_ceil(STEP));
        }
    }
}

#[test]
fn slabs_skip_arbitrarily_long_gaps_and_verify_every_target_in_reverse() {
    for g in [
        1, 2, 63, 64, 65, 127, 128, 129, 255, 256, 257, 509, 511, 512, 513, 1024, 32769,
    ] {
        for gap in [
            0,
            1,
            16,
            63,
            64,
            255,
            256,
            257,
            2 * g - 1,
            3 * g,
            32 * g,
            u32::MAX as usize - g,
        ] {
            let mut shape = Shape {
                slab: Some(g + gap),
                ..Shape::default()
            };
            let mut bins = Vec::new();
            for p in 0..4 {
                bins.push(shape.assign(g + gap, (1 + p * g)..(1 + p * g + g)));
            }
            let mut data = Data::new(&shape);
            let mut price = PackedWork::default();
            let subject = |p: usize, i: usize| {
                let delta = match p {
                    0 => {
                        if i <= g / 2 {
                            0
                        } else {
                            gap
                        }
                    }
                    1 => gap,
                    2 => 0,
                    _ => gap * i / g,
                };
                (i + delta) as u32
            };
            for p in [2, 0, 3, 1] {
                for i in 0..g {
                    assert!(data.put(bins[p], 1 + p * g + i, subject(p, i), &mut price));
                }
            }
            for (p, &bin) in bins.iter().enumerate() {
                for i in (0..g).rev() {
                    let before = (price.anchors, price.upper);
                    assert_eq!(
                        data.get(bin, 1 + p * g + i, &mut price),
                        Some(subject(p, i))
                    );
                    assert!(price.anchors - before.0 <= 27);
                    assert!(price.upper - before.1 <= 4);
                }
            }
        }
    }
}
