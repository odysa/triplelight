//! Prune uniform blocks of orientation bits. The full forest is
//! implicit. A mixed parent points directly to its child records.
use super::Work;
use std::{io, ops::Range};

const MAX_DEPTH: usize = 3;
const FAN: usize = 8;
const MIXED: u8 = 2;

#[derive(Clone, Copy)]
pub(super) struct Shape {
    starts: [usize; MAX_DEPTH + 2],
    depth: usize,
    tail: u64,
}

impl Shape {
    pub fn new(n: usize, depth: usize) -> io::Result<Self> {
        if usize::BITS != 64 || n > u32::MAX as usize || depth > MAX_DEPTH {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "invalid direction forest",
            ));
        }
        let mut starts = [0; MAX_DEPTH + 2];
        let mut count = n.div_ceil(64);
        for d in 0..=depth {
            starts[d + 1] = starts[d] + count;
            count = count.div_ceil(FAN);
        }
        let tail = if n % 64 == 0 {
            u64::MAX
        } else {
            (1u64 << (n % 64)) - 1
        };
        Ok(Self {
            starts,
            depth,
            tail,
        })
    }
    pub fn depth(self) -> usize {
        self.depth
    }
    pub fn nodes(self) -> usize {
        self.starts[self.depth + 1]
    }
    pub fn roots(self) -> usize {
        self.level(self.depth).len()
    }
    pub fn level(self, d: usize) -> Range<usize> {
        self.starts[d]..self.starts[d + 1]
    }
    pub fn children(self, d: usize, i: usize) -> Range<usize> {
        let first = self.starts[d - 1] + FAN * (i - self.starts[d]);
        first..(first + FAN).min(self.starts[d])
    }
    fn parent(self, d: usize, i: usize) -> usize {
        self.starts[d + 1] + (i - self.starts[d]) / FAN
    }
    fn classify(self, dense: &[u64]) -> (Vec<u8>, usize, usize) {
        let mut codes = Vec::with_capacity(self.nodes());
        let mut records = self.roots();
        let mut payloads = 0;
        for (i, &word) in dense.iter().enumerate() {
            let mask = if i + 1 == dense.len() {
                self.tail
            } else {
                u64::MAX
            };
            let flag = if word & mask == 0 {
                0
            } else if word & mask == mask {
                1
            } else {
                payloads += 1;
                MIXED
            };
            codes.push(flag);
        }
        for d in 1..=self.depth {
            for i in self.level(d) {
                let children = self.children(d, i);
                let mut both = 0;
                for child in children.clone() {
                    both |= match codes[child] {
                        0 => 1,
                        1 => 2,
                        _ => 3,
                    };
                }
                if both == 3 {
                    records += children.len();
                }
                codes.push(both - 1);
            }
        }
        (codes, records, payloads)
    }
}

/// The caller separately charges the original dense tags and
/// peak reserve for labels plus the final pruned directory.
#[derive(Debug, Default)]
pub struct Construction {
    pub visits: usize,
    pub records: usize,
    pub words: usize,
    pub traffic: u64,
    pub bytes: usize,
    pub peak: usize,
}

pub(super) struct Map {
    records: Vec<u32>,
    leaves: Vec<u64>,
    depth: usize,
}

impl Map {
    pub fn build(shape: Shape, dense: &[u64]) -> (Self, Construction) {
        assert_eq!(shape.level(0).len(), dense.len());
        let (classes, count, payloads) = shape.classify(dense);
        let mut records = Vec::with_capacity(count);
        let mut leaves = Vec::with_capacity(payloads);
        let mut next = shape.roots();
        for d in (0..=shape.depth).rev() {
            for i in shape.level(d) {
                let code = classes[i];
                if d != shape.depth && classes[shape.parent(d, i)] != MIXED {
                    continue;
                }
                let value = if code != MIXED {
                    u32::from(code)
                } else if d == 0 {
                    let index = leaves.len();
                    leaves.push(dense[i]);
                    index as u32 + 2
                } else {
                    let index = next;
                    next += shape.children(d, i).len();
                    index as u32 + 2
                };
                records.push(value);
            }
        }
        assert_eq!(
            (records.len(), leaves.len(), next),
            (count, payloads, count)
        );
        let map = Self {
            records,
            leaves,
            depth: shape.depth,
        };
        let bytes = map.bytes();
        let traffic =
            8 * dense.len() + 4 * shape.nodes() - 2 * shape.roots() + 4 * count + 16 * payloads;
        let result = Construction {
            visits: shape.nodes(),
            records: count,
            words: payloads,
            traffic: traffic as u64,
            bytes,
            peak: bytes + classes.capacity(),
        };
        (map, result)
    }
    pub fn bytes(&self) -> usize {
        4 * self.records.capacity() + 8 * self.leaves.capacity()
    }
    pub fn reversed(&self, i: usize, w: &mut Work) -> bool {
        let word = i / 64;
        let mut id = word >> (3 * self.depth);
        for d in (0..=self.depth).rev() {
            w.read_bytes += 4;
            let code = self.records[id];
            if code < 2 {
                return code == 1;
            }
            let start = code as usize - 2;
            if d == 0 {
                w.read_bytes += 8;
                return (self.leaves[start] >> (i % 64)) & 1 != 0;
            }
            id = start + ((word >> (3 * (d - 1))) & (FAN - 1));
        }
        unreachable!("mixed leaf must contain an explicit word")
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn directory_matches_full_dense_words_on_partial_and_multiple_roots() {
        for n in [1usize, 63, 64, 65, 511, 512, 513, 4097, 32769, 69011] {
            for depth in 0..=MAX_DEPTH {
                let shape = Shape::new(n, depth).unwrap();
                for name in 0..5 {
                    let value = |i: usize| match name {
                        0 => false,
                        1 => true,
                        2 => i % 3 == 0,
                        3 => i / 512 % 2 == 1,
                        _ => i % 2731 < 450,
                    };
                    let mut dense = vec![0u64; n.div_ceil(64)];
                    for i in 0..n {
                        if value(i) {
                            dense[i / 64] |= 1 << (i % 64);
                        }
                    }
                    let (map, b) = Map::build(shape, &dense);
                    let mut mixed = vec![false; shape.nodes()];
                    let mut count = shape.roots();
                    let mut words = 0;
                    for d in 0..=depth {
                        let size = 64usize << (3 * d);
                        for (k, id) in shape.level(d).enumerate() {
                            let start = k * size;
                            if (start..(start + size).min(n)).any(|i| value(i) != value(start)) {
                                mixed[id] = true;
                                if d == 0 {
                                    words += 1;
                                } else {
                                    count += shape.children(d, id).len();
                                }
                            }
                        }
                    }
                    assert_eq!((b.records, b.words), (count, words));
                    for i in 0..n {
                        let mut w = Work::default();
                        assert_eq!(map.reversed(i, &mut w), value(i));
                        let mut expected = 4;
                        for d in 0..=depth {
                            if mixed[shape.level(d).start + i / (64 << (3 * d))] {
                                expected += if d == 0 { 8 } else { 4 };
                            }
                        }
                        assert_eq!(w.read_bytes, expected);
                    }
                }
            }
        }
    }
}
