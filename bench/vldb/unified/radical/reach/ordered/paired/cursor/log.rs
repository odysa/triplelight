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
    },
}

impl<R: Record> Log<R> {
    pub fn new(paged: bool) -> Self {
        if paged {
            Self::Paged {
                blocks: Vec::new(),
                len: 0,
            }
        } else {
            Self::Flat(Vec::new())
        }
    }

    pub fn push(&mut self, record: R, budget: &mut Budget) -> Result<(), Failure> {
        match self {
            Self::Flat(v) => budget.push(v, record),
            Self::Paged { blocks, len } => {
                let offset = *len % SLOTS;
                budget.record(
                    size_of::<R::Page>() / SLOTS,
                    if offset == 0 { SLOTS } else { 0 },
                )?;
                if offset == 0 {
                    budget.push(blocks, Box::new(R::EMPTY))?;
                }
                record.write(blocks.last_mut().unwrap(), offset);
                *len += 1;
                Ok(())
            }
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
            Self::Paged { blocks, len } => {
                assert!(i < *len);
                R::read(&blocks[i / SLOTS], i % SLOTS)
            }
        }
    }

    pub fn iter(&self) -> impl DoubleEndedIterator<Item = R> + '_ {
        (0..self.len()).map(|i| self.at(i))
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
