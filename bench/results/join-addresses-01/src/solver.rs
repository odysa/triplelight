//! Exact owner/ordinal certificates on a block of complete rows.
use super::ranks::Ranks;
use std::cmp::Reverse;
use std::collections::BinaryHeap;

#[derive(Clone, Copy)]
pub struct Column {
    pub key: u32,
    pub count: u32,
    pub weights: [u32; 2],
}
#[derive(Clone, Copy, Default)]
pub struct Slot {
    // A canonical realization. Field "key" discloses the true key only
    // where rigid. Field "start" discloses W only where known.
    pub key: u32,
    pub start: [u64; 2],
    pub floor: [u32; 2],
    pub known: u8,
    pub entry: u8,
    pub rigid: bool,
    pub head: bool,
}

#[derive(Clone, Copy)]
struct Test {
    label: usize,
    first: usize,
    last: usize,
    low_ref: usize,
    high_ref: usize,
    earliest: usize,
    latest: usize,
}
impl Test {
    fn forced(label: usize, row: usize, reference: usize) -> Self {
        Self {
            label,
            first: row,
            last: row,
            low_ref: reference,
            high_ref: reference,
            earliest: 0,
            latest: 0,
        }
    }
    fn mobile(label: usize, first: usize, last: usize, low_ref: usize, high_ref: usize) -> Self {
        Self {
            label,
            first,
            last,
            low_ref,
            high_ref,
            earliest: 0,
            latest: 0,
        }
    }
}

#[derive(Clone, Copy)]
struct Event {
    delta: [i32; 2],
    minimum: [u32; 2],
}
impl Default for Event {
    fn default() -> Self {
        Self {
            delta: [0; 2],
            minimum: [u32::MAX; 2],
        }
    }
}

// On valid dimensions the peak live size is linear in the slot count.
// Guard records and support requests are reused across all blocks.
#[derive(Default)]
pub struct Solver {
    by_row: Vec<usize>,
    by_label: Vec<usize>,
    starts: Vec<usize>,
    requests: Vec<Test>,
    ranks: Ranks,
    events: Vec<Event>,
    pub slots: Vec<Slot>,
    pub total: [u64; 2],
    counts: BinaryHeap<(u32, Reverse<usize>)>,
    selected: Vec<(usize, u32)>,
    pub guards: usize,
}

impl Solver {
    fn shape(&mut self, rows: &[u32], cols: &[Column]) {
        self.by_row.clear();
        self.by_row.extend(0..rows.len());
        self.by_row.sort_unstable_by_key(|&i| Reverse(rows[i]));
        self.by_label.clear();
        self.by_label.extend(0..cols.len());
        self.by_label
            .sort_unstable_by_key(|&i| (Reverse(cols[i].count), i));
        self.requests.clear();
        // Mark all tight cuts of the column-sorted Gale-Ryser inequalities.
        let mut prev = 0;
        let mut end = rows.len();
        let mut ge = end;
        let (mut used, mut cap) = (0, 0);
        for k in 1..=cols.len() {
            while ge > 0 && (rows[self.by_row[ge - 1]] as usize) < k {
                ge -= 1;
            }
            cap += ge;
            used += cols[self.by_label[k - 1]].count as usize;
            assert!(cap >= used, "infeasible margins");
            if cap != used {
                continue;
            }
            if k > prev + 1 {
                let active = &self.by_row[ge..end];
                assert!(active.len() >= 2);
                let first = *active.iter().min().unwrap();
                let last = *active.iter().max().unwrap();
                let band = &self.by_label[prev..k];
                let lo = *band.iter().min().unwrap();
                let hi = *band.iter().max().unwrap();
                for &g in band {
                    self.requests.push(Test::mobile(g, first, last, lo, hi));
                }
                for &row in active {
                    let reference = if row == last { hi } else { lo };
                    for &g in &self.by_label[..prev] {
                        self.requests.push(Test::forced(g, row, reference));
                    }
                }
            } else {
                assert_eq!(ge, end);
            }
            // Every row whose degree hits a tight cut has a fixed set.
            while ge > 0 && rows[self.by_row[ge - 1]] as usize == k {
                ge -= 1;
                let row = self.by_row[ge];
                for slot in &mut self.slots[self.starts[row]..self.starts[row + 1]] {
                    slot.rigid = true;
                }
            }
            prev = k;
            end = ge;
        }
        assert_eq!(prev, cols.len());
        assert_eq!(end, 0);
        assert!(self.requests.len() <= self.slots.len() + cols.len());
    }

    fn project(&mut self, rows: &[u32], cols: &[Column]) {
        if self.requests.is_empty() {
            return;
        }
        self.requests.sort_unstable_by_key(|r| r.label);
        self.ranks.reset(rows, &self.by_row, cols, &self.by_label);
        let mut j = 0;
        for (g, c) in cols.iter().enumerate() {
            self.ranks.insert(c.count);
            while j < self.requests.len() && self.requests[j].label == g {
                let item = &mut self.requests[j];
                item.latest = self.ranks.rank(rows[item.last]) - 1;
                j += 1;
            }
        }
        self.ranks.reset(rows, &self.by_row, cols, &self.by_label);
        for (g, c) in cols.iter().enumerate().rev() {
            self.ranks.insert(c.count);
            while j > 0 && self.requests[j - 1].label == g {
                j -= 1;
                let item = &mut self.requests[j];
                let d = rows[item.first];
                item.earliest = d as usize - self.ranks.rank(d);
            }
        }
        assert_eq!(j, 0);
    }

