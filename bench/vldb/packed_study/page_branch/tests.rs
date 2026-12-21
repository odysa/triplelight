use super::*;

fn measure(g: &Graph, cuts: &[usize]) -> (usize, usize, Vec<usize>) {
    let mut live = vec![0; g.n()];
    let mut start = 0;
    let mut runs = 0;
    let mut cap = 0;
    for j in 0..g.n() {
        if j + 1 < g.n() && g.at[j] < g.at[j + 1] && !cuts.contains(&j) {
            continue;
        }
        runs += 1;
        let mut body = 0;
        for i in start..=j {
            body += g.body[i + 1] - g.body[i];
            let width = 512 * (body.div_ceil(512) + (36 * (i + 1 - start)).div_ceil(512));
            if i < j {
                for x in &mut live[g.at[i]..g.at[i + 1]] {
                    *x += width;
                }
                cap = cap.max(width);
            } else if g.staged && start < j {
                live[g.at[i]] += width;
                cap = cap.max(width);
            }
        }
        start = j + 1;
    }
    (runs, cap, live)
}

fn verify(g: &Graph, rates: &[i128]) {
    let mut exact = g.n();
    let mut capacity = g.n();
    let mut priced = UNIT * g.n() as i128;
    let links: Vec<_> = (0..g.n() - 1).filter(|&i| g.at[i] < g.at[i + 1]).collect();
    for mask in 0..1usize << links.len() {
        let cuts: Vec<_> = links
            .iter()
            .enumerate()
            .filter_map(|(i, &d)| (mask >> i & 1 != 0).then_some(d))
            .collect();
        let (runs, cap, live) = measure(g, &cuts);
        if cap <= g.budget {
            capacity = capacity.min(runs);
            let score = UNIT * runs as i128
                + live
                    .iter()
                    .zip(rates)
                    .map(|(&u, h)| (u as i128 - g.budget as i128) * h)
                    .sum::<i128>();
            priced = priced.min(score);
        }
        if live.iter().all(|&v| v <= g.budget) {
            exact = exact.min(runs);
        }
    }
    let bound = dual::Bound::new(g, rates);
    assert_eq!(bound.evaluate(g, &g.clock[0], 0, 0), (capacity, priced));
    for mode in search::Mode::ALL {
        let plan = search::solve(g, &bound, mode, g.n() + 1, g.ends.len());
        assert_eq!(
            plan.best, exact,
            "{:?} {:?} {:?} {:?}",
            mode, g.at, g.body, g.staged
        );
        let (runs, _, live) = measure(g, &plan.cuts);
        assert_eq!(runs, exact);
        assert!(live.iter().all(|&v| v <= g.budget));
    }
}

#[test]
fn all_small_partitions() {
    let prices = [0, UNIT / 900, UNIT / 4021, UNIT / 617, UNIT / 8000];
    let mut checked = 0;
    for perm in 0..120usize {
        let mut order: Vec<_> = (0..5).collect();
        let mut code = perm;
        let at: Vec<_> = (1..=5)
            .rev()
            .map(|base| {
                let rank = code % base;
                code /= base;
                order.remove(rank)
            })
            .collect();
        for bits in 0..32 {
            let widths: Vec<_> = (0..5)
                .map(|i| if bits >> i & 1 == 0 { 22 } else { 727 })
                .collect();
            for staged in [false, true] {
                for pages in [2, 3, 4, 5] {
                    let g = Graph::new(at.clone(), widths.clone(), staged, pages * 512);
                    verify(&g, &prices);
                    checked += 1;
                }
            }
        }
    }
    assert_eq!(checked, 30720);
}

#[test]
fn multiway_pressure_with_random_prices() {
    let mut state = 175u64;
    let mut rand = || {
        state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
        (state >> 32) as usize
    };
    for _ in 0..512 {
        let n = 9;
        let chains = 1 + rand() % 4;
        let mut at: Vec<_> = (0..n).collect();
        let mut labels: Vec<usize> = (0..n).map(|_| rand() % chains).collect();
        labels[0] = 0;
        at.sort_by_key(|&t| labels[t]);
        let widths: Vec<_> = (0..n).map(|_| 22 + rand() % 1500).collect();
        let prices: Vec<_> = (0..n)
            .map(|_| (rand() % 8192) as i128 * (UNIT / 1_000_000))
            .collect();
        let budget = 512 * (1 + rand() % 12);
        for staged in [false, true] {
            verify(
                &Graph::new(at.clone(), widths.clone(), staged, budget),
                &prices,
            );
        }
    }
}
