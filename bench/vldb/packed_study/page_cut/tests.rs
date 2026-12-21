use super::*;

fn plain(g: &Graph, p: &Prices) -> i128 {
    let mut opt = vec![UNIT * g.len() as i128; g.len() + 1];
    opt[0] = 0;
    let mut previous: Vec<Option<i128>> = vec![None; g.len()];
    for s in 0..g.len() {
        let fixed = opt[s] + UNIT;
        opt[s + 1] = opt[s + 1].min(fixed);
        let mut stored = 0;
        let mut vacancy = 0;
        let mut old = None;
        let mut last = s;
        let mut body = g.total[s + 1] - g.total[s] - 36;
        for j in s + 1..g.len() {
            if g.at[j] < g.at[j - 1] {
                break;
            }
            let width = g.total[j + 1] - g.total[j];
            let held = body + 36 * (j - s);
            let resident = 512 * (body.div_ceil(512) + (36 * (j - s)).div_ceil(512));
            body += width - 36;
            let full = 512 * (body.div_ceil(512) + (36 * (j + 1 - s)).div_ceil(512));
            if (if g.staged { full } else { resident }) > SPACE {
                break;
            }
            last = j;
            let active = if p.rounded { resident } else { held };
            for time in g.at[j - 1]..g.at[j] {
                stored += active as i128 * i128::from(p.cuts[time]);
            }
            let h = held as i128;
            let x = width as i128;
            vacancy += 2 * h * (g.mass[j] - g.mass[j - 1])
                + ((g.total[j] - g.total[j - 1]) as i128).pow(2);
            let mut charge = stored + p.rate * (vacancy + h * h);
            if g.staged {
                let used = if p.rounded { full } else { held + width };
                charge += used as i128 * i128::from(p.cuts[g.at[j]]) + 2 * p.rate * x * (h + x);
            }
            if let Some(before) = old {
                let delta = charge - before;
                if let Some(earlier) = previous[j] {
                    assert!(delta <= earlier);
                }
                previous[j] = Some(delta);
            }
            old = Some(charge);
            opt[j + 1] = opt[j + 1].min(fixed + charge);
        }
        assert_eq!(last, g.last[s]);
    }
    opt[g.len()]
}

#[test]
fn interval_costs_and_monotonicity() {
    let mut state = 41u64;
    let mut next = || {
        state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
        state >> 32
    };
    for k in 0..64 {
        let n = 160;
        let mut times: Vec<u32> = (0..n as u32).collect();
        let chains = [1u32, 2, 3, 13][k % 4];
        times.sort_by_key(|t| (t % chains, t / chains));
        let mut bytes = Vec::new();
        let mut cuts = Vec::new();
        for time in times {
            bytes.extend_from_slice(&time.to_le_bytes());
            let sizes: [u16; 9] = [22, 27, 511, 512, 513, 6171, 6170, 476, 477];
            let body = if k % 8 < 4 {
                6167 + (next() % 5) as u16
            } else {
                sizes[next() as usize % 9]
            };
            bytes.extend_from_slice(&body.to_le_bytes());
            cuts.push(if k % 5 == 0 { 0 } else { next() % 8192 });
        }
        for staged in [false, true] {
            let graph = Graph::read(&bytes[..], n, staged);
            for rounded in [false, true] {
                let p = Prices {
                    cuts: cuts.clone(),
                    rate: if k % 3 == 0 {
                        0
                    } else {
                        (next() % 1000) as i128
                    },
                    rounded,
                };
                assert_eq!(plain(&graph, &p), partition::minimize(&graph, &p).0);
                Point::solve(&graph, &p);
            }
        }
    }
}
