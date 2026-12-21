//! Charge every requested element allocation, including superseded
//! capacities. The sum is conservative even during vector growth.
use super::Failure;
use std::mem::size_of;

pub(super) struct Budget {
    limit: usize,
    used: usize,
    writes: u64,
}

impl Budget {
    pub fn new(limit: usize) -> Self {
        Self {
            limit,
            used: 0,
            writes: 0,
        }
    }

    pub fn finish(self, w: &mut crate::contract::Work) -> usize {
        w.buffered += self.writes;
        self.used
    }

    fn page(&mut self) -> Result<Box<[usize; PAGE]>, Failure> {
        self.allocate::<usize>(PAGE)?;
        self.writes += PAGE as u64;
        Ok(Box::new([usize::MAX; PAGE]))
    }

    fn allocate<T>(&mut self, n: usize) -> Result<(), Failure> {
        let bound = self.used as u128 + n as u128 * size_of::<T>() as u128;
        self.used = super::super::admit(bound, self.limit)?;
        Ok(())
    }

    pub fn blank<T: Clone>(&mut self, n: usize, value: T) -> Result<Vec<T>, Failure> {
        self.allocate::<T>(n)?;
        self.writes += n as u64;
        Ok(vec![value; n])
    }

    pub fn push<T>(&mut self, to: &mut Vec<T>, item: T) -> Result<(), Failure> {
        if to.len() == to.capacity() {
            let n = to.len().max(2);
            self.allocate::<T>(to.len() + n)?;
            to.reserve_exact(n);
        }
        self.writes += 1;
        to.push(item);
        Ok(())
    }
}

const PAGE: usize = 256;

/// One tiny directory for the query. A per-head epoch is physically
/// allocated only on the first visit to any member of its page.
pub(super) struct Visits(Vec<Option<Box<[usize; PAGE]>>>);
impl Visits {
    pub fn new(n: usize, budget: &mut Budget) -> Result<Self, Failure> {
        Ok(Self(budget.blank(n.div_ceil(PAGE), None)?))
    }

    pub fn first(&mut self, h: usize, epoch: usize, budget: &mut Budget) -> Result<bool, Failure> {
        let page = &mut self.0[h / PAGE];
        if page.is_none() {
            *page = Some(budget.page()?);
        }
        let seen = &mut page.as_mut().unwrap()[h % PAGE];
        let fresh = *seen != epoch;
        *seen = epoch;
        Ok(fresh)
    }
}