    // Inclusive cut interval. A violated equality makes the cut uncertain.
    fn guard(&mut self, cols: &[Column], g: usize, h: usize, lo: usize, hi: usize) {
        if g == h || lo > hi {
            return;
        }
        self.guards += 1;
        debug_assert!(lo > 0 && hi < self.slots.len());
        for d in 0..2 {
            let x = cols[g].weights[d];
            let y = cols[h].weights[d];
            if x == y {
                continue;
            }
            self.events[lo].delta[d] += 1;
            self.events[hi + 1].delta[d] -= 1;
            let w = &mut self.events[lo].minimum[d];
            *w = (*w).min(x.min(y));
        }
    }
    fn emit(&mut self, cols: &[Column]) {
        for j in 0..self.requests.len() {
            let t = self.requests[j];
            let low = self.starts[t.first] + t.earliest;
            let high = self.starts[t.last] + t.latest;
            assert!(low <= high);
            if t.first == t.last {
                if low == high {
                    self.slots[low].rigid = true;
                } else {
                    self.guard(cols, t.label, t.low_ref, low + 1, high);
                }
            } else {
                let pivot = self.starts[t.last];
                self.guard(cols, t.label, t.low_ref, low + 1, pivot);
                self.guard(cols, t.label, t.high_ref, pivot, high);
            }
        }
        assert!(self.guards <= self.slots.len() + cols.len());
    }

    // Bipartite Havel-Hakimi by residual column demand supplies one
    // feasible sorted word from margins alone. It need not be the real one.
    fn witness(&mut self, rows: &[u32], cols: &[Column]) {
        self.counts.clear();
        self.counts
            .extend(cols.iter().enumerate().map(|(i, c)| (c.count, Reverse(i))));
        for (i, &d) in rows.iter().enumerate() {
            self.selected.clear();
            let begin = self.starts[i];
            for _ in 0..d {
                let (v, Reverse(g)) = self.counts.pop().expect("infeasible row");
                // Reinsert after the whole row to keep distinct labels.
                self.selected.push((g, v - 1));
            }
            for &(g, left) in &self.selected {
                if left > 0 {
                    self.counts.push((left, Reverse(g)));
                }
            }
            self.selected.sort_unstable();
            for (j, &(g, _)) in self.selected.iter().enumerate() {
                self.slots[begin + j].key = g as u32;
            }
        }
        assert!(self.counts.is_empty());
    }

    pub fn solve(&mut self, rows: &[u32], cols: &mut [Column]) {
        self.guards = 0;
        assert!(!rows.is_empty() && !cols.is_empty());
        self.starts.clear();
        self.starts.push(0);
        for &d in rows {
            assert!(d > 0 && d as usize <= cols.len());
            self.starts.push(self.starts.last().unwrap() + d as usize);
        }
        let n = *self.starts.last().unwrap();
        assert!(n <= 1 << 20);
        assert!(cols.iter().all(|c| c.count > 0
            && c.count as usize <= rows.len()
            && c.weights.iter().all(|&w| w <= 300_000_000)));
        assert_eq!(cols.iter().map(|c| c.count as usize).sum::<usize>(), n);
        cols.sort_unstable_by_key(|c| c.key);
        assert!(cols.windows(2).all(|p| p[0].key < p[1].key));
        self.slots.clear();
        self.slots.resize(n, Slot::default());
        self.events.clear();
        self.events.resize(n + 1, Event::default());
        for &pos in &self.starts[..rows.len()] {
            self.slots[pos].head = true;
        }
        self.shape(rows, cols);
        self.project(rows, cols);
        self.emit(cols);
        self.witness(rows, cols);
        let mut bad = [0i32; 2];
        let mut prefix = [0u64; 2];
        for (x, v) in self.slots.iter_mut().enumerate() {
            let symbol = cols[v.key as usize];
            v.key = symbol.key;
            v.start = prefix;
            for d in 0..2 {
                let weight = symbol.weights[d];
                let before = bad[d];
                bad[d] += self.events[x + 1].delta[d];
                assert!(bad[d] >= 0);
                v.floor[d] = 0;
                if before == 0 {
                    v.known |= 1 << d;
                    if bad[d] == 0 {
                        v.floor[d] = weight;
                    } else {
                        v.entry |= 1 << d;
                        // A newly violated equality identifies every color
                        // occurring on the support of this slot. Take their min.
                        v.floor[d] = self.events[x + 1].minimum[d];
                        assert!(v.floor[d] <= weight && !v.rigid);
                    }
                }
                prefix[d] += weight as u64;
            }
        }
        assert_eq!(bad, [0; 2]);
        self.total = prefix;
    }

    // A greatest lower bound in this representative is a candidate only.
    // Admission requires a certified cut and a strictly positive remainder
    // of its guaranteed interval, in every completion.
    pub fn locate(&self, d: usize, rank: u64) -> Answer {
        if rank >= self.total[d] {
            return Answer::End;
        }
        let x = self.slots.partition_point(|v| v.start[d] <= rank) - 1;
        let slot = self.slots[x];
        let j = rank - slot.start[d];
        if j >= slot.floor[d] as u64 {
            return Answer::Ambiguous;
        }
        Answer::Fixed(x, j, slot.rigid.then_some(slot.key))
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Answer {
    End,
    Ambiguous,
    Fixed(usize, u64, Option<u32>),
}
