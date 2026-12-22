use super::*;
#[test]
fn empty() {
    let mut search = Search::price(&[], &[]).unwrap();
    let plan = search.choose(&[], 0, "all").unwrap().unwrap();
    let (db, _) = Image::build(&[], plan);
    let db = Image::open(&db.encode(), 0).unwrap();
    assert_eq!(db.validate(&[], &[], 0).unwrap(), 0);
}

fn lanes(spec: &[(usize, usize)]) -> Vec<u32> {
    let mut p = Vec::new();
    for &(width, period) in spec {
        let base = p.len();
        for i in 0..width * period {
            p.push((base + (i + width) % (width * period)) as u32);
        }
    }
    p
}

const ARMS: [&str; 14] = [
    "raw-posting",
    "raw-subject",
    "raw-mixed",
    "raw-dual",
    "aligned-posting",
    "aligned-subject",
    "aligned-mixed",
    "aligned-dual",
    "variable-posting",
    "variable-subject",
    "variable-mixed",
    "variable-dual",
    "single",
    "all",
];

fn replay(p: &[u32], mass: &[[u32; 2]], cap: usize, mode: &str) -> Option<(u64, usize)> {
    let mut search = Search::price(p, mass).unwrap();
    let plan = search.choose(p, cap, mode).unwrap()?;
    let forecast = plan.score();
    let bill = plan.shape.bytes();
    let (db, _) = Image::build(p, plan);
    let bytes = db.encode();
    assert_eq!(bytes.len(), bill + 32);
    assert!(bill <= cap);
    if bill != 0 {
        assert!(Image::open(&bytes, bill - 1).is_err());
    }
    let db = Image::open(&bytes, cap).unwrap();
    db.validate(p, mass, forecast).unwrap_or_else(|e| {
        panic!(
            "{} {mode} {cap} {:?} forecast={forecast} p={p:?}",
            e, db.shape
        )
    });
    assert!(db.lookup(p.len(), false, &mut 0).is_err());
    Some((forecast, bill))
}

#[test]
fn counterexample_to_linear_pricing() {
    let p = lanes(&[(3, 16)]);
    let mut mass = vec![[0; 2]; p.len()];
    mass[0][0] = 3;
    mass[1][1] = 4;
    mass[2][0] = 3;
    for k in 1..=3 {
        let size = 12 + 128 * k + 8;
        assert_eq!(
            replay(&p, &mass, size, "variable-mixed"),
            Some((320 + [4, 3, 0][k - 1] * 60, size))
        );
    }
}

#[test]
fn arithmetic_split_loses_to_duplicate_successors() {
    let p = lanes(&[(64, 16)]);
    let mass: Vec<_> = (0..p.len())
        .map(|i| if i % 64 < 32 { [0, 1] } else { [1, 0] })
        .collect();
    assert_eq!(replay(&p, &mass, 63, "all"), None);
    assert_eq!(replay(&p, &mass, 127, "all"), Some((34 * 1024, 64)));
    assert_eq!(replay(&p, &mass, 136, "single"), Some((12 * 1024, 136)));
    assert_eq!(replay(&p, &mass, 128, "all"), Some((4 * 1024, 128)));
}

#[test]
fn long_cycles_and_nonuniform_tail_gaps() {
    for period in 1..=97 {
        let p = lanes(&[(1, 1), (3, period), (5, 17), (1, 2)]);
        for regime in 0..=3 {
            let mass: Vec<_> = (0..p.len())
                .map(|i| match regime {
                    0 => [0, 1],
                    1 => [1, 0],
                    2 => [(i % 5) as u32, (i % 3) as u32],
                    _ => {
                        if i % 7 < 3 {
                            [0, 7]
                        } else {
                            [3, 0]
                        }
                    }
                })
                .collect();
            for arm in ARMS {
                assert!(replay(&p, &mass, usize::MAX, arm).is_some());
            }
        }
    }
}

#[test]
fn every_weighted_mark_boundary() {
    let p = lanes(&[(1, 65), (1, 16)]);
    for i in 0..p.len() {
        for role in 0..2 {
            let mut mass = vec![[0; 2]; p.len()];
            mass[i][role] = u32::MAX;
            for arm in ["raw-mixed", "raw-posting", "raw-subject", "variable-mixed"] {
                assert!(replay(&p, &mass, usize::MAX, arm).is_some());
            }
        }
    }
}

#[test]
fn malformed_inputs() {
    for p in [&[1, 1, 2][..], &[2, 0], &[0, 0, 1], &[1, 0, 0]] {
        assert!(Search::price(p, &vec![[0; 2]; p.len()]).is_err());
    }
    assert!(Search::price(&[0], &[]).is_err());
    assert!(Search::price(&[1, 0], &[[u32::MAX, 1], [0, 0]]).is_err());
    assert!(Search::price(&[0, 1], &[[u32::MAX, 0], [1, 0]]).is_err());
    let mut search = Search::price(&[0], &[[0; 2]]).unwrap();
    assert!(search.choose(&[0], 100, "unknown").is_err());
}

