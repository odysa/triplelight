//! Exact rank repair for a bounded permutation on an unchanged support.
//! Codes are ordered by the predicted secondary ID. A repaired object
//! lookup maps through the inverse before querying the nested owner.
use crate::{Input, KEY, MAX, Out, Profile, Relation, Result, Visits, check, encode_direct};
use std::ops::Range;
pub const CAP: usize = 64;
const TAG: &[u8; 8] = b"DEF133.1";
pub struct Pivot {
    pub body: Box<Relation>,
    edits: Vec<(u32, u32)>,
}
impl Pivot {
    pub fn repair(a: &Profile, b: &Profile, flat: bool) -> Result<Vec<u8>> {
        let n = a.x.len();
        check(n > 0 && n <= MAX && a.unit() && b.unit() && a.x == b.x && a.p != b.p)?;
        let iter = || a.values.iter().chain(&b.values).copied();
        let base = iter().min().ok_or("empty")?;
        let max = iter().max().unwrap();
        if max > KEY || max - base + 1 != 2 * n as u64 {
            return Err("extent");
        }
        let mut order = vec![0i32; 2 * n];
        for (i, (&c, &o)) in a.values.iter().zip(&b.values).enumerate() {
            if c == o || order[(c - base) as usize] != 0 || order[(o - base) as usize] != 0 {
                return Err("support overlap");
            }
            order[(c - base) as usize] = i as i32 + 1;
            order[(o - base) as usize] = -1;
        }
        let mut stack = Vec::new();
        let mut z = vec![0u64; n];
        let mut changes = Vec::new();
        for (off, &entry) in order.iter().enumerate() {
            if entry < 0 {
                if stack.len() == crate::nest::LIMIT {
                    return Err("stack pressure");
                }
                stack.push(off as u64 + base)
            } else {
                let predicted = stack.pop().ok_or("invalid support grammar")?;
                let i = entry as usize - 1;
                z[i] = predicted;
                if predicted != b.values[i] {
                    if changes.len() == CAP {
                        return Err("patch pressure");
                    }
                    changes.push((predicted, b.values[i]));
                }
            }
        }
        if changes.is_empty() {
            return Err("exact pair");
        }
        check(stack.is_empty())?;
        drop(order);
        changes.sort_unstable();
        let raw = encode_direct(&a.x, a.p, &a.values, Some((b.p, &z)), flat)?;
        let mut out = Out(TAG.to_vec());
        out.number(changes.len());
        for (predicted, actual) in changes {
            out.number(predicted as usize);
            out.number(actual as usize)
        }
        out.0.extend_from_slice(&raw);
        Ok(out.0)
    }
    pub fn read(raw: &[u8]) -> Result<Self> {
        let mut b = Input(raw);
        let mut edits = Vec::new();
        if raw.starts_with(TAG) {
            b.take(8)?;
            let n = b.number()?;
            check((2..=CAP).contains(&n))?;
            edits.reserve_exact(n);
            for _ in 0..n {
                edits.push((b.number()? as u32, b.number()? as u32))
            }
        }
        let r = Relation::open(b.0)?;
        if !edits.is_empty() {
            check(r.predicates().len() == 2 && edits.windows(2).all(|v| v[0].0 < v[1].0))?;
            let mut actual: Vec<_> = edits.iter().map(|v| v.1).collect();
            actual.sort_unstable();
            for (&(key, value), a) in edits.iter().zip(actual) {
                check(a == key && key != value && r.seek(true, true, key as u64, 0).is_some())?
            }
        }
        Ok(Self {
            body: Box::new(r),
            edits,
        })
    }
    pub fn retained(&self) -> usize {
        self.body.size() + 8 * self.edits.capacity()
    }
    pub fn len(&self) -> usize {
        self.edits.len()
    }
    fn apply(&self, key: u64) -> u64 {
        if self.edits.is_empty() {
            return key;
        }
        self.edits
            .binary_search_by_key(&key, |v| v.0 as u64)
            .map_or(key, |j| self.edits[j].1 as u64)
    }
    fn original(&self, key: u64) -> u64 {
        self.edits
            .iter()
            .find(|v| v.1 as u64 == key)
            .map_or(key, |v| v.0 as u64)
    }
    pub fn at(&self, other: bool, reverse: bool, i: usize) -> [u64; 2] {
        let row = self.body.at(other, reverse, i).unwrap();
        if !other || self.edits.is_empty() {
            return row;
        }
        if reverse {
            let predicted = self.original(row[0]);
            if predicted == row[0] {
                return row;
            }
            [row[0], self.body.seek(true, true, predicted, 0).unwrap()]
        } else {
            [row[0], self.apply(row[1])]
        }
    }
    pub fn lower(&self, other: bool, reverse: bool, pair: [u64; 2]) -> usize {
        let n = self.body.prefix(other, reverse, pair[0]);
        n + usize::from(n < self.body.rows() && self.at(other, reverse, n) < pair)
    }
    pub fn subject(&self, other: bool, o: u64) -> Option<u64> {
        let q = if other { self.original(o) } else { o };
        self.body.seek(other, true, q, 0)
    }
    pub fn count(
        &self,
        s: Range<u64>,
        a: Range<u64>,
        b: Range<u64>,
        visits: &mut Visits,
    ) -> Result<usize> {
        let mut answer = self
            .body
            .conjunction(s.clone(), a.clone(), Some(b.clone()), visits)?;
        for &(k, v) in &self.edits {
            let before = b.contains(&(k as u64));
            let after = b.contains(&(v as u64));
            if before == after {
                continue;
            }
            let x = self.body.seek(true, true, k as u64, 0).unwrap();
            if s.contains(&x) && a.contains(&self.body.seek(false, false, x, 0).unwrap()) {
                if before { answer -= 1 } else { answer += 1 }
            }
        }
        Ok(answer)
    }
}
