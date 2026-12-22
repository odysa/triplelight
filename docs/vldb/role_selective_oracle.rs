// Validate the three budgets by directly simulating probes and enumerating
// feasible roots on every interval. The raw Dynamic/Finger price function is
// reused from the independent interval program.

fn clipped(n: usize, m: usize, y: usize) -> i16 {
    if y <= 1 || y >= 2 * m - 1 {
        return price(m, y);
    }
    let shift = n - m;
    let x = y + 2 * shift;
    let (mut left, mut right, mut cost) = (1, n - 1, 2);
    while left < right {
        let pivot = (left + right) / 2;
        if pivot <= shift {
            left = pivot + 1;
            continue;
        }
        cost += 1;
        match x.cmp(&(2 * pivot + 1)) {
            std::cmp::Ordering::Less => right = pivot,
            std::cmp::Ordering::Greater => left = pivot + 1,
            std::cmp::Ordering::Equal => break,
        }
    }
    cost
}

fn possible(n: usize, m: usize, extra: i16, low: i16) -> bool {
    let mut slack = [[0i16; 129]; 129];
    let mut key = [0i16; 128];
    let budget = |y: usize| {
        price(n, y + 2 * (n - m))
            .min(price(m, y) + 2)
            .min(clipped(n, m, y) + extra)
            .min(if y == 1 { low } else { 128 })
    };
    for i in (0..=m).rev() {
        slack[i][i] = budget(2 * i);
        if i < m {
            key[i] = budget(2 * i + 1);
        }
        for j in i + 1..=m {
            let mut best = i16::MIN;
            for h in i..j {
                let free = key[h].min(slack[i][h]).min(slack[h + 1][j]);
                best = best.max(free - 1);
            }
            slack[i][j] = best;
        }
    }
    slack[0][m] >= 0
}

fn main() {
    let mut out = Vec::new();
    for n in 3..=128 {
        for m in 3..=n {
            let (extra, low) = (0..=2)
                .flat_map(|k| (1..=3).map(move |lo| (k, lo)))
                .find(|&(k, lo)| possible(n, m, k, lo))
                .expect("comparison contract");
            out.push(extra as u8);
            out.push(low as u8);
        }
    }
    io::stdout().write_all(&out).unwrap();
}
