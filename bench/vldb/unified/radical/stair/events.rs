//! The two event sets contain the same chain IDs. At any query the
//! prefix of expired chains is a subset of the prefix of started ones.
//! Project both prefixes together and skip empty or completely live
//! subtrees. The sweep can run in either order without sorting hits.
use super::{bits, partition, Body, Column, Image, Work};
use std::{io, ops::Range};

#[derive(PartialEq)]
struct Events {
    keys: Column,
    ids: bits::Bits,
}

impl Events {
    fn new(coordinates: impl Iterator<Item = usize>) -> Self {
        let mut events: Vec<_> = coordinates.enumerate().map(|(i, x)| (x, i)).collect();
        events.sort_unstable();
        let keys = Column::new(&events.iter().map(|e| e.0 as u64).collect::<Vec<_>>());
        let mut ids: Vec<_> = events.into_iter().map(|e| e.1).collect();
        let mut buffer = vec![0; ids.len()];
        let mut route = bits::Builder::default();
        let mut half = ids.len().next_power_of_two() / 2;
        while half != 0 {
            for (block, out) in ids.chunks(half * 2).zip(buffer.chunks_mut(half * 2)) {
                let (mut a, mut b) = (0, half);
                for &id in block {
                    let right = id & half != 0;
                    route.push(right);
                    if right {
                        out[b] = id;
                        b += 1;
                    } else {
                        out[a] = id;
                        a += 1;
                    }
                }
            }
            std::mem::swap(&mut ids, &mut buffer);
            half /= 2;
        }
        debug_assert!(ids.iter().copied().eq(0..ids.len()));
        Self {
            keys,
            ids: route.finish(),
        }
    }

    fn read(image: &mut Image<'_>) -> io::Result<Self> {
        Ok(Self {
            keys: image.column()?,
            ids: bits::Bits::read(image)?,
        })
    }
    fn register<'a>(&'a self, body: &mut Body<'a>) {
        body.navigation([&self.keys]);
        self.ids.register(body, false);
    }
}

#[derive(PartialEq)]
pub(super) struct Sweep {
    starts: Events,
    ends: Events,
}

impl Sweep {
    pub fn new(bounds: &[[usize; 2]]) -> Self {
        Self {
            starts: Events::new(bounds.iter().map(|b| b[0])),
            ends: Events::new(bounds.iter().map(|b| b[1])),
        }
    }
    pub fn read(image: &mut Image<'_>) -> io::Result<Self> {
        Ok(Self {
            starts: Events::read(image)?,
            ends: Events::read(image)?,
        })
    }
    pub fn register<'a>(&'a self, body: &mut Body<'a>) {
        self.starts.register(body);
        self.ends.register(body);
    }
    /// Returns false if and only if the callback asked to stop.
    pub fn at(
        &self,
        coordinate: usize,
        backwards: bool,
        w: &mut Work,
        emit: &mut dyn FnMut(usize, &mut Work) -> bool,
    ) -> bool {
        let k = self.starts.keys.len();
        let started = partition(0..k, |i| self.starts.keys.get(i, w) <= coordinate as u64);
        let ended = partition(0..started, |i| self.ends.keys.get(i, w) < coordinate as u64);
        let tree = Node {
            start: 0,
            half: k.next_power_of_two() / 2,
            offset: 0,
            ones: 0,
        };
        tree.visit(self, ended..started, &mut Output { backwards, w, emit })
    }
}

struct Output<'a> {
    backwards: bool,
    w: &'a mut Work,
    emit: &'a mut dyn FnMut(usize, &mut Work) -> bool,
}

#[derive(Clone, Copy)]
struct Node {
    start: usize,
    half: usize,
    offset: usize,
    ones: usize,
}
impl Node {
    fn visit(self, sweep: &Sweep, active: Range<usize>, out: &mut Output<'_>) -> bool {
        let Self {
            start,
            half,
            offset,
            ones,
        } = self;
        if active.is_empty() {
            return true;
        }
        let k = sweep.starts.keys.len();
        let width = (2 * half).max(1).min(k - start);
        if active.len() == width {
            let mut axis = start..start + width;
            return if out.backwards {
                axis.rev().all(|i| (out.emit)(i, out.w))
            } else {
                axis.all(|i| (out.emit)(i, out.w))
            };
        }
        // Each level is a permutation of [0,k). Earlier complete
        // siblings contribute exactly start/2 set bits. Use just one
        // rank probe for an interior prefix.
        debug_assert_ne!(half, 0);
        let mut upper = |events: &Events, n: usize| {
            if n == 0 || width <= half {
                0
            } else if n == width {
                width - half
            } else {
                events.ids.before(offset + start + n, out.w) - ones - start / 2
            }
        };
        let a = upper(&sweep.ends, active.start);
        let b = upper(&sweep.starts, active.end);
        let high = a..b;
        let low = active.start - a..active.end - b;
        let set = k / (2 * half) * half + (k % (2 * half)).saturating_sub(half);
        let left = Self {
            start,
            half: half / 2,
            offset: offset + k,
            ones: ones + set,
        };
        let right = Self {
            start: start + half,
            ..left
        };
        let ((first, a), (second, b)) = if out.backwards {
            ((right, high), (left, low))
        } else {
            ((left, low), (right, high))
        };
        first.visit(sweep, a, out) && second.visit(sweep, b, out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn asymmetric_event_counts_and_partial_last_levels() {
        let mut w = Work::default();
        for k in (0..130).chain([255, 256, 257, 891, 1024, 1025]) {
            let bounds: Vec<_> = (0..k)
                .map(|i| {
                    let x = (i * 73 + 7) % 67;
                    [x, x + (i * 117 + 5) % 48]
                })
                .collect();
            let index = Sweep::new(&bounds);
            for q in 0..120 {
                for back in [false, true] {
                    let mut actual = Vec::new();
                    let complete = index.at(q, back, &mut w, &mut |p, _| {
                        actual.push(p);
                        true
                    });
                    assert!(complete);
                    let mut expect: Vec<_> = (0..k)
                        .filter(|&i| bounds[i][0] <= q && q <= bounds[i][1])
                        .collect();
                    if back {
                        expect.reverse();
                    }
                    assert_eq!(actual, expect);
                    let mut hit = None;
                    let complete = index.at(q, back, &mut w, &mut |p, _| {
                        assert!(hit.replace(p).is_none());
                        false
                    });
                    assert_eq!(complete, expect.is_empty());
                    assert_eq!(hit, expect.first().copied());
                }
            }
        }
    }
}
