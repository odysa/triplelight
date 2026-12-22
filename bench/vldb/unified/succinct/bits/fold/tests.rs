use super::super::super::{Orientation, Relation, Shape};
use super::super::SelectMeter;
use super::*;
use crate::contract::{Index, Triple, ORDERS};

fn choose(labels: &[usize], sigma: usize, mode: &str) -> Fold {
    Fold::choose(labels.len(), sigma, labels.iter().copied(), mode, "support").unwrap()
}

#[test]
fn exact_minimum_against_all_windows_and_admission_boundaries() {
    for sigma in [0, 1, 2, 4, 1024, 32768, 32769] {
        assert!(Fold::choose(100000, sigma, std::iter::empty(), "adaptive", "support").is_none());
    }
    for sigma in [
        3, 5, 6, 7, 9, 17, 31, 63, 97, 129, 255, 257, 8193, 8604, 16385, 32767,
    ] {
        let half = 1 << (width(sigma) - 1);
        let window = 2 * (sigma - half);
        for mode in ["off", "subject", "predicate", "support", "front5"] {
            let mut sums = vec![0; sigma + 1];
            for p in 0..sigma {
                sums[p + 1] = sums[p] + 1 + (p * 31 + 1009) % 99;
            }
            let n = sums[sigma];
            let labels = (0..sigma).flat_map(|p| std::iter::repeat_n(p, sums[p + 1] - sums[p]));
            let best = (0..=sigma - window)
                .map(|p| (sums[p + window] - sums[p], p))
                .min()
                .unwrap();
            let old = SupportRanks::choose(n, sigma, mode);
            let new = SupportRanks::choose(n, half, mode);
            let v = |m: usize| 8 * (m.div_ceil(64) + m.div_ceil(512));
            let cost = |levels: usize, mask: u64| {
                let k = mask.count_ones() as usize;
                (levels + 1 - k) * v(n) + 8 * k * (n.div_ceil(64) + n.div_ceil(2048))
            };
            let plain = cost(width(sigma), old.mask()) + 8 * usize::from(old.mask() != 0);
            let folded = cost(width(half), new.mask()) + 16 + v(best.0);
            let fold = Fold::choose(n, sigma, labels, "adaptive", mode);
            assert_eq!(fold.is_some(), folded < plain);
            if let Some(f) = fold {
                assert_eq!((f.active as usize, f.pivot as usize), best);
                assert_eq!(f.first as usize, sums[best.1]);
                assert!(best.0 <= n / (sigma / window));
            }
        }
    }
}

#[test]
fn no_header_on_equal_or_negative_price() {
    for n in 3usize..=2048 {
        let labels = (0..n).map(|i| i.min(2));
        let v = |m: usize| 8 * (m.div_ceil(64) + m.div_ceil(512));
        assert_eq!(
            Fold::choose(n, 3, labels.clone(), "first", "off").is_some(),
            v(2) + 16 < v(n)
        );
        assert!(Fold::choose(n, 3, labels, "last", "off").is_none());
    }
}

