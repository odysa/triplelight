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

    fn page<T: Copy>(&mut self, initial: T) -> Result<Box<[T; PAGE]>, Failure> {
        self.allocate::<T>(PAGE)?;
        self.writes += PAGE as u64;
        Ok(Box::new([initial; PAGE]))
    }

    fn allocate<T>(&mut self, n: usize) -> Result<(), Failure> {
        let bound = self.used as u128 + n as u128 * size_of::<T>() as u128;
        self.used = super::super::admit(bound, self.limit)?;
        Ok(())
    }

    /// Account first for an opaque future or reference-counted allocation.
    pub fn reserve(&mut self, n: usize) -> Result<(), Failure> {
        self.allocate::<u8>(n)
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

/// A page is allocated only when one of its elements is written.
pub(super) struct Pages<T> {
    slots: Vec<Option<Box<[T; PAGE]>>>,
    initial: T,
}
impl<T: Copy> Pages<T> {
    pub fn new(n: usize, initial: T, budget: &mut Budget) -> Result<Self, Failure> {
        Ok(Self {
            slots: budget.blank(n.div_ceil(PAGE), None)?,
            initial,
        })
    }
    pub fn read(&self, i: usize) -> T {
        self.slots[i / PAGE]
            .as_ref()
            .map_or(self.initial, |p| p[i % PAGE])
    }
    pub fn write(&mut self, i: usize, budget: &mut Budget) -> Result<&mut T, Failure> {
        let page = &mut self.slots[i / PAGE];
        if page.is_none() {
            *page = Some(budget.page(self.initial)?);
        }
        Ok(&mut page.as_mut().unwrap()[i % PAGE])
    }
}
impl Pages<usize> {
    pub fn first(&mut self, h: usize, epoch: usize, budget: &mut Budget) -> Result<bool, Failure> {
        let seen = self.write(h, budget)?;
        let fresh = *seen != epoch;
        *seen = epoch;
        Ok(fresh)
    }
}
