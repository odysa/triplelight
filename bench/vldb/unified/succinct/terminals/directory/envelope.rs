//! Derived bounds for a code class. The complete variant may materialize
//! an exact partial adjacency row in memory. The shared variant expressly
//! drops every exact class, including singleton classes.
use super::{Directory, Row};
use crate::contract::Work;

#[derive(Debug, Clone, Copy, Default)]
struct Cell {
    must: u64,
    may: u64,
}

pub(super) struct Envelopes {
    words: usize,
    classes: [u64; 4],
    cells: Vec<Cell>,
    exact: usize,
    singletons: usize,
}

impl Envelopes {
    fn enabled(&self, code: usize) -> bool {
        self.classes[code / 64] >> (code % 64) & 1 != 0
    }

    fn row(&self, code: usize) -> &[Cell] {
        &self.cells[code * self.words..(code + 1) * self.words]
    }

    pub(super) fn build(
        directory: &Directory,
        rows: &[Row],
        n: usize,
        mode: &str,
    ) -> Option<Box<Self>> {
        let allow_exact = match mode {
            "shared" => false,
            "all" => true,
            _ => return None,
        };
        let words = rows.len().div_ceil(64);
        let mut bound = Self {
            words,
            classes: [0; 4],
            cells: vec![Cell::default(); words * directory.table.len()],
            exact: 0,
            singletons: 0,
        };
        let mut sizes = [0usize; 256];
        for s in 0..n {
            sizes[directory.code(s)] += 1;
        }
        let mut counts = [0usize; 256];
        for (j, row) in rows.iter().enumerate() {
            row.bits.recover(|s| counts[directory.code(s)] += 1);
            for (i, count) in counts[..directory.table.len()].iter_mut().enumerate() {
                if *count == 0 {
                    continue;
                }
                let cell = &mut bound.cells[i * words + j / 64];
                let bit = 1 << (j % 64);
                cell.may |= bit;
                if *count == sizes[i] {
                    cell.must |= bit;
                }
                *count = 0;
            }
        }
        for (i, &size) in sizes[..directory.table.len()].iter().enumerate() {
            if size == 0 {
                continue;
            }
            if bound.row(i).iter().all(|cell| cell.must == cell.may) {
                if !allow_exact {
                    bound.cells[i * words..(i + 1) * words].fill(Cell::default());
                    continue;
                }
                bound.exact += 1;
                bound.singletons += usize::from(size == 1);
            }
            bound.classes[i / 64] |= 1 << (i % 64);
        }
        Some(Box::new(bound))
    }

    pub(super) fn footprint(&self) -> [usize; 3] {
        [
            std::mem::size_of::<Self>() + self.cells.capacity() * std::mem::size_of::<Cell>(),
            self.exact,
            self.singletons,
        ]
    }

    /// No row reconstruction. Sure hits are disjoint from candidates.
    pub(super) fn common(
        &self,
        codes: [usize; 2],
        subjects: [usize; 2],
        rows: &[Row],
        w: &mut Work,
    ) -> Option<u64> {
        let [a, b] = codes;
        w.read_bytes += 16;
        if !self.enabled(a) || !self.enabled(b) {
            return None;
        }
        let [s, t] = subjects;
        let mut hits = 0;
        for (j, (x, y)) in self.row(a).iter().zip(self.row(b)).enumerate() {
            w.read_bytes += 32;
            let certain = x.must & y.must;
            hits += certain.count_ones() as u64;
            let mut inspect = x.may & y.may & !certain;
            while inspect != 0 {
                let lane = inspect.trailing_zeros() as usize;
                let row = &rows[j * 64 + lane];
                let bit = 1 << lane;
                // Budget the entire signed row descriptor even when only
                // one side needs an exact membership check.
                w.read_bytes += 24;
                if (x.must & bit != 0 || row.bits.test(s, w))
                    && (y.must & bit != 0 || row.bits.test(t, w))
                {
                    hits += 1;
                }
                inspect &= inspect - 1;
            }
        }
        Some(hits)
    }
}

#[cfg(test)]
mod tests {
    use super::super::{super::members::Accumulator, Profile};
    use super::*;

    #[test]
    fn exact_shared_and_singleton_cells_preserve_partial_word_boundaries() {
        let k = 137;
        let n = 9;
        // Two variable pairs, one identical pair, and three singleton codes.
        let codes = [0usize, 0, 1, 1, 2, 2, 3, 4, 5];
        let member = |s: usize, j: usize| {
            let value = if s == 5 { 4 } else { s };
            j.is_multiple_of(5) || (j + value) % 11 == 1 || j == 136
        };
        let rows: Vec<_> = (0..k)
            .map(|j| {
                let count = (0..n).filter(|&s| member(s, j)).count();
                let mut build = Accumulator::new(n, count, true);
                for s in 0..n {
                    if member(s, j) {
                        build.push(s);
                    }
                }
                Row {
                    key: [j as u64, 1],
                    bits: build.finish(),
                }
            })
            .collect();
        let mut directory = Directory {
            classes: vec![],
            table: vec![Profile::default(); 6].into_boxed_slice(),
            codes: vec![0, 0],
            envelopes: None,
        };
        for (s, &code) in codes.iter().enumerate() {
            directory.codes[s / 8] |= (code as u64) << (8 * (s % 8));
        }
        for mode in ["shared", "all"] {
            directory.configure(&rows, n, mode);
            let [bytes, exact, singleton] = directory.footprint();
            assert!(bytes >= 6 * 3 * 16);
            assert_eq!(
                (exact, singleton),
                if mode == "all" { (4, 3) } else { (0, 0) }
            );
            for s in 0..n {
                for t in 0..n {
                    let mut w = Work::default();
                    let answer = directory.common(s, t, &rows, &mut w);
                    let expected = (0..k).filter(|&j| member(s, j) && member(t, j)).count();
                    if mode == "shared" && (codes[s] >= 2 || codes[t] >= 2) {
                        assert_eq!(answer, None);
                    } else {
                        assert_eq!(answer, Some(expected as u64));
                    }
                    assert_eq!((w.decoded, w.sorted, w.buffered), (0, 0, 0));
                }
            }
        }
    }
}
