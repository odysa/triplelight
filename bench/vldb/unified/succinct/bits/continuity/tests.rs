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

fn credit_walk(matrix: &Matrix, n: usize, policy: &str, stop: usize) -> [u64; 4] {
    let mut scalar = Work::default();
    let mut actual = Work::default();
    let mut meter = SelectMeter::new(true, true);
    let first = matrix.map(0..n, 0, &mut scalar);
    assert!(!first.is_empty());
    let mut expected = 0;
    let mut span = 0..n;
    let path = matrix.path(0);
    for (d, layer) in path.planes.iter().enumerate() {
        let offset = path.shift(d);
        let local = span.start - offset..span.end - offset;
        assert_eq!(local.start, 0);
        if (d < matrix.lower().len() || matches!(policy, "interior" | "both"))
            && local.end < layer.n
        {
            expected += 1;
        }
        span = layer.split(local, &mut Work::default())[0].clone();
    }
    {
        let mut cursor = matrix
            .back_policy(&mut actual, &mut meter, true, policy, None, "off")
            .1;
        for p in 0..stop {
            assert_eq!(cursor(p, &mut actual), matrix.back(p, &mut scalar));
            assert!(actual.read_bytes <= scalar.read_bytes);
        }
    }
    let stats = meter.counters();
    let [saved, spent, hits, initial] = stats;
    assert_eq!(initial, expected);
    assert!(hits <= spent && spent <= initial + 2 * (saved + hits));
    if stop == 1 {
        assert_eq!(saved, 0);
        assert!(spent - hits <= 1);
    }
    stats
}

#[test]
fn exact_interior_credits_and_one_failed_first_probe() {
    use super::super::Fold;
    for sigma in [5, 11, 19, 129, 257, 1024, 4097] {
        for hot in [0, sigma - 1] {
            let mut labels: Vec<_> = (0..sigma)
                .chain((0..8192).map(|i| if i % 3 == 0 { i * 937 % sigma } else { hot }))
                .collect();
            for i in 0..labels.len() {
                let n = labels.len();
                labels.swap(i, (i * 257 + 71) % n);
            }
            for mode in ["adaptive", "balanced", "multi"] {
                let n = labels.len();
                let Some(f) = Fold::requested(mode, n, sigma, labels.iter().copied()) else {
                    continue;
                };
                let matrix = Matrix::predicates(labels.clone(), sigma, Some(f));
                for policy in ["off", "interior", "relay", "both"] {
                    credit_walk(&matrix, n, policy, 1);
                    credit_walk(&matrix, n, policy, 517);
                }
            }
        }
    }
}

#[test]
fn initial_transfer_crosses_the_unfunded_first_local_level() {
    use super::super::Fold;
    for delay in [0, 64, 97, 2050] {
        let labels: Vec<_> = std::iter::repeat_n(512, delay)
            .chain(0..1024)
            .chain(std::iter::repeat_n(1023, 20_000))
            .collect();
        let n = labels.len();
        let f = Fold::requested("multi", n, 1024, labels.iter().copied()).unwrap();
        let matrix = Matrix::predicates(labels, 1024, Some(f));
        let ordinary = credit_walk(&matrix, n, "off", 1);
        let interior = credit_walk(&matrix, n, "interior", 1);
        let both = credit_walk(&matrix, n, "both", 1);
        assert_eq!(ordinary, [0; 4]);
        if delay == 0 {
            assert_eq!(interior, [0, 9, 9, 9]);
            assert_eq!(both, [0, 11, 11, 9]);
        } else {
            assert_eq!(interior, [0, 1, 0, 9]);
            assert_eq!(both, interior);
        }
    }
}

#[test]
fn bind_reuses_only_purchased_cut_words_and_exact_affine_ranges() {
    let bits = Bits::starts(4097, (0..4097).filter(|&i| i < 2050 || i % 2 == 0));
    for (span, mode, hit) in [
        (129..4097, "left", true),
        (128..4097, "left", false),
        (129..4097, "affine", false),
        (128..2050, "affine", true),
        (128..2050, "both", true),
    ] {
        let mut inverse = Inverse::default();
        let mut actual = Work::default();
        let mut scalar = Work::default();
        let mut meter = SelectMeter::new(true, false);
        let child = inverse.bind(&bits, span.clone(), 1, mode, &mut actual);
        assert_eq!(child, bits.split(span.clone(), &mut scalar)[1]);
        let cutoff = actual.read_bytes;
        assert_eq!(cutoff, scalar.read_bytes);
        let at = inverse.step(&bits, true, span.start, &mut meter, &mut actual);
        assert_eq!(at, span.start);
        assert_eq!(actual.read_bytes == cutoff, hit);
        for (one, rank) in [
            (true, 2049),
            (true, 2050),
            (true, 0),
            (false, 0),
            (true, 1037),
        ] {
            let expected = bits.select(one, rank, &mut scalar);
            assert_eq!(
                inverse.step(&bits, one, rank, &mut meter, &mut actual),
                expected
            );
        }
    }
}

