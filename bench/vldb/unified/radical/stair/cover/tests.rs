use super::*;

fn occupied(width: usize, mask: usize) -> Vec<Cell> {
    (0..width * width)
        .filter(|&i| mask & 1 << i != 0)
        .map(|i| [i / width, i % width])
        .collect()
}

fn direction(a: Cell, b: Cell) -> Option<usize> {
    if a[0] > b[0] || a[1] > b[1] {
        return None;
    }
    match (b[0] - a[0], b[1] - a[1]) {
        (0, 1) => Some(0),
        (1, 0) => Some(1),
        (1, 1) => Some(2),
        _ => None,
    }
}

// Augment one vertex at a time. Build all comparisons independently
// of the packed planner and never use its directional joins.
fn cardinality(cells: &[Cell], excluded: Option<usize>) -> usize {
    fn visit(
        i: usize,
        cells: &[Cell],
        excluded: Option<usize>,
        old: &mut [usize],
        used: &mut u32,
    ) -> bool {
        for j in i + 1..cells.len() {
            let Some(d) = direction(cells[i], cells[j]) else {
                continue;
            };
            if *used & 1 << j != 0 || excluded == Some(d) {
                continue;
            }
            *used |= 1 << j;
            if old[j] == NONE || visit(old[j], cells, excluded, old, used) {
                old[j] = i;
                return true;
            }
        }
        false
    }
    let mut old = vec![NONE; cells.len()];
    (0..cells.len())
        .filter(|&i| visit(i, cells, excluded, &mut old, &mut 0))
        .count()
}

fn ordered(cells: &[Cell], paths: &[Vec<Cell>]) {
    let mut all: Vec<_> = paths.iter().flatten().copied().collect();
    all.sort_unstable();
    assert_eq!(all, cells);
    for (i, path) in paths.iter().enumerate() {
        assert!(!path.is_empty());
        assert!(path.windows(2).all(|z| direction(z[0], z[1]).is_some()));
        for a in path {
            for b in paths[i + 1..].iter().flatten() {
                if a[0] == b[0] {
                    assert!(a[1] < b[1]);
                }
                if a[1] == b[1] {
                    assert!(a[0] > b[0]);
                }
            }
        }
    }
}

#[test]
fn every_four_by_four_graph_has_the_exact_joint_order_and_cardinality() {
    let mut gaps = 0;
    let mut phases = 0;
    let mut largest = (0, 0);
    for mask in 0..1 << 16 {
        let cells = occupied(4, mask);
        let mut paths = Vec::new();
        let b = emit(&cells, Method::Exact, |p| paths.push(p.to_vec()));
        ordered(&cells, &paths);
        let optimum = cardinality(&cells, None);
        assert_eq!(b.chains, paths.len());
        assert_eq!(b.chains, cells.len() - optimum);
        for (d, &savings) in b.pair_savings.iter().enumerate() {
            assert_eq!(savings, cardinality(&cells, Some(d)));
        }
        assert!(3 * b.filled >= 2 * optimum);
        assert!(b.filled <= optimum);
        gaps += usize::from(b.filled < optimum);
        phases = phases.max(b.phases);
        if optimum - b.filled > largest.0 {
            largest = (optimum - b.filled, mask);
        }
    }
    assert!(gaps > 0 && phases > 0);
    println!("graphs=65536 strict={gaps} phases={phases} largest={largest:?}");
}

fn all_covers(cells: &[Cell], links: &mut Links, i: usize) -> u64 {
    if i == cells.len() {
        let order = links.starts(cells, &mut Report::default());
        let paths: Vec<Vec<Cell>> = order
            .into_iter()
            .map(|mut x| {
                let mut path = Vec::new();
                while x != NONE {
                    path.push(cells[x]);
                    x = links.next[x];
                }
                path
            })
            .collect();
        ordered(cells, &paths);
        return 1;
    }
    let mut count = all_covers(cells, links, i + 1);
    for j in i + 1..cells.len() {
        if links.previous[j] == NONE && direction(cells[i], cells[j]).is_some() {
            links.next[i] = j;
            links.previous[j] = i;
            links.savings += 1;
            count += all_covers(cells, links, i + 1);
            links.next[i] = NONE;
            links.previous[j] = NONE;
            links.savings -= 1;
        }
    }
    count
}

#[test]
fn simultaneous_order_survives_every_three_by_three_partition() {
    let mut n = 0;
    for mask in 0..1 << 9 {
        let cells = occupied(3, mask);
        n += all_covers(&cells, &mut Links::empty(cells.len()), 0);
    }
    println!("covers={n}");
    assert!(n > 512);
}

