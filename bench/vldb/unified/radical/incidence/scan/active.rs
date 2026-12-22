//! Only heads spanning multiple owners survive between output rows.
//! A singleton head is last at its start. Merge it without materializing.
use super::{reserve, Labels, ScanWork};
use crate::contract::Work;

type Item = (u32, u32);

pub(super) struct Active {
    live: Vec<Item>,
    incoming: Vec<Item>,
}

impl Active {
    pub fn new(capacity: usize) -> Option<Self> {
        Some(Self {
            live: reserve(capacity)?,
            incoming: reserve(capacity)?,
        })
    }
    pub fn start(&mut self, rank: usize) {
        self.live.retain(|&(_, end)| end as usize > rank);
        self.incoming.clear();
    }
    pub fn carry(
        &mut self,
        n: usize,
        end: usize,
        labels: &mut Labels<'_>,
        w: &mut Work,
        report: &mut ScanWork,
    ) {
        for _ in 0..n {
            self.incoming.push((labels.take(w, report), end as u32));
        }
        w.buffered += n as u64;
    }

    // Merge the sorted suffix from the back, so the live prefix remains
    // readable throughout. Neither buffer grows after admission.
    fn merge(&mut self, w: &mut Work) {
        if self.incoming.is_empty() {
            return;
        }
        if !self.incoming.is_sorted() {
            w.sorted += self.incoming.len() as u64;
            self.incoming.sort_unstable();
        }
        if self.live.is_empty() {
            std::mem::swap(&mut self.live, &mut self.incoming);
            return;
        }
        let (mut a, mut b) = (self.live.len(), self.incoming.len());
        self.live.resize(a + b, (0, 0));
        w.sorted += (a + b) as u64;
        while b > 0 {
            let dest = a + b - 1;
            self.live[dest] = if a > 0 && self.live[a - 1] > self.incoming[b - 1] {
                a -= 1;
                self.live[a]
            } else {
                b -= 1;
                self.incoming[b]
            };
            w.buffered += 1;
        }
    }

    pub fn row(
        &mut self,
        singleton: usize,
        labels: &mut Labels<'_>,
        w: &mut Work,
        report: &mut ScanWork,
        mut emit: impl FnMut(u32, &mut Work) -> bool,
    ) -> bool {
        self.merge(w);
        report.max_live = report.max_live.max(self.live.len());
        let mut i = 0;
        for _ in 0..singleton {
            let t = labels.take(w, report);
            while i < self.live.len() && self.live[i].0 < t {
                if !emit(self.live[i].0, w) {
                    return false;
                }
                i += 1;
            }
            if !emit(t, w) {
                return false;
            }
        }
        self.live[i..].iter().all(|&(t, _)| emit(t, w))
    }
}