fn check(labels: Vec<usize>, sigma: usize, fold: Fold) {
    let n = labels.len();
    let mut order: Vec<_> = (0..n).collect();
    order.sort_by_key(|&i| labels[i]);
    let mut matrix = Matrix::predicates(labels.clone(), sigma, Some(fold));
    let mut marks = Bits::starts(n, 0..n);
    let profile = SupportRanks::choose(n, fold.low_alphabet(), "support");
    profile.apply(&mut marks, &mut matrix);
    let mut scalar = Work::default();
    let mut strict = Work::default();
    let mut meter = SelectMeter::new(true, false);
    let mut back = matrix.strict_back(&mut strict, &mut meter);
    let mut direct = matrix.strict_route(&mut strict);
    let mut cursor = matrix.back_cursor(0, true, &mut scalar);
    for j in (0..n).chain((0..n).step_by(17).rev()) {
        let i = order[j];
        let val = labels[i];
        let mut extra = Work::default();
        assert_eq!(cursor(j, &mut extra), (val, i));
        assert_eq!(matrix.back(j, &mut scalar), (val, i));
        assert_eq!(back(j, &mut strict), (val, i));
        assert_eq!(matrix.route(i, &mut scalar), (val, j));
        assert_eq!(direct(i, &mut strict), (val, j));
        assert!(strict.read_bytes <= scalar.read_bytes);
    }
    let w = &mut Work::default();
    let packed = labels.iter().map(|&p| p as u32).collect::<Vec<_>>();
    assert_eq!(matrix.unpack(n, w), packed);
    assert_eq!(matrix.restore(n, n, w), packed);
    let mut column = vec![0; n];
    matrix.restore_into(&mut column, &mut vec![0; n / 2], w);
    assert_eq!(column, packed);
    assert!(matrix
        .short_labels(n, w)
        .iter()
        .copied()
        .map(u32::from)
        .eq(packed.iter().copied()));
    if sigma <= 256 {
        assert!(matrix
            .labels8(n, w)
            .iter()
            .copied()
            .map(u32::from)
            .eq(packed.iter().copied()));
    }
    for scratch in [n / 2, n] {
        let mut tags: Vec<_> = (0..n as u32).collect();
        matrix.reorder(&mut tags, &mut vec![0; scratch], w);
        assert!(tags
            .into_iter()
            .map(|i| i as usize)
            .eq(order.iter().copied()));
    }
    let mut ps: Vec<_> = (0..sigma).step_by((sigma / 11).max(1)).collect();
    let t = fold.pivot as usize;
    let r = fold.lanes();
    ps.extend([t, t + r - 1, t + r, t + fold.window() - 1, sigma - 1]);
    for p in ps {
        let base = order.partition_point(|&i| labels[i] < p);
        let mut expected = vec![];
        for (i, &q) in labels.iter().enumerate() {
            if p == q {
                expected.push(i);
            }
        }
        let mut lifted = vec![];
        matrix.selected_positions(n, p, w, |i, _| lifted.push(i));
        assert_eq!(lifted, expected);
        let end = |i| base + expected.partition_point(|&j| j < i);
        for range in [0..n, n / 3..n - 1, n..n, 0..0] {
            assert_eq!(matrix.boundary(range.start, p, w), end(range.start));
            assert_eq!(
                matrix.map(range.clone(), p, w),
                end(range.start)..end(range.end)
            );
            for tables in [false, true] {
                let mut got = vec![];
                matrix.project_prefix(range.clone(), (0, p as u32), tables, w, |j, _| got.push(j));
                assert!(got
                    .into_iter()
                    .eq(expected.iter().copied().filter(|i| range.contains(i))));
            }
        }
    }
}

#[test]
fn cursor_scalar_bulk_and_both_lifts_preserve_every_preimage() {
    for sigma in [3, 5, 17, 101, 129, 257, 8604, 16385] {
        let n = 4217usize.max(sigma + 4133);
        let mut labels: Vec<_> = (0..sigma)
            .chain((sigma..n).map(|i| i * 511 % sigma))
            .collect();
        for i in 0..n {
            labels.swap(i, (i * 131 + 411) % n);
        }
        for mode in ["first", "last", "adaptive"] {
            let fold = choose(&labels, sigma, mode);
            check(labels.clone(), sigma, fold);
        }
    }
}

fn rows() -> Vec<Triple> {
    let mut rows = vec![];
    for i in 0..726u64 {
        let s = if i == 725 { u64::MAX } else { i * 31 };
        let ord = |p: u64| if p == 10 { u64::MAX } else { p * 100 };
        for p in 0..=10 {
            if p == 0 || p == 10 || i % (p + 3) == 0 {
                rows.push([s, ord(p), 0]);
                rows.push([s, ord(p), 1 + (i + p) % 301]);
                if i % 7 == 0 {
                    rows.push([s, ord(p), u64::MAX]);
                }
            }
        }
    }
    rows
}

