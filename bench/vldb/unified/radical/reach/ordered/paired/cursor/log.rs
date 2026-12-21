//! Discovery and witness logs share append order but need different
//! widths. A retained parent ordinal is always relative to its own log.
use super::{Budget, Failure};
use std::mem::size_of;

pub(super) const SLOTS: usize = 256;

pub(super) trait Record: Copy {
    type Page;
    const EMPTY: Self::Page;
    fn read(page: &Self::Page, slot: usize) -> Self;
    fn write(self, page: &mut Self::Page, slot: usize);
}

pub(super) enum Log<R: Record> {
    Flat(Vec<R>),
    Paged {
        blocks: Vec<Box<R::Page>>,
        len: usize,
        occupied: usize,
    },
}

impl<R: Record> Log<R> {
    pub fn new(paged: bool) -> Self {
        if paged {
            Self::Paged {
                blocks: Vec::new(),
                len: 0,
                occupied: 0,
            }
        } else {
            Self::Flat(Vec::new())
        }
    }

    pub fn push(&mut self, record: R, budget: &mut Budget) -> Result<(), Failure> {
        match self {
            Self::Flat(v) => budget.push(v, record),
            Self::Paged {
                blocks,
                len,
                occupied,
            } => {
                let offset = *len % SLOTS;
                let fresh = offset == 0 && *len / SLOTS == blocks.len();
                if fresh {
                    let page = budget.slab(R::EMPTY, SLOTS)?;
                    budget.push(blocks, page)?;
                }
                record.write(&mut blocks[*len / SLOTS], offset);
                *len += 1;
                if *len > *occupied {
                    *occupied = *len;
                    budget.record(size_of::<R::Page>() / SLOTS);
                } else {
                    budget.overwrite(1);
                }
                Ok(())
            }
        }
    }

    pub fn clear(&mut self) {
        match self {
            Self::Flat(v) => v.clear(),
            Self::Paged { len, .. } => *len = 0,
        }
    }

    pub fn len(&self) -> usize {
        match self {
            Self::Flat(v) => v.len(),
            Self::Paged { len, .. } => *len,
        }
    }

    pub fn at(&self, i: usize) -> R {
        match self {
            Self::Flat(v) => v[i],
            Self::Paged { blocks, len, .. } => {
                assert!(i < *len);
                R::read(&blocks[i / SLOTS], i % SLOTS)
            }
        }
    }

    pub fn iter(&self) -> impl DoubleEndedIterator<Item = R> + '_ {
        (0..self.len()).map(|i| self.at(i))
    }

    #[cfg(any(test, feature = "clock-profile"))]
    pub fn retained(&self) -> usize {
        let allocations = match self {
            Self::Flat(v) => usize::from(v.capacity() != 0),
            Self::Paged { blocks, .. } => blocks.len() + usize::from(blocks.capacity() != 0),
        };
        self.bytes() + 64 * allocations
    }

    pub fn bytes(&self) -> usize {
        match self {
            Self::Flat(v) => size_of::<R>() * v.capacity(),
            Self::Paged { blocks, .. } => {
                size_of::<Box<R::Page>>() * blocks.capacity() + size_of::<R::Page>() * blocks.len()
            }
        }
    }
}
