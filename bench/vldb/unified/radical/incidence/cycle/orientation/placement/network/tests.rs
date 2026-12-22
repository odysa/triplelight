use super::*;

fn check(lines: &[Vec<usize>], gains: &[u64]) -> Result {
    let cap = lines.iter().flatten().copied().max().map_or(0, |v| v + 1);
    let n = lines
        .len()
        .max(lines.iter().map(Vec::len).sum::<usize>().div_ceil(2));
    let mut model = Closure::new(n, cap);
    for (i, &g) in gains.iter().enumerate() {
        model.offer(i, g, &lines[i]);
    }
    let solved = model.solve(false);
    let (mut best, mut chosen) = (0, 0);
    for mask in 0usize..(1 << gains.len()) {
        let mut value = 0;
        let mut paid = 0usize;
        for (i, &g) in gains.iter().enumerate() {
            if mask & (1 << i) != 0 {
                value += g;
                for &a in &lines[i] {
                    paid |= 1 << a;
                }
            }
        }
        let debit = LINE_PRICE * u64::from(paid.count_ones());
        if value < debit {
            continue;
        }
        let profit = value - debit;
        if profit > best {
            best = profit;
            chosen = mask;
        } else if profit == best {
            chosen &= mask;
        }
    }
    assert_eq!(solved.gain, best);
    assert_eq!(solved.tags[0], chosen as u64);
    assert_eq!(solved.chosen, chosen.count_ones() as usize);
    assert!(solved.separate <= solved.gain);
    assert_eq!(solved.capacity, Closure::ceiling(n, cap));
    solved
}

#[test]
fn joint_writes_and_exact_ties() {
    let lines = [vec![0], vec![0]];
    let x = check(&lines, &[96, 96]);
    assert_eq!((x.gain, x.separate), (48, 0));
    assert_eq!(check(&lines, &[72, 72]).chosen, 0);
    let y = check(
        &[vec![0], vec![0, 1], vec![1, 2], vec![2]],
        &[230, 128, 128, 128],
    );
    assert_eq!(y.chosen, 4);
}

#[test]
fn all_three_groups_two_lines() {
    let gains = [0, 72, 144, 150, 288, 289];
    for mask in 0..64 {
        let lines: Vec<Vec<usize>> = (0..3)
            .map(|i| (0..2).filter(|l| mask & (1 << (2 * i + l)) != 0).collect())
            .collect();
        for a in gains {
            for b in gains {
                for c in gains {
                    check(&lines, &[a, b, c]);
                }
            }
        }
    }
}