#[test]
fn folded_and_sparse_restore_both_builders_all_orders_and_reverse_intersection() {
    let rows = rows();
    for axis in [
        Orientation::Rows,
        Orientation::Ternary(Some(3)),
        Orientation::Binary,
    ] {
        for mode in ["first", "last", "adaptive", "balanced", "multi"] {
            let shape = || (Shape { axis, forest: None }, Some(mode));
            let mut relation =
                Relation::place::<u32>(&rows, None, vec![], None, "off", None, shape());
            let generic = Relation::place::<usize>(&rows, None, vec![], None, "off", None, shape());
            let fold = relation.predicates.fold().unwrap();
            let mut plain = vec![];
            let mut wide = vec![];
            relation.write(&mut plain).unwrap();
            generic.write(&mut wide).unwrap();
            assert_eq!(plain, wide);
            let ranks =
                SupportRanks::choose(relation.subjects.len(), fold.low_alphabet(), "support");
            ranks.apply(&mut relation.subjects, &mut relation.predicates);
            let mut compact = vec![];
            relation.write(&mut compact).unwrap();
            assert!(compact.len() < plain.len());
            for bytes in [plain, compact] {
                let exact = bytes.len() as u64 + (1 << 20);
                let index =
                    Relation::open_reader(&mut bytes.as_slice(), bytes.len(), exact).unwrap();
                let mut regenerated = vec![];
                Relation::open(&bytes)
                    .unwrap()
                    .write(&mut regenerated)
                    .unwrap();
                assert_eq!(bytes, regenerated);
                let w = &mut Work::default();
                for order in ORDERS {
                    let mut sorted = rows.clone();
                    sorted.sort_unstable_by_key(|row| order.map(|j| row[j]));
                    let mut result = vec![];
                    index.visit(order, &[], 0, None, w, &mut |row| {
                        result.push(row);
                        true
                    });
                    assert_eq!(sorted, result);
                    for row in sorted.iter().step_by(383) {
                        let prefix = [row[order[0]], row[order[1]]];
                        assert_eq!(index.seek(order, &prefix, row[order[2]], w), Some(*row));
                        let mut early = vec![];
                        index.visit(order, &prefix[..1], prefix[1], None, w, &mut |x| {
                            early.push(x);
                            early.len() < 3
                        });
                        assert!(early.into_iter().eq(sorted
                            .iter()
                            .copied()
                            .filter(|r| r[order[0]] == prefix[0] && r[order[1]] >= prefix[1])
                            .take(3)));
                    }
                }
                for p in [0, 300, 500, u64::MAX] {
                    let a = ([1, 2, 0], [p, 0]);
                    let b = ([2, 1, 0], [0, u64::MAX]);
                    let expected: Vec<_> = rows
                        .iter()
                        .filter(|r| r[1] == p && r[2] == 0)
                        .map(|r| r[0])
                        .collect();
                    assert_eq!(index.intersect_count(a, b, w), expected.len() as u64);
                    let mut got = vec![];
                    index.intersect(a, b, w, &mut |id| {
                        got.push(id);
                        true
                    });
                    assert_eq!(expected, got);
                }
            }
        }
    }
}

#[test]
fn clipped_select_can_only_spend_earned_credit_after_both_exteriors() {
    let n = 17033;
    let labels: Vec<_> = (0..n).map(|i| (i * 19 + i / 13) % 11).collect();
    let fold = choose(&labels, 11, "adaptive");
    let matrix = Matrix::predicates(labels, 11, Some(fold));
    let mut meter = SelectMeter::new(true, true);
    let mut actual = Work::default();
    let mut expected = Work::default();
    {
        let mut cursor = matrix.strict_back(&mut actual, &mut meter);
        for i in (0..n).chain((0..n).step_by(129).rev()) {
            assert_eq!(cursor(i, &mut actual), matrix.back(i, &mut expected));
            assert!(actual.read_bytes <= expected.read_bytes + 16);
        }
    }
    let [reused, spent, hits, initial] = meter.counters();
    assert_eq!(initial, 2);
    assert!(spent <= 2 * (reused + hits) + initial);
}

