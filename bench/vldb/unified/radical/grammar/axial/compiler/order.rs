//! A simultaneous run order is exactly a topological order of
//! the full line graph after contracting selected disjoint paths.
use super::super::word::PAGE;
use super::{adjacency::Lines, Bond};
const NONE: usize = usize::MAX;

pub(super) struct Program {
    roots: Vec<usize>,
    next: [usize; PAGE],
    axis: [u8; PAGE],
    cyclic: bool,
}

impl Program {
    pub fn construct(n: usize, selected: &[Bond], all: &Lines) -> Self {
        let mut next = [NONE; PAGE];
        let mut axis = [0; PAGE];
        let mut incoming = [false; PAGE];
        for b in selected {
            debug_assert!(!incoming[b.last] && next[b.first] == NONE);
            next[b.first] = b.last;
            axis[b.first] = b.axis as u8;
            incoming[b.last] = true;
        }
        let roots: Vec<_> = (0..n).filter(|&i| !incoming[i]).collect();
        let mut owner = [0; PAGE];
        for &start in &roots {
            let mut i = start;
            while i != NONE {
                owner[i] = start;
                i = next[i];
            }
        }
        let mut degree = [0u16; PAGE];
        let mut target = [[NONE; 3]; PAGE];
        for b in all.bonds() {
            let t = owner[b.last];
            if owner[b.first] != t {
                target[b.first][b.axis] = t;
                degree[t] += 1;
            }
        }
        let mut queue = Vec::with_capacity(roots.len());
        queue.extend(roots.iter().copied().filter(|&i| degree[i] == 0));
        let mut position = 0;
        while position < queue.len() {
            let mut i = queue[position];
            while i != NONE {
                for &child in &target[i] {
                    if child == NONE {
                        continue;
                    }
                    degree[child] -= 1;
                    if degree[child] == 0 {
                        queue.push(child);
                    }
                }
                i = next[i];
            }
            position += 1;
        }
        let cyclic = queue.len() != roots.len();
        Self {
            roots: if cyclic { roots } else { queue },
            axis,
            next,
            cyclic,
        }
    }
    pub fn scheduled(&self) -> bool {
        self.cyclic
    }
    pub fn write(&self, raw: &[u64], out: &mut Vec<u8>) {
        out.push(if self.cyclic { 3 } else { 2 });
        let mut chain = [0; PAGE];
        for &first in &self.roots {
            let mut n = 0;
            let mut i = first;
            while i != NONE {
                chain[n] = raw[i];
                n += 1;
                i = self.next[i];
            }
            super::line(&chain[..n], self.axis[first] as usize, out);
        }
    }
}
