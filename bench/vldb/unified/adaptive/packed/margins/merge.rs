//! Select the smallest head of each maximal nondecreasing stretch.
//! Only one offset per live stretch is cached. No position permutation.
use super::{guard, Occurrences, Work};
use std::io;

const EMPTY: u16 = u16::MAX;

struct Head {
    value: u64,
    slot: u16,
    end: u16,
}

#[derive(Default)]
pub(super) struct Merge {
    heads: Vec<Head>,
    tree: Vec<u16>,
    matches: u64,
    duels: u64,
}

impl Merge {
    pub(super) fn start(&mut self, at: usize, n: usize, value: u64) {
        if let Some(last) = self.heads.last_mut() {
            last.end = at as u16;
        }
        self.heads.push(Head {
            value,
            slot: at as u16,
            end: n as u16,
        });
    }

    /// Internal nodes cache only a winning run number. A retired
    /// leaf has no key, even when an actual endpoint is u64::MAX.
    fn settle(&mut self, i: usize) {
        self.matches += 1;
        let left = self.tree[2 * i];
        let right = self.tree[2 * i + 1];
        self.tree[i] = if left == EMPTY {
            right
        } else if right == EMPTY {
            left
        } else {
            self.duels += 1;
            // Consecutive stretches preserve peer order, so a run index
            // also breaks equal keys in ascending peer order.
            let key = |j: u16| (self.heads[j as usize].value, j);
            if key(left) <= key(right) {
                left
            } else {
                right
            }
        };
    }

    pub(super) fn finish(
        mut self,
        column: &Occurrences,
        base: u64,
        out: &mut Vec<(u64, u64)>,
        w: &mut Work,
        usage: &mut super::Natural,
    ) -> io::Result<()> {
        let r = self.heads.len();
        guard(r > 0)?;
        self.tree = vec![EMPTY; 2 * r];
        for i in 0..r {
            self.tree[r + i] = i as u16;
        }
        for i in (1..r).rev() {
            self.settle(i);
        }
        let mut emitted = 0u64;
        while self.tree[1] != EMPTY {
            let j = usize::from(self.tree[1]);
            let head = &mut self.heads[j];
            let id = base + head.value;
            if let Some((_, mass)) = out.last_mut().filter(|p| p.0 == id) {
                *mass += 1;
            } else {
                out.push((id, 1));
            }
            emitted += 1;
            head.slot += 1;
            if head.slot == head.end {
                self.tree[r + j] = EMPTY;
            } else {
                head.value = column.offset(usize::from(head.slot), w);
            }
            let mut i = (r + j) / 2;
            while i > 0 {
                self.settle(i);
                i /= 2;
            }
        }
        let peak =
            self.heads.capacity() * size_of::<Head>() + self.tree.capacity() * size_of::<u16>();
        usage.peak_bytes = usage.peak_bytes.max(peak as u64);
        usage.active_runs += r as u64;
        usage.refills += emitted - r as u64;
        usage.keys += out.len() as u64;
        usage.matches += self.matches;
        usage.duels += self.duels;
        // One winner ID and one root index per output occurrence.
        // Charge both child indices per match and two keys per duel.
        usage.cache_reads += 10 * emitted + 4 * self.matches + 16 * self.duels;
        w.sorted += emitted * u64::from(r > 1);
        w.buffered += emitted + 2 * r as u64 - 1;
        Ok(())
    }
}