#[test]
fn clipped_rectangles_cover_partial_tail_and_maximum_label_width() {
    for (sigma, low, high, t) in [
        (5, 1, 2, 0),
        (9, 2, 2, 1),
        (11, 2, 3, 1),
        (13, 3, 2, 3),
        (129, 2, 6, 0),
        (255, 6, 2, 0),
        (257, 2, 7, 1),
        (8449, 2, 13, 1),
        (8604, 12, 2, 317),
        (32767, 10, 5, 0),
    ] {
        let mut labels: Vec<_> = (0..sigma).chain((0..2082).map(|i| i * 7 % sigma)).collect();
        for i in 0..labels.len() {
            let n = labels.len();
            labels.swap(i, (i * 19 + 187) % n);
        }
        let mut fold = Fold::dimensions(sigma, low, high).unwrap();
        assert!(t + fold.window() <= sigma);
        fold.pivot = t as u16;
        fold.first = labels.iter().filter(|&&p| p < t).count() as u32;
        fold.active = labels
            .iter()
            .filter(|&&p| (t..t + fold.window()).contains(&p))
            .count() as u32;
        for p in 0..sigma {
            assert_eq!(fold.label(fold.code(p)), p);
        }
        check(labels, sigma, fold);
    }
}

#[test]
fn choose_against_all_rectangular_prices_even_with_slack_lanes() {
    for sigma in 3usize..=29 {
        let b = width(sigma);
        let counts: Vec<_> = (0..sigma).map(|p| 1 + (p * 799 + 11) % 701).collect();
        let n = counts.iter().sum::<usize>();
        for mode in ["balanced", "multi"] {
            let cap = if mode == "balanced" { b } else { 8 };
            let v = |x: usize| 8 * (x.div_ceil(64) + x.div_ceil(512));
            let mut best = b * v(n);
            for j in 1..b {
                let k = 1 << j;
                for d in 1..=cap - j {
                    for lanes in 1..=k {
                        let width = sigma - k + lanes;
                        if lanes * (1 << d) < width {
                            continue;
                        }
                        for window in counts.windows(width) {
                            let h = window.iter().sum::<usize>();
                            best = best.min(j * v(n) + d * v(h) + 16);
                        }
                    }
                }
            }
            let labels = counts
                .iter()
                .enumerate()
                .flat_map(|(p, &c)| std::iter::repeat_n(p, c));
            let selected = Fold::choose(n, sigma, labels, mode, "off");
            let actual = selected.map_or(b * v(n), |f| {
                f.levels_low() * v(n) + f.depth as usize * v(f.active as usize) + 16
            });
            assert_eq!(best, actual, "sigma={sigma},mode={mode}");
        }
    }
}

#[test]
fn reject_unused_last_cell_even_with_recomputed_rank_samples() {
    // Nine labels, four low groups. The central seven labels occupy
    // two columns times four rows with the final cell left vacant.
    let mut fold = Fold::dimensions(9, 2, 2).unwrap();
    fold.pivot = 1;
    fold.first = 1;
    fold.active = 8;
    let profile = fold.header(SupportRanks::default());
    let encode = |last| {
        let mut codes = (0..9).map(|p| fold.code(p)).collect::<Vec<_>>();
        codes.push(last);
        let matrix = Matrix::compile(codes, 9, true, Some(fold));
        let marks = Bits::starts(10, 0..10);
        std::iter::once(&marks)
            .chain(&matrix.layers)
            .flat_map(|b| b.words.iter().chain(&b.samples))
            .flat_map(|word| word.to_le_bytes())
            .collect::<Vec<_>>()
    };
    let correct = encode(fold.code(2));
    let read = |bytes: &[u8], header, multi| {
        Fold::restore(&mut Decoder::Slice(bytes), 10, [10, 9], header, multi)
    };
    assert!(read(&correct, profile, true).is_ok());
    assert!(read(&correct, profile, false).is_err());
    assert!(read(&encode(2 + 3 * 4), profile, true).is_err());
    for end in 0..correct.len() {
        assert!(read(&correct[..end], profile, true).is_err());
    }
    for d in [0, 1, 2, 8, 15, 16, 255] {
        for j in [0, 1, 2, 4, 255] {
            if (j, d) == (2, 2) {
                continue;
            }
            let tag = (profile[0] & ((1 << 48) - 1)) | j << 48 | d << 56;
            assert!(read(&correct, [tag, profile[1]], true).is_err());
        }
    }
}
