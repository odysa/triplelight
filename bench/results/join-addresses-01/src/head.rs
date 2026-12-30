//! Standalone first-slot certificate. The input columns are in object order.
//! This reference does not call the guard or rank tree, construct a
//! representative, or scan an arbitrary realization.
use crate::Column;
#[derive(Default)]
pub struct Head {
    by_degree: Vec<usize>,
    by_count: Vec<usize>,
    deadlines: Vec<usize>,
    available: Vec<usize>,
}

#[derive(Debug)]
pub struct First {
    pub choices: usize,
    pub least_key: u32,
    pub minimum: [u32; 2],
    pub block_min: [u32; 2],
}

impl Head {
    // The row projection is a unit-job scheduling problem. U[c] bounds
    // the number of selected labels whose frequency is at most c.
    fn quotas(&mut self, rows: &[u32], cols: &[Column]) {
        let (r, m) = (rows.len(), cols.len());
        self.by_degree.clear();
        self.by_degree.resize(m + 1, 0);
        self.by_count.clear();
        self.by_count.resize(r + 1, 0);
        for &d in &rows[1..] {
            self.by_degree[d as usize] += 1;
        }
        for c in cols {
            self.by_count[c.count as usize] += 1;
        }
        let (mut live, mut size, mut slack) = (m, m, 0usize);
        let limit = rows[0] as usize;
        self.deadlines.clear();
        self.deadlines.push(0);
        for h in 1..=r {
            let next = if h < r {
                while self.by_degree[size] == 0 {
                    size -= 1;
                }
                self.by_degree[size] -= 1;
                size
            } else {
                0
            };
            slack = slack + live - next;
            self.deadlines.push(slack.min(limit));
            live -= self.by_count[h];
        }
        assert_eq!(slack, limit);
        for c in (1..r).rev() {
            self.deadlines[c] = self.deadlines[c].min(self.deadlines[c + 1]);
        }
    }
    #[inline]
    fn free(&mut self, mut t: usize) -> usize {
        while self.available[t] != t {
            let earlier = self.available[self.available[t]];
            self.available[t] = earlier;
            t = earlier;
        }
        t
    }

    pub fn certify(&mut self, rows: &[u32], cols: &[Column]) -> First {
        self.quotas(rows, cols);
        let d = rows[0] as usize;
        self.available.clear();
        self.available.extend(0..=d);
        let (mut assigned, mut last) = (0, 0);
        for (i, c) in cols.iter().enumerate().rev() {
            let v = self.free(self.deadlines[c.count as usize]);
            if v > 0 {
                self.available[v] = self.free(v - 1);
                assigned += 1;
                if assigned == d {
                    last = i;
                    break;
                }
            }
        }
        assert_eq!(assigned, d);
        let mut info = First {
            choices: 0,
            least_key: u32::MAX,
            minimum: [u32::MAX; 2],
            block_min: [u32::MAX; 2],
        };
        for (i, c) in cols.iter().enumerate() {
            for p in 0..2 {
                info.block_min[p] = info.block_min[p].min(c.weights[p]);
            }
            if i <= last && self.deadlines[c.count as usize] > 0 {
                info.choices += 1;
                info.least_key = info.least_key.min(c.key);
                for p in 0..2 {
                    info.minimum[p] = info.minimum[p].min(c.weights[p]);
                }
            }
        }
        assert!(info.choices > 0);
        info
    }
}
