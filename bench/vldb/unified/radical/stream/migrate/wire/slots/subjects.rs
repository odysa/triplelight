//! The next and final local slot for each subject are the only
//! mutable row state. A missing or overfull bucket is a hard error.
use super::super::super::{domain::Domain, Column, MigrationWork};
use super::{distinct, exceeded, mismatch, Bounds, Triple, Work};
use std::io;

pub(super) struct Subjects {
    ranks: Domain,
    next: Vec<u32>,
    ends: Vec<u32>,
}
impl Subjects {
    pub fn scan(
        spo: impl IntoIterator<Item = io::Result<Triple>>,
        [n, s, _]: [usize; 3],
        report: &mut MigrationWork,
    ) -> io::Result<(Self, Bounds, Vec<u64>)> {
        let mut ids = Vec::with_capacity(s);
        let mut next = Vec::with_capacity(s);
        let mut ends = Vec::with_capacity(s);
        let mut bounds = Bounds::default();
        let mut slot = 0u32;
        let (source, count) = distinct(spo, [0, 1, 2], |[subject, p, o]| {
            if slot as usize == n {
                return Err(exceeded("point row ceiling exceeded"));
            }
            if ids.last() != Some(&subject) {
                if ids.len() == s {
                    return Err(exceeded("point subject ceiling exceeded"));
                }
                ids.push(subject);
                next.push(slot);
                ends.push(slot);
            }
            bounds.add([p, o]);
            slot += 1;
            *ends.last_mut().unwrap() = slot;
            Ok(())
        })?;
        let mut marks = vec![0u64; (count as usize).div_ceil(64)];
        for &first in &next {
            marks[first as usize / 64] |= 1 << (first % 64);
        }
        report.counts.subjects = ids.len();
        report.counts.heads = ids.len();
        report.counts.tokens = count as usize;
        report.counts.source = source;
        report.counts.distinct = count as u64;
        let ranks = Domain::build(ids, Vec::new(), true);
        report.rank_bytes = ranks.bytes();
        Ok((Self { ranks, next, ends }, bounds, marks))
    }
    pub fn claim(&mut self, s: u64, w: &mut Work) -> io::Result<u64> {
        let x = self.ranks.rank(s, w)?;
        let value = self.next[x];
        if value >= self.ends[x] {
            return Err(mismatch());
        }
        self.next[x] += 1;
        Ok(value as u64)
    }
    pub fn finish(self) -> io::Result<Column> {
        if self.next != self.ends {
            return Err(mismatch());
        }
        Ok(self.ranks.finish())
    }
}
