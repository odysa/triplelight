//! The only slot representation retained after launch. Each array
//! access during service goes through a metered scalar read.
use super::{invalid, Plan, Policy, Shape, STRIDE};
use std::io;

#[derive(Default)]
pub(super) struct Rank {
    pub words: Vec<u64>,
    pub before: Vec<u32>,
}

fn bit(i: usize) -> u64 {
    1 << (i % 64)
}

fn read<T: Copy>(values: &[T], index: usize, bill: &mut u64) -> io::Result<T> {
    *bill += size_of::<T>() as u64;
    values
        .get(index)
        .copied()
        .ok_or_else(|| invalid("invalid slot subscript"))
}

impl Rank {
    pub fn new(words: Vec<u64>) -> Self {
        let mut total = 0;
        let before = words
            .iter()
            .map(|word| {
                let start = total;
                total += word.count_ones();
                start
            })
            .collect();
        Self { words, before }
    }
    fn ordinal(&self, i: usize, word: u64, bill: &mut u64) -> io::Result<usize> {
        let count = (word & bit(i).wrapping_mul(2).wrapping_sub(1)).count_ones();
        let rank = read(&self.before, i / 64, bill)? as usize + count as usize;
        rank.checked_sub(1)
            .ok_or_else(|| invalid("no interval at requested slot"))
    }
    fn interval(&self, i: usize, bill: &mut u64) -> io::Result<usize> {
        self.ordinal(i, read(&self.words, i / 64, bill)?, bill)
    }
    fn check(&self, i: usize, bill: &mut u64) -> io::Result<Option<u64>> {
        if self.words.is_empty() {
            return Ok(None);
        }
        let word = read(&self.words, i / 64, bill)?;
        Ok((word & bit(i) != 0).then_some(word))
    }
}

pub(crate) struct Image {
    pub(super) shape: Shape,
    pub(super) starts: Rank,
    pub(super) select: Vec<u32>,
    pub(super) successor: Vec<u32>,
    pub(super) inverse: Vec<u32>,
    pub(super) marks: Rank,
    pub(super) previous: Vec<u32>,
    pub(super) tags: Vec<u64>,
}

#[derive(Default)]
pub(crate) struct Setup {
    pub reads: u64,
    pub changes: usize,
    pub scratch: usize,
}

impl Image {
    /// The incoming permutation was validated by family discovery.
    pub fn build(p: &[u32], plan: Plan) -> (Self, Setup) {
        let shape = plan.shape;
        let mut setup = Setup {
            scratch: plan.workspace(),
            ..Setup::default()
        };
        let starts = Rank::new(plan.starts);
        let mut select = Vec::with_capacity(shape.selects());
        for (word, &mask) in starts.words.iter().enumerate() {
            let mut rest = mask;
            setup.reads += 8;
            while rest != 0 {
                select.push((word * 64) as u32 + rest.trailing_zeros());
                rest &= rest - 1;
            }
        }
        assert_eq!(select.len(), shape.selects());
        let mut successor = vec![0; shape.r];
        let mut inverse = vec![0; shape.copies()];
        let mut tags = vec![0; shape.tag_words()];
        for i in 0..shape.r {
            let raw = if shape.width == 0 {
                read(&select, i, &mut setup.reads).unwrap() as usize
            } else {
                i * shape.width
            };
            let destination = read(p, raw, &mut setup.reads).unwrap() as usize;
            let j = if shape.width == 0 {
                starts.interval(destination, &mut setup.reads).unwrap()
            } else {
                destination / shape.width
            };
            if shape.policy == Policy::Subject {
                successor[j] = i as u32;
            } else {
                successor[i] = j as u32;
            }
            if shape.policy == Policy::Dual {
                inverse[j] = i as u32;
            }
            if shape.policy == Policy::Mixed
                && read(&plan.reversed, raw / 64, &mut setup.reads).unwrap() & bit(raw) != 0
            {
                tags[i / 64] |= bit(i);
            }
        }
        let mut image = Self {
            shape,
            starts,
            select,
            successor,
            inverse,
            tags,
            marks: Rank::default(),
            previous: Vec::new(),
        };
        if shape.m != 0 || shape.policy == Policy::Mixed {
            image.finalize(&mut setup);
        }
        (image, setup)
    }

    fn finalize(&mut self, bill: &mut Setup) {
        let mut seen = vec![0u64; self.shape.r.div_ceil(64)];
        let mut markers = vec![0; self.shape.marker_words()];
        let mut jumps = Vec::with_capacity(self.shape.m);
        let mut cycle = Vec::with_capacity(self.shape.r);
        for base in 0..self.shape.r {
            if seen[base / 64] & bit(base) != 0 {
                continue;
            }
            let mut slot = base;
            cycle.clear();
            loop {
                seen[slot / 64] |= bit(slot);
                cycle.push(slot as u32);
                slot = read(&self.successor, slot, &mut bill.reads).unwrap() as usize;
                if slot == base {
                    break;
                }
            }
            for gap in cycle.chunks(STRIDE) {
                let first = gap[0] as usize;
                let end = read(
                    &self.successor,
                    *gap.last().unwrap() as usize,
                    &mut bill.reads,
                )
                .unwrap();
                if cycle.len() > STRIDE {
                    markers[first / 64] |= bit(first);
                    jumps.push((end, first as u32));
                }
                if gap.len() > 2 && self.flipped(first, &mut bill.reads).unwrap() {
                    let mut current = first;
                    for &x in gap[1..].iter().rev().chain([&end]) {
                        self.successor[current] = x;
                        bill.changes += 1;
                        current = x as usize;
                    }
                }
            }
        }
        self.marks = Rank::new(markers);
        assert_eq!(jumps.len(), self.shape.m);
        self.previous = vec![0; self.shape.m];
        bill.scratch += 8 * (seen.capacity() + jumps.capacity()) + 4 * cycle.capacity();
        for (end, start) in jumps {
            self.previous[self.marks.interval(end as usize, &mut bill.reads).unwrap()] = start;
        }
    }

