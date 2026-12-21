//! Row-selective support summaries for ordered occurrence chunks.
//! A run chooses one dyadic grouping and pays one shared descriptor.
//! Every marked range contains a hit. All unmarked ranges are empty.
use super::{
    super::{
        image::{guard, Field, Input, Sink},
        packed::lower,
        Prices,
    },
    Ends,
};
use crate::contract::Work;
use std::{io, ops::Range};

const RECORD: usize = 16;

fn chunks(span: Range<usize>) -> Range<usize> {
    span.start / 64..span.end.div_ceil(64)
}

fn words(len: usize, d: usize) -> usize {
    len.div_ceil(64 << d)
}

fn covered(row: &[[u32; 2]], span: &Range<usize>, d: usize) -> usize {
    let mut previous = usize::MAX;
    let mut total = 0;
    for &[_, chunk] in row {
        let key = (chunk as usize - span.start) >> d;
        if key != previous {
            total += (span.len() - (key << d)).min(1 << d);
            previous = key;
        }
    }
    total
}

/// State 0 omits a mask. Other states group 2^(state−1) chunks per bit.
fn choose(
    rows: &[&[[u32; 2]]],
    span: Range<usize>,
    bits: usize,
    visits: &[u16],
    p: Prices,
) -> Vec<usize> {
    let size = span.len();
    let levels = 2 + (usize::BITS - (words(size, 0) - 1).leading_zeros()) as usize;
    let storage = u128::from(p.stored_byte);
    let read = 8 * u128::from(p.read_byte) + u128::from(p.decode_word);
    let probe = (bits + 1) as u128 * read + u128::from(p.cache_line) + u128::from(p.page_io);
    let start = RECORD as u128 * storage + u128::from(p.build_record);
    let mut prior = vec![u128::MAX / 2; levels];
    let mut next = vec![0; levels];
    let mut back = vec![0u8; rows.len() * levels];
    prior[0] = 0;
    for (i, row) in rows.iter().enumerate() {
        let n = u128::from(visits[i]);
        let best = (0..levels).min_by_key(|&s| prior[s]).unwrap();
        for state in 0..levels {
            let (parent, cost) = if state == 0 {
                (best, prior[best] + n * size as u128 * probe)
            } else {
                let d = state - 1;
                let (prev, base) = if prior[state] <= prior[best] + start {
                    (state, prior[state])
                } else {
                    (best, prior[best] + start)
                };
                let access = if n == 0 {
                    0
                } else {
                    n * covered(row, &span, d) as u128 * probe
                };
                (
                    prev,
                    base + access + words(size, d) as u128 * (8 * storage + n * read),
                )
            };
            back[i * levels + state] = parent as u8;
            next[state] = cost;
        }
        std::mem::swap(&mut prior, &mut next);
    }
    let mut state = (0..levels).min_by_key(|&s| prior[s]).unwrap();
    let mut plan = vec![0; rows.len()];
    for (i, choice) in plan.iter_mut().enumerate().rev() {
        *choice = state;
        state = usize::from(back[i * levels + state]);
    }
    plan
}

#[derive(Default)]
pub(super) struct Guide {
    // Two packed u32 row bounds, then a word offset and a shift.
    records: Vec<[u64; 2]>,
    data: Vec<u64>,
}

impl Guide {
    pub(super) fn build(
        bits: usize,
        pairs: &[[u32; 2]],
        prices: Prices,
        visits: impl Fn(usize) -> u16,
    ) -> Self {
        let mut guide = Self::default();
        let mut start = 0;
        for band in pairs.chunk_by(|a, b| a[0] >> bits == b[0] >> bits) {
            let stop = start + band.len();
            let range = chunks(start..stop);
            let rows: Vec<_> = band.chunk_by(|a, b| a[0] == b[0]).collect();
            let first = band[0][0] as usize;
            let demand: Vec<_> = (first..first + rows.len()).map(&visits).collect();
            let plan = choose(&rows, range.clone(), bits, &demand, prices);
            guide.append(first, range, &rows, &plan);
            start = stop;
        }
        guide
    }

    fn append(&mut self, first: usize, blocks: Range<usize>, rows: &[&[[u32; 2]]], plan: &[usize]) {
        let mut next = 0;
        for run in plan.chunk_by(|a, b| a == b) {
            let start = next;
            next += run.len();
            if run[0] == 0 {
                continue;
            }
            let shift = run[0] - 1;
            let stride = words(blocks.len(), shift);
            let endpoints = (((first + start) as u64) << 32) | ((first + next) as u64);
            let where_to = (self.data.len() as u64) << 8 | shift as u64;
            self.records.push([endpoints, where_to]);
            for &row in &rows[start..next] {
                let at = self.data.len();
                self.data.resize(at + stride, 0);
                for &[_, chunk] in row {
                    let bit = (chunk as usize - blocks.start) >> shift;
                    self.data[at + bit / 64] |= 1 << (bit % 64);
                }
            }
        }
    }

