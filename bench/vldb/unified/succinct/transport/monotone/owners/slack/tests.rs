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
