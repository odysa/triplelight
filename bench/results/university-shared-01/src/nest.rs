//! Values from the two roles jointly form a balanced parenthesis sequence.
//! The supported mate distances are inferred on checked open. No second
//! permutation or per-row target is retained.
use crate::{Plane, Result, check};
const LONG: usize = 32;
pub(super) const LIMIT: usize = 16;
#[derive(Debug)]
struct Kind {
    distance: usize,
    starts: Vec<u32>,
}
#[derive(Debug)]
pub struct Nest {
    list: Vec<Kind>,
    height: usize,
}
impl Nest {
    pub fn read(p: &Plane) -> Result<Self> {
        let mut list: Vec<Kind> = Vec::new();
        let mut stack = [0usize; LIMIT];
        let mut top = 0usize;
        let mut height = 0;
        for pos in 0..p.len() {
            if !p.bit(pos) {
                check(top < LIMIT)?;
                stack[top] = pos;
                top += 1;
                height = height.max(top);
            } else {
                check(top > 0)?;
                top -= 1;
                let first = stack[top];
                let distance = pos - first;
                let j = if let Some(k) = list.iter().position(|e| e.distance == distance) {
                    k
                } else {
                    check(list.len() < LIMIT)?;
                    list.push(Kind {
                        distance,
                        starts: Vec::new(),
                    });
                    list.len() - 1
                };
                if distance >= LONG {
                    let v = &mut list[j].starts;
                    check(v.last().is_none_or(|&t| t as usize + distance < first))?;
                    v.push(first as u32);
                }
            }
        }
        check(top == 0)?;
        list.sort_unstable_by_key(|a| a.distance);
        for e in &mut list {
            e.starts.shrink_to_fit()
        }
        Ok(Self { list, height })
    }
    pub fn shape(&self) -> [usize; 3] {
        [
            self.height,
            self.list.len(),
            self.list.iter().map(|e| e.starts.len()).sum(),
        ]
    }
    pub fn heap(&self) -> usize {
        self.list.capacity() * size_of::<Kind>()
            + self
                .list
                .iter()
                .map(|v| 4 * v.starts.capacity())
                .sum::<usize>()
    }
    #[inline]
    pub fn mate(&self, p: &Plane, at: usize) -> usize {
        let closing = p.bit(at);
        let depth = |j| j - 2 * p.prefix(j);
        let d = depth(at + usize::from(closing));
        for kind in &self.list {
            let z = kind.distance;
            let peer = if closing {
                let Some(other) = at.checked_sub(z) else {
                    break;
                };
                other
            } else {
                if at + z >= p.len() {
                    break;
                }
                at + z
            };
            if p.bit(peer) != closing && depth(peer + usize::from(!closing)) == d {
                return peer;
            }
        }
        unreachable!("complete length alphabet")
    }
    /// All arcs (o,c) with o < cut <= c. Equal-length matched arcs cannot
    /// nest or cross, so at most one predecessor per long length is live.
    pub fn boundary(&self, p: &Plane, cut: usize, mut emit: impl FnMut(usize, usize)) {
        let mut stack = [0; LIMIT];
        let mut top = 0usize;
        for i in cut.saturating_sub(LONG - 1)..cut {
            if !p.bit(i) {
                stack[top] = i;
                top += 1
            } else {
                top = top.saturating_sub(1)
            }
        }
        for &o in &stack[..top] {
            let c = self.mate(p, o);
            if c - o < LONG {
                emit(o, c)
            }
        }
        for item in &self.list {
            if item.distance < LONG {
                continue;
            }
            let j = item.starts.partition_point(|&v| (v as usize) < cut);
            if j != 0 {
                let o = item.starts[j - 1] as usize;
                if cut <= o + item.distance {
                    emit(o, o + item.distance)
                }
            }
        }
    }
}
