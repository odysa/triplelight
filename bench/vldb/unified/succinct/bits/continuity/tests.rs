use super::*;

fn check<T: std::fmt::Debug + PartialEq>(
    cached: impl FnOnce(&mut Work) -> T,
    scalar: impl FnOnce(&mut Work) -> T,
) {
    let mut a = Work::default();
    let mut b = Work::default();
    assert_eq!(cached(&mut a), scalar(&mut b));
    assert!(a.read_bytes <= b.read_bytes, "{a:?} vs {b:?}");
}

#[test]
fn selector_reuses_no_unseen_words_even_on_endpoint_jumps() {
    for n in [1, 2, 63, 64, 65, 127, 511, 512, 513, 2048, 4099] {
        for stride in [1, 2, 3, 63, 64, 66, 509, 16384] {
            let bits = Bits::starts(n, (0..n).step_by(stride));
            let mut inv = Inverse::default();
            let mut w = Work::default();
            let mut meter = SelectMeter::default();
            let mut cuts = bits.strict_cuts(&mut w, &mut meter);
            let mut owner = bits.strict_owners(&mut w);
            for skip in [1, 3, 61, 64, 67] {
                for k in (0..=bits.ones)
                    .step_by(skip)
                    .chain((0..=bits.ones).rev().step_by(skip))
                {
                    check(|w| cuts(k, w), |w| bits.cut(k, w));
                }
                for i in (0..n).step_by(skip).chain((0..n).rev().step_by(skip)) {
                    check(|w| owner(i, w), |w| bits.owner(i, w));
                }
                for one in [true, false] {
                    let end = if one { bits.ones } else { n - bits.ones };
                    for k in (0..end).step_by(skip).chain((0..end).rev().step_by(skip)) {
                        check(
                            |w| inv.step(&bits, one, k, &mut SelectMeter::default(), w),
                            |w| bits.select(one, k, w),
                        );
                    }
                }
            }
        }
    }
}

#[test]
fn stable_forward_cells_survive_partial_code_collisions_and_backtracking() {
    let n = 4107;
    for sigma in [1, 2, 3, 15, 16, 17, 31, 73, 8604, 65536] {
        let mut seed = 0x1fd0_6018_b6ae_142du64;
        let codes = (0..n)
            .map(|i| {
                seed = seed.wrapping_mul(6364136223846793005).wrapping_add(17);
                if i % 7 == 0 {
                    0
                } else if i % 13 == 0 {
                    sigma - 1
                } else {
                    (seed as usize >> 19) % sigma
                }
            })
            .collect();
        let matrix = Matrix::new(codes, sigma, true);
        let mut w = Work::default();
        let mut forward = matrix.strict_route(&mut w);
        let mut meter = SelectMeter::default();
        let mut inverse = matrix.strict_back(&mut w, &mut meter);
        for jump in [1, 3, 13, 64, 65, 411] {
            for i in (0..n).step_by(jump).chain((0..n).rev().step_by(jump)) {
                check(|w| forward(i, w), |w| matrix.route(i, w));
                check(|w| inverse(i, w), |w| matrix.back(i, w));
            }
        }
    }
}

#[test]
fn first_five_layers_have_only_one_partial_word_per_active_branch() {
    let n = 65536;
    for b in 1..=5 {
        let sigma = 1 << b;
        let codes = (0..n).map(|i| (i * 71 + i / 137) % sigma).collect();
        let matrix = Matrix::new(codes, sigma, true);
        let mut w = Work::default();
        let mut cursor = matrix.strict_route(&mut w);
        for i in 0..n {
            assert_eq!(cursor(i, &mut w), matrix.route(i, &mut Work::default()));
        }
        let possible_branches = (1 << b) - 1;
        let bound = 8 * b * (n / 64) + 32 * possible_branches;
        assert!(w.read_bytes <= bound as u64);
    }
}

#[test]
fn saved_selects_pay_for_failed_and_successful_cross_word_probes_at_every_prefix() {
    let mut successes = 0;
    let mut failures = 0;
    for n in [1, 63, 64, 65, 513, 2051, 16_387] {
        for stride in [1, 4, 65, 192, 777] {
            let bits = Bits::starts(n, (0..n).filter(|i| i % stride == 0 || i % 1013 < 24));
            let mut inverse = Inverse::default();
            let mut meter = SelectMeter::new(true, false);
            let (mut direct, mut candidate) = (Work::default(), Work::default());
            for one in [true, false, true] {
                let count = if one { bits.ones } else { n - bits.ones };
                for skip in [1, 2, 7, 65, 254] {
                    for i in (0..count)
                        .step_by(skip)
                        .chain((0..count).rev().step_by(skip))
                    {
                        let exact = bits.select(one, i, &mut direct);
                        assert_eq!(
                            inverse.step(&bits, one, i, &mut meter, &mut candidate),
                            exact
                        );
                        assert!(candidate.read_bytes <= direct.read_bytes);
                    }
                }
            }
            let [reused, spent, hits, initial] = meter.counters();
            assert_eq!(initial, 0);
            assert!(hits <= spent && spent <= 2 * (hits + reused));
            successes += hits;
            failures += spent - hits;
        }
    }
    assert!(successes > 0 && failures > 0);
    assert_eq!(std::mem::size_of::<Inverse>(), 32);
}

#[test]
fn endpoint_funding_never_exceeds_the_omitted_nonempty_map() {
    for sigma in [1, 2, 3, 7, 17, 32, 65, 128, 4097, 8604, 65536] {
        let n = 2 * sigma + 1;
        for ascending in [false, true] {
            let codes = (0..n)
                .map(|i| {
                    if ascending {
                        i % sigma
                    } else {
                        sigma - 1 - i % sigma
                    }
                })
                .collect();
            let labels = Matrix::new(codes, sigma, true);
            let (mut direct, mut candidate) = (Work::default(), Work::default());
            let initial = labels.map(0..n, 0, &mut direct);
            assert!(!initial.is_empty());
            let grants = labels.layers.len().saturating_sub(1) as u64;
            assert!(8 * grants <= direct.read_bytes);
            let mut meter = SelectMeter::new(true, true);
            {
                let mut cursor = labels.strict_back(&mut candidate, &mut meter);
                for i in 0..n.min(1025) {
                    assert_eq!(cursor(i, &mut candidate), labels.back(i, &mut direct));
                    assert!(candidate.read_bytes <= direct.read_bytes);
                }
            }
            let [reused, spent, hits, initial] = meter.counters();
            assert_eq!(initial, grants);
            assert!(spent <= initial + 2 * (hits + reused));
        }
    }
}