#[test]
fn bound_inverse_preserves_clipped_ranks_and_all_prefix_budgets() {
    use super::super::{Fold, SupportRanks};
    for p in [1, 7, 65, 256, 1024] {
        let n = 4099 + p;
        let labels: Vec<_> = (0..p)
            .chain((p..n).map(|i| if i % 5 == 0 { i * 197 % p } else { p - 1 }))
            .collect();
        for pivot in ["off", "multi"] {
            let f = Fold::requested(pivot, n, p, labels.iter().copied());
            let mut matrix = Matrix::predicates(labels.clone(), p, f);
            for sparse in [false, true] {
                if sparse {
                    let k = 1 << matrix.lower().len();
                    SupportRanks::choose(n, k, "predicate")
                        .apply(&mut Bits::starts(n, 0..1), &mut matrix);
                }
                for x in [0, p / 2, p - 1] {
                    for range in [0..n, 31..n - 1, 64..513, p + 1..p + 4, 2047..2051] {
                        let expected: Vec<_> = range.clone().filter(|&i| labels[i] == x).collect();
                        for mode in ["off", "left", "affine", "both", "guarded", "reserve"] {
                            let mut actual = Work::default();
                            let mut scalar = Work::default();
                            let mut meter = SelectMeter::new(true, false);
                            let span = matrix.map(range.clone(), x, &mut scalar);
                            assert_eq!(expected.len(), span.len());
                            {
                                let (mapped, mut back) = matrix.back_policy(
                                    &mut actual,
                                    &mut meter,
                                    true,
                                    "both",
                                    Some((range.clone(), x)),
                                    mode,
                                );
                                assert_eq!(mapped, Some(span.clone()));
                                assert_eq!(actual.read_bytes, scalar.read_bytes);
                                for (row, g) in span.zip(expected.iter().copied()) {
                                    assert_eq!(back(row, &mut actual), (x, g));
                                    assert_eq!(matrix.back(row, &mut scalar), (x, g));
                                    assert!(actual.read_bytes <= scalar.read_bytes);
                                }
                            }
                            let [saved, spent, hits, initial] = meter.counters();
                            assert_eq!(initial, 0);
                            assert!(hits <= spent && spent <= 2 * (saved + hits));
                        }
                    }
                }
            }
        }
    }
}

#[test]
fn preserve_ordinary_probe_capacity_across_the_long_gap() {
    for (repeated, skipped, delayed) in [(4, 504, 123), (1, 59, 0)] {
        let labels: Vec<_> = [0, 2, 4, 6]
            .into_iter()
            .chain(std::iter::repeat_n(3, repeated))
            .chain(std::iter::repeat_n(7, skipped))
            .chain(std::iter::repeat_n(1, delayed))
            .chain([3])
            .chain(std::iter::repeat_n(1, 123 - delayed))
            .chain([5])
            .collect();
        let n = labels.len();
        let matrix = Matrix::new(labels, 8, true);
        let costs = ["off", "both", "guarded", "reserve"].map(|mode| {
            let mut w = Work::default();
            let mut meter = SelectMeter::new(true, false);
            let (span, mut inverse) =
                matrix.back_policy(&mut w, &mut meter, true, "both", Some((0..n, 3)), mode);
            for i in span.unwrap() {
                assert_eq!(inverse(i, &mut w), matrix.back(i, &mut Work::default()));
            }
            w.read_bytes
        });
        if repeated == 4 {
            assert!(costs[1] > costs[0]);
            assert_eq!(costs[2], costs[3]);
        } else {
            assert_eq!(costs[1], costs[3]);
            assert!(costs[3] < costs[2]);
        }
        assert!(costs[2] < costs[0]);
    }
}
