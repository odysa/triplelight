use super::*;

fn exact(rows: &[Triple], height: usize) -> Summary {
    let mut bounds = Entry::empty();
    for &r in rows {
        bounds.extend(r);
    }
    bounds.bytes = 91;
    let mut result = Summary::new(bounds, height);
    for tag in 1u8..8 {
        let g = result.grid(tag);
        for &r in rows {
            result.bits[usize::from(tag - 1)] |= g.bit(r);
        }
    }
    result
}

#[test]
fn no_error_accumulates_across_union_order_capacity_or_depth() {
    let mut stats = Estimate::default();
    for h in 0..MAX_HEIGHT {
        for reverse in [true, false] {
            let mut rows = vec![];
            let mut old = None;
            for i in 0..64u64 {
                let j = if reverse { 63 - i } else { i };
                let next = [
                    [j, 0, j + 1],
                    [u64::MAX - j, j / 12, j << 58],
                    [j + 6, 0, (1 << 63) - j],
                ];
                let aggregate = exact(&next, h).union(old, h + 1, &mut stats);
                rows.extend(next);
                let want = exact(&rows, h + 1);
                assert_eq!(aggregate.room, want.room);
                assert_eq!(aggregate.bits, want.bits);
                old = Some(aggregate);
            }
        }
    }
}

#[test]
fn choice_matches_explicit_prefix_counts_for_every_tag_and_capacity() {
    for h in 0..=MAX_HEIGHT {
        for shift in [0u64, 15, u64::MAX - 3] {
            let rows = [
                [shift, 0, 0],
                [shift + 1, 1, 3],
                [shift + 2, 3, 2],
                [shift + 3, 2, 1],
            ];
            let a = exact(&rows, h);
            let bounds = a.bounds;
            let mut stats = Estimate::default();
            for policy in [
                Screening::Best,
                Screening::One,
                Screening::Axes,
                Screening::Joint,
            ] {
                let mut best = (FULL, 0);
                for &tag in policy.tags() {
                    let option = a.plan(tag, &mut stats);
                    let mut count = 0;
                    for subset in 1..8 {
                        for s in 0..4 {
                            for p in 0..4 {
                                for o in 0..4 {
                                    let key = [shift + s, p, o];
                                    let mut lo = bounds.low;
                                    let mut hi = bounds.high;
                                    for i in 0..3 {
                                        if subset & (1 << i) != 0 {
                                            lo[i] = key[i];
                                            hi[i] = key[i];
                                        }
                                    }
                                    count +=
                                        u64::from(option.matches(bounds, lo, hi)) * 64u64.pow(3);
                                }
                            }
                        }
                    }
                    assert!(option.valid(bounds));
                    assert_eq!(count, option.cost(bounds));
                    if count < best.0 {
                        best = (count, tag);
                    }
                }
                let actual = a.choose(policy, &mut stats);
                assert_eq!((actual.cost(bounds), actual.tag), best);
            }
        }
    }
}

#[test]
fn mask_reconstruction_rejects_overflow_invalid_tags_and_missing_extrema() {
    let summary = exact(&[[0, 5, 0], [255, 5, 255]], 0);
    let mut stats = Estimate::default();
    let grid = summary.plan(13, &mut stats);
    let e = summary.bounds;
    let encoded = grid.save(e, 0).unwrap();
    let (plain, restored) = split(encoded, 0).unwrap();
    assert_eq!(
        (plain.bytes, plain.low, plain.high),
        (e.bytes, e.low, e.high)
    );
    assert_eq!((restored.tag, restored.bits), (13, grid.bits));
    assert!(grid.save(Entry { bytes: 65536, ..e }, 0).is_err());
    for illegal in [8, 9, 10, 12] {
        let mut wrong = encoded;
        wrong.bytes = (wrong.bytes & !(15 << 18)) | (illegal << 18);
        assert!(split(wrong, 0).is_err());
    }
    let mut bad = encoded;
    bad.high[1] |= 1 << 63;
    assert!(split(bad, 0).is_err());
    let mut truncated = encoded;
    truncated.high[1] = 0;
    assert!(split(truncated, 0).is_err());
    let mut missing = encoded;
    missing.bytes &= !(1 << 22);
    assert!(split(missing, 0).is_err());
}
