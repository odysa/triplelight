//! Integer path price and a point alternative. Maximum-weight
//! matching has three possible neighbor shifts and one self edge.
//! A warm matching stays optimal at each successive integer price.
use super::{Links, Neighbors, Report, NONE};

#[derive(Debug, Default)]
pub struct Balance {
    /// Minimum of residual points plus h per chain for h=1,..,toll.
    pub costs: Vec<usize>,
    pub chains: usize,
    pub points: usize,
    pub phases: usize,
}

struct Dual {
    send: Vec<u16>,
    receive: Vec<u16>,
    price: u16,
}

impl Dual {
    // At level 0 only ordinary edges exist. At later levels the
    // price-1 identity represents one cell stored as a residual.
    fn tight(&self, near: &Neighbors) -> Neighbors<4> {
        let mut rows = Vec::with_capacity(near.0.len());
        for (i, options) in near.0.iter().enumerate() {
            let mut row = [NONE; 4];
            for (d, &j) in options.iter().enumerate() {
                if j != NONE && self.send[i] + self.receive[j] == self.price {
                    row[d] = j;
                }
            }
            if 1 + self.send[i] + self.receive[i] == self.price {
                row[3] = i;
            }
            rows.push(row);
        }
        Neighbors(rows)
    }

    fn raise(&mut self, matching: &Links, reached: &[usize]) {
        // The final alternating forest gives a minimum vertex cover.
        // Reachable right vertices are matched to reachable left ones.
        let mut step = 0;
        for (i, &d) in reached.iter().enumerate() {
            if d == NONE {
                self.send[i] += 1;
            } else if matching.next[i] != NONE {
                self.receive[matching.next[i]] += 1;
            } else {
                continue;
            }
            step += 1;
        }
        assert_eq!(step, matching.savings);
        self.price += 1;
    }

    fn verify(&self, near: &Neighbors, slots: &[usize]) {
        let h = self.price;
        let n = near.0.len();
        let mut used = vec![false; n];
        for i in 0..n {
            for &j in &near.0[i] {
                assert!(j == NONE || self.send[i] + self.receive[j] >= h);
            }
            assert!(self.send[i] + self.receive[i] >= h - 1);
            let j = slots[i];
            if j >= n {
                assert_eq!(self.send[i], 0);
            } else {
                assert!(j == i || near.0[i].contains(&j));
                assert!(!std::mem::replace(&mut used[j], true));
                assert_eq!(self.send[i] + self.receive[j], h - u16::from(j == i));
            }
        }
        assert!(self.receive.iter().zip(&used).all(|(&y, &b)| y == 0 || b));
    }
}

pub(super) fn solve(near: Neighbors, toll: u8, work: &mut Report) -> (Links, Balance) {
    let n = near.0.len();
    let mut certificate = Dual {
        send: vec![0; n],
        receive: vec![0; n],
        price: 0,
    };
    let mut summary = Balance::default();
    let mut cost = 0;
    let mut matching = Links::empty(n);
    // Augment without releasing any previously matched vertex. This
    // preserves coverage of all positive dual values, even across ties.
    loop {
        let reached = certificate.tight(&near).complete(&mut matching, work);
        certificate.raise(&matching, &reached);
        cost += n - matching.savings;
        summary.costs.push(cost);
        if certificate.price == u16::from(toll) {
            break;
        }
    }
    certificate.verify(&near, &matching.next);
    for (i, j) in matching.next.iter_mut().enumerate() {
        if *j == i {
            *j = NONE;
            matching.previous[i] = NONE;
            matching.savings -= 1;
        }
    }
    (matching, summary)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn resetting_a_tight_matching_can_miss_positive_vertices() {
        let mut count = 0;
        let mut first = None;
        for mask in 0..65536u32 {
            let cells: Vec<_> = (0..16)
                .filter(|i| mask & (1 << i) != 0)
                .map(|i| [i / 4, i % 4])
                .collect();
            let n = cells.len();
            let mut dual = Dual {
                send: vec![0; n],
                receive: vec![0; n],
                price: 0,
            };
            let mut work = Report::default();
            let near = Neighbors::new(&cells, &mut work);
            for h in 1..=5 {
                let mut fresh = Links::empty(n);
                let reached = dual.tight(&near).complete(&mut fresh, &mut work);
                dual.raise(&fresh, &reached);
                if (0..n).any(|i| {
                    (dual.send[i] > 0 && fresh.next[i] == NONE)
                        || (dual.receive[i] > 0 && fresh.previous[i] == NONE)
                }) {
                    count += 1;
                    first.get_or_insert((mask, h));
                }
            }
            super::super::mixed(&cells, 5, |_| {}, |_| {});
        }
        assert_eq!(count, 1304);
        assert_eq!(first, Some((741, 4)));
    }
}