    pub(super) fn find(&self, row: usize, span: &Range<usize>, w: &mut Work) -> Option<Mask<'_>> {
        w.read_bytes += 4;
        let i = lower(0, self.records.len(), |i| {
            w.read_bytes += 8;
            self.records[i][0] as u32 as usize <= row
        });
        let &[bounds, position] = self.records.get(i)?;
        w.read_bytes += 16;
        let first = (bounds >> 32) as usize;
        if row < first {
            return None;
        }
        let range = chunks(span.clone());
        let shift = (position & 255) as usize;
        let stride = words(range.len(), shift);
        let base = (position >> 8) as usize + (row - first) * stride;
        Some(Mask {
            start: (range.start << 8) | shift,
            data: &self.data[base..base + stride],
        })
    }

    pub(super) fn bytes(&self) -> usize {
        4 + RECORD * self.records.len() + 8 * self.data.len()
    }

    pub(super) fn save(&self, sink: &mut Sink) -> io::Result<()> {
        sink.u32(self.records.len())?;
        for pair in &self.records {
            for &word in pair {
                sink.put(&word.to_le_bytes(), Field::Index)?;
            }
        }
        for &word in &self.data {
            sink.put(&word.to_le_bytes(), Field::Index)?;
        }
        Ok(())
    }

    pub(super) fn open(
        src: &mut Input,
        rows: usize,
        bits: usize,
        edges: &Ends,
    ) -> io::Result<Self> {
        let n = src.u32()?;
        guard(n <= rows)?;
        let mut records = Vec::new();
        let (mut cursor, mut last) = (0, 0);
        for _ in 0..n {
            let bounds = src.u64()?;
            let offset = src.u64()?;
            let first = (bounds >> 32) as usize;
            let end = bounds as u32 as usize;
            let shift = offset as u8 as usize;
            guard(
                first >= last
                    && first < end
                    && end <= rows
                    && first >> bits == (end - 1) >> bits
                    && shift <= 26
                    && (offset >> 8) as usize == cursor,
            )?;
            let span = edges.range(first >> bits, &mut Work::default());
            cursor += (end - first) * words(chunks(span).len(), shift);
            records.push([bounds, offset]);
            last = end;
        }
        let data = src
            .take(8 * cursor)?
            .as_chunks::<8>()
            .0
            .iter()
            .map(|v| u64::from_le_bytes(*v))
            .collect();
        Ok(Self { records, data })
    }
}

#[derive(Clone, Copy)]
pub(super) struct Mask<'a> {
    start: usize,
    data: &'a [u64],
}

impl Mask<'_> {
    pub(super) fn next(&self, block: usize, w: &mut Work) -> Option<usize> {
        let base = self.start >> 8;
        let shift = self.start & 255;
        let bucket = (block - base) >> shift;
        let mut i = bucket / 64;
        let mut before = bucket % 64;
        while let Some(&word) = self.data.get(i) {
            w.read_bytes += 8;
            let hits = word & (u64::MAX << before);
            if hits != 0 {
                let first = 64 * i + hits.trailing_zeros() as usize;
                return Some(block.max(base + (first << shift)));
            }
            i += 1;
            before = 0;
        }
        None
    }
}

#[test]
fn all_four_row_summary_assignments_match_the_run_optimizer() {
    let prices = Prices::default();
    for trial in 0..512usize {
        let span = 3..132;
        let mut state = trial + 13;
        let data: [Vec<[u32; 2]>; 4] = std::array::from_fn(|i| {
            let mut out = Vec::new();
            for _ in 0..1 + (trial + i) % 12 {
                state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
                out.push([i as u32, (3 + (state >> 32) % 129) as u32]);
            }
            out.sort_unstable();
            out
        });
        let rows = data.each_ref().map(Vec::as_slice);
        let visits = std::array::from_fn::<_, 4, _>(|i| ((trial >> (2 * i)) % 4) as u16);
        let choices = choose(&rows, span.clone(), 2, &visits, prices);
        let mut cost = [[0u64; 4]; 4];
        for i in 0..4 {
            let n = u64::from(visits[i]);
            for (state, entry) in cost[i].iter_mut().enumerate() {
                let live = span
                    .clone()
                    .filter(|&b| {
                        state == 0
                            || rows[i].iter().any(|&[_, chunk]| {
                                (chunk as usize - 3) >> (state - 1) == (b - 3) >> (state - 1)
                            })
                    })
                    .count() as u64;
                let words = if state == 0 {
                    0
                } else {
                    129u64.div_ceil(64 << (state - 1))
                };
                *entry = live * n * 52 + words * (8 * 32 + 12 * n);
            }
        }
        let bill = |plan: &[usize]| {
            let mut total = 0;
            for i in 0..4 {
                total += cost[i][plan[i]];
                if plan[i] != 0 && (i == 0 || plan[i] != plan[i - 1]) {
                    total += 16 * 32 + 8;
                }
            }
            total
        };
        let minimum = (0..256usize)
            .map(|code| {
                let plan = std::array::from_fn::<_, 4, _>(|i| code >> (2 * i) & 3);
                bill(&plan)
            })
            .min()
            .unwrap();
        assert_eq!(bill(&choices), minimum, "trial {trial}");
    }
}
