//! Observational, extensional detector. No URI or generator semantics.
//! Distinct tuples are allowed to repeat, but a target may occur in exactly
//! one distinct tuple. This gives a total source partition per accepted role.
use crate::{KEY, MAX, Result, WORD, check};
use std::collections::{HashMap, HashSet};
pub struct Profile {
    pub p: u64,
    pub x: Vec<u64>,
    pub labels: Vec<u32>,
    pub values: Vec<u64>,
    pub width: usize,
    pub arity: usize,
}
impl Profile {
    pub fn unit(&self) -> bool {
        self.width == 1 && self.arity == 1
    }
    pub fn detect(p: u64, pso: &[u64], pos: &[u64]) -> Result<Self> {
        let total = pso.len();
        check(total > 0 && total <= MAX && total == pos.len())?;
        let degree = |v: &[u64]| v.partition_point(|&w| w >> WORD == v[0] >> WORD);
        let arity = degree(pso);
        if arity > 16 || total % arity != 0 {
            return Err("arity");
        }
        let n = total / arity;
        let width = degree(pos);
        if n % width != 0 {
            return Err("frequency");
        }
        for block in pos.chunks_exact(width) {
            if block[0] >> WORD != block[width - 1] >> WORD {
                return Err("nonuniform");
            }
        }
        if pos
            .iter()
            .step_by(width)
            .zip(pos.iter().step_by(width).skip(1))
            .any(|(a, b)| a >> WORD >= b >> WORD)
        {
            return Err("nonuniform");
        }
        let mut x = Vec::with_capacity(n);
        let mut values = Vec::with_capacity(total / width);
        let mut labels = Vec::new();
        let mut keys = HashMap::new();
        let mut unique = HashSet::new();
        if width > 1 {
            labels.reserve_exact(n)
        }
        for block in pso.chunks_exact(arity) {
            let s = block[0] >> WORD;
            if s != block[arity - 1] >> WORD || x.last().is_some_and(|&prev| prev >= s) {
                return Err("nonfunctional width");
            }
            x.push(s);
            if width == 1 {
                values.extend(block.iter().map(|v| v & KEY));
                continue;
            }
            let first = block[0] & KEY;
            if let Some(&old) = keys.get(&first) {
                let at = old as usize * arity;
                if values[at..at + arity]
                    .iter()
                    .copied()
                    .ne(block.iter().map(|x| x & KEY))
                {
                    return Err("tuple conflict");
                }
                labels.push(old)
            } else {
                let next = keys.len() as u32;
                keys.insert(first, next);
                labels.push(next);
                for &v in block {
                    if !unique.insert(v & KEY) {
                        return Err("shared label");
                    }
                    values.push(v & KEY)
                }
            }
        }
        check(values.len() == total / width)?;
        Ok(Self {
            p,
            x,
            labels,
            values,
            width,
            arity,
        })
    }
    pub fn class(&self, x: usize) -> usize {
        if self.width == 1 {
            x
        } else {
            self.labels[x] as usize
        }
    }
}
