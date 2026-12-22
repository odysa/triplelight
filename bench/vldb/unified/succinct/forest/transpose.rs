//! A positive atom is disjoint from its core and a negative atom is a
//! subset of its core. Hence both have the same Boolean operation, XOR.
//! Generate one word per predicate, transpose within groups of 64 and
//! consume the resulting SP stream before touching the next S block.
use super::{Forest, Program, Relation, Work};
mod online;

const fn lattices() -> [u64; 65] {
    let mut table = [0; 65];
    let mut d = 1;
    while d <= 64 {
        let mut i = 0;
        while i < 64 {
            table[d] |= 1 << i;
            i += d;
        }
        d += 1;
    }
    table
}

struct Lane {
    next: u64,
    step: u32,
    left: u32,
    atom: u32,
}

impl Lane {
    fn new(program: Program) -> Self {
        let core = program.core();
        Self {
            next: core.first as u64,
            step: core.step,
            left: core.count,
            atom: program.atom().map_or(0, |c| c as u32 + 1),
        }
    }

    fn mask(&mut self, base: u64) -> u64 {
        const LATTICES: [u64; 65] = lattices();
        if self.left == 0 || self.next >= base + 64 {
            return 0;
        }
        let low = self.next - base;
        let mut bits = LATTICES[self.step.min(64) as usize] << low;
        let hits = bits.count_ones().min(self.left);
        if hits == self.left {
            let last = low + (hits - 1) as u64 * self.step as u64;
            bits &= u64::MAX >> (63 - last);
        }
        self.next += hits as u64 * self.step as u64;
        self.left -= hits;
        bits
    }
}

fn transpose(board: &mut [u64]) {
    let mut d = 1;
    for mask in [
        0x5555_5555_5555_5555u64,
        0x3333_3333_3333_3333,
        0x0f0f_0f0f_0f0f_0f0f,
        0x00ff_00ff_00ff_00ff,
        0x0000_ffff_0000_ffff,
        0x0000_0000_ffff_ffff,
    ] {
        for block in board.chunks_exact_mut(2 * d) {
            for i in 0..d {
                let swapped = ((block[i] >> d) ^ block[i + d]) & mask;
                block[i] ^= swapped << d;
                block[i + d] ^= swapped;
            }
        }
        d *= 2;
    }
}

pub(in super::super) struct Members<'a> {
    words: &'a [u64],
    block: usize,
    value: u64,
}

impl Iterator for Members<'_> {
    type Item = u32;
    fn next(&mut self) -> Option<u32> {
        while self.value == 0 {
            self.block += 64;
            self.value = *self.words.get(self.block)?;
        }
        let p = self.block as u32 + self.value.trailing_zeros();
        self.value &= self.value - 1;
        Some(p)
    }
}

struct Board {
    atoms: Vec<u64>,
    lanes: Vec<Lane>,
    words: Vec<u64>,
}

type Sink<'a> = dyn FnMut(u32, Members<'_>, &mut Work) -> bool + 'a;

impl Board {
    fn new(forest: &Forest, first: usize, w: &mut Work) -> Self {
        let p = forest.programs.len();
        let lanes = (0..p)
            .map(|id| {
                let program = forest.program(id, w);
                let mut lane = Lane::new(program);
                if first != 0 {
                    let skip = program.core().offset(first);
                    lane.next += skip as u64 * u64::from(lane.step);
                    lane.left -= skip as u32;
                }
                lane
            })
            .collect();
        w.buffered += p as u64;
        Board {
            atoms: vec![0; forest.offsets.len() + 1],
            lanes,
            words: vec![0; p.next_multiple_of(64)],
        }
    }

    fn send(&mut self, base: usize, count: usize, w: &mut Work, emit: &mut Sink) -> bool {
        let n = self.lanes.len();
        self.words[n..].fill(0);
        for (slot, lane) in self.words.iter_mut().zip(&mut self.lanes) {
            *slot = lane.mask(base as u64) ^ self.atoms[lane.atom as usize];
        }
        transpose(&mut self.words);
        w.buffered += (7 * self.words.len() + self.atoms.len()) as u64;
        self.atoms.fill(0);
        for offset in 0..count {
            let words = &self.words[offset..];
            if !emit(
                (base + offset) as u32,
                Members {
                    words,
                    block: 0,
                    value: words[0],
                },
                w,
            ) {
                return false;
            }
        }
        true
    }
}

impl Forest {
    pub(in super::super) fn transpose_slots(&self) -> usize {
        let p = self.programs.len();
        let r = self.incidences;
        let words = p.next_multiple_of(64) + self.offsets.len() + 1;
        r + r
            .div_ceil(2)
            .max(2 * words + p * std::mem::size_of::<Lane>() / 4)
    }

    /// Inputs are in U order, which already respects S. T is only
    /// inverted to its r atom symbols. We never form m row tags.
    pub(in super::super) fn ordered(
        &self,
        index: &Relation,
        w: &mut Work,
        emit: &mut Sink,
    ) -> bool {
        let subjects = index.domain[0].len();
        let labels = index
            .predicates
            .restore(self.incidences, self.transpose_slots(), w);
        let mut board = Board::new(self, 0, w);
        if labels.is_empty() {
            for base in (0..subjects).step_by(64) {
                if !board.send(base, (subjects - base).min(64), w, emit) {
                    return false;
                }
            }
            return true;
        }
        let mut s = 0usize;
        index.subjects.runs(0..index.subjects.len(), w, |span, w| {
            let active = &labels[span.start - s..span.end - s - 1];
            for &atom in active {
                board.atoms[atom as usize + 1] |= 1 << (s % 64);
            }
            w.buffered += active.len() as u64;
            s += 1;
            if s.is_multiple_of(64) || s == subjects {
                let base = (s - 1) & !63;
                return board.send(base, s - base, w, emit);
            }
            true
        })
    }
}

#[cfg(test)]
mod tests {
    use super::super::Core;
    use super::*;

    #[test]
    fn every_basis_vector_transposes_to_the_correct_position() {
        for i in 0..64 {
            for j in 0..64 {
                let mut source = [0u64; 128];
                source[i] = 1 << j;
                source[64 + j] = 1 << i;
                transpose(&mut source);
                let mut expected = [0u64; 128];
                expected[j] = 1 << i;
                expected[64 + i] = 1 << j;
                assert_eq!(source, expected);
            }
        }
    }

    #[test]
    fn rolling_masks_cover_periods_and_short_final_runs() {
        for first in [0, 1, 2, 31, 62, 63, 64, 65, 127] {
            for step in 1..=131 {
                for count in [0, 1, 2, 3, 63, 64, 65, 127, 257] {
                    let core = Core {
                        first,
                        step,
                        count,
                        before: 0,
                        subtract: false,
                    };
                    let mut lane = Lane::new(Program::new(0, core, 0));
                    let mut actual = Vec::new();
                    for word in 0..=(first + step * count) / 64 {
                        let mut bits = lane.mask(64 * word as u64);
                        while bits != 0 {
                            actual.push(64 * word + bits.trailing_zeros());
                            bits &= bits - 1;
                        }
                    }
                    assert_eq!(
                        actual,
                        (0..count).map(|i| first + i * step).collect::<Vec<_>>()
                    );
                }
            }
        }
    }
}
