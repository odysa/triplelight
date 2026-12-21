use super::{Coverage, Triple, ARITY};

fn direct(rows: &[Triple], k: usize, base: u64, lo: usize, hi: usize) -> bool {
    let mut width = 1;
    while width <= hi - lo {
        let spans: Vec<_> = (lo..=hi - width)
            .filter(|i| (base + *i as u64).is_multiple_of(width as u64))
            .filter_map(|i| {
                let block = &rows[k * i..((i + width) * k).min(rows.len())];
                let a = block.iter().map(|r| r[2]).min().unwrap();
                let b = block.iter().map(|r| r[2]).max().unwrap();
                (a < b).then_some((a, b))
            })
            .collect();
        for &(x, _) in &spans {
            if spans.iter().filter(|&&(a, b)| a <= x && x <= b).count() > 2 {
                return false;
            }
        }
        width *= ARITY;
    }
    true
}

#[test]
fn all_closed_interval_types_and_all_ranges_match_direct_overlap() {
    let high = u64::MAX;
    let intervals = [[0, 0], [0, 2], [0, high], [2, 2], [2, high], [high, high]];
    for mut code in 0..6usize.pow(5) {
        let mut rows = vec![];
        for i in 0..5 {
            let [a, b] = intervals[code % 6];
            rows.extend([[0, i, a], [1, i, b]]);
            code /= 6;
        }
        let profile = Coverage::new(&rows, 2, 0);
        for end in 1..=5 {
            for start in 0..end {
                assert_eq!(profile.direct(start..end), direct(&rows, 2, 0, start, end));
            }
        }
    }
}

#[test]
fn alternating_constant_strips_force_interior_page_boundaries() {
    let rows: Vec<_> = (0..260u64).map(|i| [i, i, i % 2]).collect();
    for base in [0, 1, 63, 64, 129, u64::MAX - 511] {
        let profile = Coverage::new(&rows, 1, base);
        for lo in 0..=65 {
            for hi in [190, 191, 192, 193, 254, 255, 256, 257, 260] {
                assert_eq!(profile.direct(lo..hi), direct(&rows, 1, base, lo, hi));
            }
        }
    }
    let aligned = Coverage::new(&rows, 1, 0);
    assert!(aligned.direct(0..191));
    assert!(!aligned.direct(0..192));
    assert!(aligned.direct(1..192));
}

#[test]
fn reverse_subranges_restrict_the_original_alignment() {
    let rows: Vec<_> = (0..196u64).map(|i| [i, i / 7, (i / 5) % 2]).collect();
    let p = Coverage::new(&rows, 3, 21);
    let (a, b) = (4, 60);
    for backwards in [false, true] {
        let view = p.view(a..b, backwards);
        for j in 1..=b - a {
            let direct = |i, end| {
                if backwards {
                    p.direct(b - end..b - i)
                } else {
                    p.direct(a + i..a + end)
                }
            };
            let (i, c) = view.price(0, j);
            assert_eq!(i, (0..j).find(|&i| direct(i, j)).unwrap());
            assert_eq!(
                view.reach(j - 1),
                (j..=b - a).rev().find(|&end| direct(j - 1, end)).unwrap()
            );
            let range = if backwards {
                b - j..b - i
            } else {
                a + i..a + j
            };
            let expected: u128 = range
                .map(|x| {
                    let strip = &rows[3 * x..3 * x + 3];
                    strip
                        .iter()
                        .map(|r| r[1])
                        .collect::<std::collections::BTreeSet<_>>()
                        .len() as u128
                })
                .sum();
            assert_eq!(c, expected);
        }
    }
}
