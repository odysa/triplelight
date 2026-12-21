//! All monotone terminal frontiers. Every raw coordinate pair and
//! every projected coordinate pair are independent starting positions.

#[derive(Default, Debug)]
pub struct Totals {
    pub frontiers: u64,
    pub lifted: u64,
    pub starts: u64,
    pub faster: u64,
    pub slower: u64,
    pub raw_free: u64,
    pub projected_free: u64,
    pub initial_skip: u64,
    pub one_end: u64,
}

/// For a deletion map retain the last raw cut before each kept
/// event, plus the very last raw cut. This also enumerates every
/// strictly increasing integer lift ending at the raw tape length.
fn lifts(n: usize) -> Vec<Vec<usize>> {
    (0..1usize << n)
        .map(|mask| {
            (0..n)
                .filter(|&i| mask & (1 << i) != 0)
                .chain([n])
                .collect::<Vec<_>>()
        })
        .collect()
}

fn settle(height: &[usize], f: &[usize], r: &[usize], i: usize, j: usize) -> usize {
    let mut cost = 0;
    while r[j + cost] < height[f[i + cost]] {
        cost += 1;
    }
    cost
}

fn compare(height: &[usize], m: usize, counts: &mut Totals) {
    let n = height.len() - 1;
    let f = (0..=n).collect::<Vec<_>>();
    let r = (0..=m).collect::<Vec<_>>();
    let mut old = Vec::new();
    for a in 0..=n {
        for b in 0..=m {
            let d = settle(height, &f, &r, a, b);
            old.push((a, b, d));
        }
    }
    counts.frontiers += 1;
    let right = lifts(m);
    for x in lifts(n) {
        for y in &right {
            counts.lifted += 1;
            counts.initial_skip += u64::from(x[0] > 0 || y[0] > 0);
            for i in 0..x.len() {
                for j in 0..y.len() {
                    let k = settle(height, &x, y, i, j);
                    let (up, down) = (x[i + k], y[j + k]);
                    counts.one_end += u64::from(k > 0 && ((up == n) != (down == m)));
                    for &(a, b, d) in &old {
                        let start = a.saturating_sub(x[i]) + b.saturating_sub(y[j]);
                        let end = (a + d).saturating_sub(up) + (b + d).saturating_sub(down);
                        assert!(
                            k + end <= d + start,
                            "h={height:?}, x={x:?}, y={y:?}, ({a},{b}) vs ({i},{j})"
                        );
                        counts.starts += 1;
                        counts.faster += u64::from(k < d);
                        counts.slower += u64::from(k > d);
                        counts.raw_free += u64::from(d == 0 && k > 0);
                        counts.projected_free += u64::from(k == 0 && d > 0);
                    }
                }
            }
        }
    }
}

/// h[a] is the first decisive target coordinate given source
/// coordinate a. Upward closure is equivalent to decreasing h.
fn enumerate(height: &mut [usize], m: usize, i: usize, max: usize, counts: &mut Totals) {
    if i + 1 == height.len() {
        height[i] = 0;
        compare(height, m, counts);
        return;
    }
    for y in 0..=max {
        height[i] = y;
        enumerate(height, m, i + 1, y, counts);
    }
}

pub fn check() -> Totals {
    let mut totals = Totals::default();
    for n in 0..=4 {
        for m in 0..=4 {
            enumerate(&mut vec![0; n + 1], m, 0, m, &mut totals);
        }
    }
    // Sum of binomial(n+m,n) over n,m <= 4.
    assert_eq!(totals.frontiers, 251);
    assert!(
        totals.raw_free > 0
            && totals.projected_free > 0
            && totals.initial_skip > 0
            && totals.one_end > 0
    );
    totals
}

/// Identity lifts preserve every raw positive under an earlier
/// first-cell answer. Without the converse the saved round can
/// remove useful progress from two independent follow-up requests.
pub fn one_way(h: usize) {
    assert!(h > 1);
    let cost = |early| {
        let mut spent = 0;
        let mut left = [0usize; 2];
        let mut right = [0usize; 2];
        for (i, j) in [(0, 0), (0, 1), (1, 0)] {
            let decided = |x: usize, y: usize| {
                if x == h + 1 || y == h + 1 {
                    return true;
                }
                match (i, j) {
                    (0, 0) => x.min(y) >= if early { 1 } else { h },
                    (0, 1) => x >= h,
                    (1, 0) => y >= h,
                    _ => unreachable!(),
                }
            };
            while !decided(left[i], right[j]) {
                left[i] += 1;
                right[j] += 1;
                spent += 1;
            }
        }
        spent
    };
    assert_eq!(cost(false), h);
    assert_eq!(cost(true), 2 * h - 1);
}