#[test]
fn exact_diagonal_and_corner_paths() {
    for n in [0, 1, 2, 4096] {
        for steps in [vec![[1, 1]], vec![[0, 1], [1, 0], [1, 1]]] {
            let mut x = [0; 2];
            let points: Vec<_> = steps
                .into_iter()
                .cycle()
                .take(n)
                .map(|d| {
                    x = [x[0] + d[0], x[1] + d[1]];
                    x
                })
                .collect();
            let a = emit(&points, Method::Pair, |_| {});
            let b = emit(&points, Method::Exact, |p| assert_eq!(p, points));
            assert_eq!(b.chains, usize::from(n > 0));
            assert!(a.chains >= b.chains);
        }
    }
}

#[test]
fn two_interleaved_paths_defeat_all_three_seeds() {
    for r in (1..=60).chain([100, 2000]) {
        let mut cells = Vec::new();
        for i in 0..r {
            let j = 2 * i;
            cells.extend([
                [j, j],
                [j, j + 1],
                [j + 1, j + 1],
                [j + 1, j],
                [j + 2, j + 1],
                [j + 3, j + 1],
            ]);
        }
        cells.sort_unstable();
        let seeded = emit(&cells, Method::Pair, |_| {});
        let exact = emit(&cells, Method::Exact, |_| {});
        assert_eq!(seeded.chains, r + 1);
        assert_eq!(exact.chains, 2);
    }
}

// Enumerate all legal paths from the lexicographically first
// remaining cell, or pay for a residual there. No matching involved.
fn by_budget(cells: &[Cell]) -> Vec<usize> {
    let n = cells.len();
    let mut best = vec![vec![n + 1; n + 1]; 1 << n];
    best[0][0] = 0;
    for bits in 1usize..1 << n {
        let first = bits.trailing_zeros() as usize;
        let rest = bits ^ (1 << first);
        for k in 0..=n {
            best[bits][k] = 1 + best[rest][k];
        }
        let mut stack = vec![(first, rest)];
        while let Some((u, left)) = stack.pop() {
            for k in 1..=n {
                best[bits][k] = best[bits][k].min(best[left][k - 1]);
            }
            for v in u + 1..n {
                if left & (1 << v) != 0 && direction(cells[u], cells[v]).is_some() {
                    stack.push((v, left ^ (1 << v)));
                }
            }
        }
    }
    best.pop().unwrap()
}

#[test]
fn every_short_partition_with_point_escape() {
    let mut budgets = 0;
    let mut gap = 0;
    let mut example = None;
    for mask in 0..512 {
        let cells = occupied(3, mask);
        let frontier = by_budget(&cells);
        let mut expected = Vec::new();
        for h in 1..=9 {
            let optimum = frontier
                .iter()
                .enumerate()
                .map(|(k, &r)| r + h * k)
                .min()
                .unwrap();
            expected.push(optimum);
            let mut fixed = 0;
            emit(&cells, Method::Exact, |p| fixed += p.len().min(h));
            let mut long = Vec::new();
            let mut singles = Vec::new();
            let result = mixed(
                &cells,
                h as u8,
                |p| long.push(p.to_owned()),
                |p| singles.extend_from_slice(p),
            );
            assert!(long.iter().all(|p| p.len() >= h));
            let mut all: Vec<_> = long.iter().flatten().copied().collect();
            let mut expected_long = all.clone();
            expected_long.sort_unstable();
            ordered(&expected_long, &long);
            all.extend_from_slice(&singles);
            all.sort_unstable();
            assert_eq!(all, cells);
            assert_eq!(result.costs, expected);
            assert_eq!(result.chains, long.len());
            assert_eq!(result.points, singles.len());
            assert_eq!(long.len() * h + singles.len(), expected[h - 1]);
            assert!(fixed >= expected[h - 1]);
            let prior = if h == 1 { 0 } else { expected[h - 2] };
            assert_eq!(optimum - prior, result.chains);
            assert_eq!(frontier[result.chains], result.points);
            gap += usize::from(fixed > expected[h - 1]);
            if fixed > expected[h - 1] && example.is_none() {
                example = Some((mask, h, fixed, expected[h - 1]));
            }
        }
        for (k, &r) in frontier.iter().enumerate() {
            let price = expected
                .iter()
                .enumerate()
                .map(|(h, &c)| c.saturating_sub((h + 1) * k))
                .max()
                .unwrap();
            assert_eq!(r, price);
            budgets += 1;
        }
    }
    println!("weighted=4608 budgets={budgets} gap={gap} example={example:?}");
    assert_eq!(gap, 215);
    assert_eq!(example, Some((15, 2, 4, 3)));
    assert_eq!(budgets, 2816);
}