#[test]
fn every_one_bit_change_is_rejected_or_answers_exactly() {
    let p = lanes(&[(3, 17), (1, 3)]);
    let mass = vec![[1, 4]; p.len()];
    for arm in ["variable-mixed", "aligned-dual"] {
        let mut search = Search::price(&p, &mass).unwrap();
        let plan = search.choose(&p, 100_000, arm).unwrap().unwrap();
        let score = plan.score();
        let (db, _) = Image::build(&p, plan);
        let mut bytes = db.encode();
        for i in 0..bytes.len() {
            assert!(Image::open(&bytes[..i], 100_000).is_err());
        }
        for i in 0..bytes.len() * 8 {
            bytes[i / 8] ^= 1 << (i % 8);
            if let Ok(db) = Image::open(&bytes, 100_000) {
                if db.validate(&p, &mass, score).is_ok() {
                    for (x, &y) in p.iter().enumerate() {
                        assert_eq!(db.lookup(x, false, &mut 0).unwrap(), y as usize);
                    }
                }
            }
            bytes[i / 8] ^= 1 << (i % 8);
        }
        bytes.push(0);
        assert!(Image::open(&bytes, 100_000).is_err());
    }
}

// Full independent enumeration on tiny, unmarked permutations. Cut
// masks are on physical slots. No chain or sample discovery is used.
fn brute(p: &[u32], mass: &[[u32; 2]]) -> Vec<(usize, u64)> {
    let n = p.len();
    let mut possible = Vec::new();
    for code in 0usize..1 << (n - 1) {
        let cut = |i: usize| i == 0 || code & (1 << (i - 1)) != 0;
        let valid = (0..n).all(|i| {
            let j = p[i] as usize;
            cut(i) == cut(j) && (cut(i) || p[i - 1] + 1 == p[i])
        });
        if !valid {
            continue;
        }
        let mut seen = vec![false; n];
        let mut score = 0;
        for x in 0..n {
            if !cut(x) || seen[x] {
                continue;
            }
            let mut cur = x;
            let (mut len, mut f, mut b) = (0, 0, 0);
            loop {
                len += 1;
                seen[cur] = true;
                let mut j = cur;
                loop {
                    f += mass[j][0] as u64;
                    b += mass[j][1] as u64;
                    j += 1;
                    if j == n || cut(j) {
                        break;
                    }
                }
                cur = p[cur] as usize;
                if cur == x {
                    break;
                }
            }
            score += 28 * (f + b) + 4 * (f + len * b).min(len * f + b);
        }
        possible.push((20 + 8 * (code.count_ones() as usize + 1), score));
    }
    possible
}

fn exhaustive(p: &mut [u32], position: usize) {
    if position < p.len() {
        for other in position..p.len() {
            p.swap(position, other);
            exhaustive(p, position + 1);
            p.swap(position, other);
        }
        return;
    }
    let mass: Vec<_> = p
        .iter()
        .enumerate()
        .map(|(i, &y)| [(i as u32 * 7 + y) % 4, (y * 3 + 5) % 7])
        .collect();
    let options = brute(p, &mass);
    for r in 1..=p.len() {
        let cap = 20 + 8 * r;
        let best = options
            .iter()
            .filter(|(size, _)| *size <= cap)
            .map(|&(size, v)| (v, size))
            .min();
        assert_eq!(best, replay(p, &mass, cap, "variable-mixed"));
    }
    for arm in ARMS {
        assert!(replay(p, &mass, usize::MAX, arm).is_some());
    }
}

#[test]
fn every_permutation_through_seven_every_variable_cap() {
    for n in 1..=7 {
        exhaustive(&mut (0..n).collect::<Vec<_>>(), 0);
    }
}

#[test]
fn interleaved_run_starts_and_residue() {
    let p = lanes(&[(2, 17), (15, 3), (1, 3), (53, 1), (4, 33)]);
    let mass: Vec<_> = (0..p.len())
        .map(|i| if i % 2 == 0 { [8, 0] } else { [1, 5] })
        .collect();
    let mut best = u64::MAX;
    for cap in (0..2400).step_by(4) {
        if let Some((cost, _)) = replay(&p, &mass, cap, "variable-mixed") {
            assert!(cost <= best);
            best = cost;
        }
    }
    assert!(best < u64::MAX);
}

#[test]
fn upper_bound_on_segmentation_work_is_enforced() {
    let p = lanes(&[(2048, 2)]);
    let mass: Vec<_> = (0..p.len())
        .map(|i| if i % 2 == 0 { [1, 0] } else { [0, 1] })
        .collect();
    let mut search = Search::price(&p, &mass).unwrap();
    assert!(search.choose(&p, 100_000, "variable-mixed").is_err());
    assert!(replay(&p, &mass, 64, "all").is_some());
    assert!(replay(&p, &mass, 100_000, "all").is_some());
}
