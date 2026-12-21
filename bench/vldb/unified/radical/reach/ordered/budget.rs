//! Charge every requested element allocation, including superseded
//! capacities. The sum is conservative even during vector growth.
use super::Failure;
use std::mem::size_of;

/// Requested capacity including released vectors, plus an explicit
/// allowance for query-local headers and the allocator. This is a
/// logical admission bill. The host still enforces a separate RSS cap.
#[derive(Clone, Copy, Debug, Default)]
pub struct Ledger {
    pub fixed: usize,
    pub allocations: usize,
    pub requested: usize,
    pub superseded: usize,
    pub margin: usize,
    pub pages: usize,
    pub page_bytes: usize,
    pub populated: usize,
    pub inputs: usize,
    pub output: usize,
}

pub(super) struct Budget {
    ledger: Option<Ledger>,
    limit: usize,
    used: usize,
    writes: u64,
}

impl Budget {
    pub fn new(limit: usize) -> Self {
        Self {
            limit,
            ledger: None,
            used: 0,
            writes: 0,
        }
    }

    pub fn paged(limit: usize) -> Result<Self, Failure> {
        // Covers the fixed query context, including the root Vec
        // headers, transient stack locals and page construction.
        let fixed = super::super::admit(64 << 10, limit)?;
        Ok(Self {
            used: fixed,
            ledger: Some(Ledger {
                fixed,
                ..Ledger::default()
            }),
            ..Self::new(limit)
        })
    }

    #[cfg(any(test, feature = "clock-profile"))]
    pub fn event(limit: usize) -> Self {
        Self {
            ledger: Some(Ledger::default()),
            ..Self::new(limit)
        }
    }

    #[cfg(any(test, feature = "clock-profile"))]
    pub fn used(&self) -> usize {
        self.used
    }

    #[cfg(any(test, feature = "clock-profile"))]
    pub fn preallocate<T>(&mut self, n: usize) -> Result<Vec<T>, Failure> {
        self.allocate::<T>(n)?;
        Ok(Vec::with_capacity(n))
    }

    pub fn ledger(&self) -> Option<Ledger> {
        self.ledger
    }

    /// Include the caller's two occupied slices and the exact reusable
    /// output path, even though those buffers are outside the operator.
    pub fn inputs(&mut self, left: usize, right: usize) -> Result<(), Failure> {
        self.reserve(left)?;
        self.reserve(right)?;
        self.ledger.as_mut().unwrap().inputs = left + right;
        Ok(())
    }
    pub fn output(&mut self, ids: usize) -> Result<(), Failure> {
        self.allocate::<u64>(ids)?;
        self.ledger.as_mut().unwrap().output = ids * size_of::<u64>();
        Ok(())
    }

    /// Reserve the full discovery slab before allocation. Even a
    /// rejected directory growth can leave initialization work behind.
    pub fn slab<T>(&mut self, value: T, slots: usize) -> Result<Box<T>, Failure> {
        self.allocate::<T>(1)?;
        let bill = self.ledger.as_mut().unwrap();
        bill.pages += 1;
        bill.page_bytes += size_of::<T>();
        self.writes += slots as u64;
        Ok(Box::new(value))
    }

    pub fn record(&mut self, width: usize) {
        self.ledger.as_mut().unwrap().populated += width;
        self.writes += 1;
    }

    /// Reusing an existing slot never increases the occupied volume.
    pub fn overwrite(&mut self, count: usize) {
        self.writes += count as u64;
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
        let bytes = n as u128 * size_of::<T>() as u128;
        let margin = if self.ledger.is_some() && bytes > 0 {
            64
        } else {
            0
        };
        self.used = super::super::admit(self.used as u128 + bytes + margin, self.limit)?;
        if let Some(bill) = &mut self.ledger {
            bill.requested += bytes as usize;
            bill.allocations += usize::from(bytes > 0);
            bill.margin += margin as usize;
        }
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
            if let Some(bill) = &mut self.ledger {
                bill.superseded += to.capacity() * size_of::<T>();
            }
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