    fn flipped(&self, i: usize, bill: &mut u64) -> io::Result<bool> {
        if self.tags.is_empty() {
            return Ok(false);
        }
        Ok(read(&self.tags, i / 64, bill)? & bit(i) != 0)
    }
    fn next(&self, i: usize, bill: &mut u64) -> io::Result<usize> {
        Ok(read(&self.successor, i, bill)? as usize)
    }
    fn anchor(&self, i: usize, mark: u64, bill: &mut u64) -> io::Result<usize> {
        let ordinal = self.marks.ordinal(i, mark, bill)?;
        Ok(read(&self.previous, ordinal, bill)? as usize)
    }

    /// A jump at the terminal returns to the start. In reversed
    /// storage an immediate hit after that jump returns the displaced
    /// terminal instead of the starting mark.
    fn walk(&self, target: usize, reversed: bool, bill: &mut u64) -> io::Result<usize> {
        let mut i = target;
        let mut crossed = false;
        let mut terminal = None;
        for _ in 0..STRIDE {
            let j = self.next(i, bill)?;
            if j == target {
                return Ok(terminal.unwrap_or(i));
            }
            terminal = None;
            if !crossed {
                if let Some(mark) = self.marks.check(j, bill)? {
                    i = self.anchor(j, mark, bill)?;
                    if reversed {
                        terminal = Some(j);
                    }
                    crossed = true;
                    continue;
                }
            }
            i = j;
        }
        Err(invalid("unterminated sample gap"))
    }

    fn forward(&self, target: usize, bill: &mut u64) -> io::Result<usize> {
        if !self.flipped(target, bill)? {
            return self.next(target, bill);
        }
        if self.marks.check(target, bill)?.is_none() {
            return self.walk(target, true, bill);
        }
        let mut i = target;
        for _ in 0..STRIDE {
            let j = self.next(i, bill)?;
            if self.marks.check(j, bill)?.is_some() {
                return Ok(if i == target { j } else { i });
            }
            i = j;
        }
        Err(invalid("unreachable gap terminal"))
    }

    fn backward(&self, target: usize, bill: &mut u64) -> io::Result<usize> {
        if let Some(mark) = self.marks.check(target, bill)? {
            let mut i = self.anchor(target, mark, bill)?;
            if self.flipped(i, bill)? {
                return self.next(i, bill);
            }
            for _ in 0..STRIDE {
                let j = self.next(i, bill)?;
                if j == target {
                    return Ok(i);
                }
                i = j;
            }
            return Err(invalid("gap terminal outside stride"));
        }
        if !self.flipped(target, bill)? {
            return self.walk(target, false, bill);
        }
        let j = self.next(target, bill)?;
        match self.marks.check(j, bill)? {
            Some(mark) => self.anchor(j, mark, bill),
            None => Ok(j),
        }
    }

    pub fn lookup(&self, x: usize, inverse: bool, bill: &mut u64) -> io::Result<usize> {
        if x >= self.shape.n {
            return Err(invalid("slot outside domain"));
        }
        let width = self.shape.width;
        let (i, offset) = if width != 0 {
            (x / width, x % width)
        } else {
            let pos = self.starts.interval(x, bill)?;
            let start = read(&self.select, pos, bill)? as usize;
            (
                pos,
                x.checked_sub(start)
                    .ok_or_else(|| invalid("interval beyond slot"))?,
            )
        };
        let j = if inverse && self.shape.policy == Policy::Dual {
            read(&self.inverse, i, bill)? as usize
        } else if inverse != (self.shape.policy == Policy::Subject) {
            self.backward(i, bill)?
        } else {
            self.forward(i, bill)?
        };
        if j >= self.shape.r {
            return Err(invalid("target representative outside domain"));
        }
        let y = if width != 0 {
            j * width
        } else {
            read(&self.select, j, bill)? as usize
        };
        if y + offset >= self.shape.n {
            return Err(invalid("target slot outside domain"));
        }
        Ok(y + offset)
    }

    /// Every edge is checked twice, including all zero-weight slots.
    pub fn validate(&self, p: &[u32], mass: &[[u32; 2]], forecast: u64) -> io::Result<u64> {
        if p.len() != self.shape.n || mass.len() != p.len() {
            return Err(invalid("source dimensions changed"));
        }
        let (mut reads, mut predicted) = (0, 0);
        for (i, &y) in p.iter().enumerate() {
            let y = y as usize;
            let (mut a, mut b) = (0, 0);
            if self.lookup(i, false, &mut a)? != y || self.lookup(y, true, &mut b)? != i {
                return Err(invalid("permutation validation failed"));
            }
            reads += a + b;
            predicted += a * mass[i][0] as u64 + b * mass[y][1] as u64;
        }
        if predicted != forecast {
            return Err(invalid("forecast did not match deployed price"));
        }
        Ok(reads)
    }
}
