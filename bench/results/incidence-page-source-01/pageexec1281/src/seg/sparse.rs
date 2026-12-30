//! Monotone selected F/V positions fetched through a shared block bank.
use super::{Column, blocks::Bank};
use crate::{check, invalid};
use std::io;

struct Reader {
    start: u64,
    end: u64,
    previous: u64,
    touched: u64,
    lane: usize,
}
impl Reader {
    fn new(start: u64, end: u64, lane: usize) -> Self {
        Self {
            start,
            end,
            lane,
            previous: u64::MAX,
            touched: 0,
        }
    }
    fn word(&mut self, pos: u64, bank: &mut Bank<'_>) -> io::Result<u64> {
        check(pos < (self.end - self.start) / 8, "packed extent")?;
        if pos != self.previous {
            check(
                self.previous == u64::MAX || self.previous < pos,
                "nonmonotone word",
            )?;
            self.previous = pos;
            self.touched += 1;
        }
        bank.read(self.start + 8 * pos, self.lane)
    }
}

#[derive(Default, Clone, Copy)]
pub(crate) struct Cost {
    pub entries: u64,
    pub descriptor_words: u64,
    pub payload_words: u64,
    pub identity: u64,
}

pub(crate) struct Access<'a, 'p> {
    bank: &'p mut Bank<'a>,
    axis: Column<'a>,
    descriptors: Reader,
    payload: Reader,
    page: u64,
    base: u64,
    origin: u64,
    step: u64,
    width: u64,
    entries: u64,
    next: u64,
}

impl<'a, 'p> Access<'a, 'p> {
    pub(crate) fn new(c: Column<'a>, bank: &'p mut Bank<'a>, lane: usize) -> Self {
        Self {
            axis: c,
            bank,
            descriptors: Reader::new(c.directory, c.data, lane),
            payload: Reader::new(c.data, c.end, lane + 1),
            page: u64::MAX,
            base: c.base,
            origin: 0,
            step: u64::from(c.code == 65),
            width: if c.code == 65 { 0 } else { c.code },
            entries: 0,
            next: 0,
        }
    }

    fn enter(&mut self, p: u64) -> io::Result<()> {
        self.base = self.descriptors.word(2 * p, self.bank)?;
        let meta = self.descriptors.word(2 * p + 1, self.bank)?;
        self.origin = meta >> 8;
        self.width = meta & 127;
        self.step = (meta >> 7) & 1;
        let c = self.axis;
        let length = (c.n - p * c.page).min(c.page);
        check(
            self.width <= 64
                && self.origin + (length * self.width).div_ceil(64) <= (c.end - c.data) / 8,
            "bad page descriptor",
        )?;
        self.page = p;
        Ok(())
    }

    pub(crate) fn at(&mut self, index: u64) -> io::Result<u64> {
        check(index >= self.next && index < self.axis.n, "probe position")?;
        self.next = index + 1;
        self.entries += 1;
        let local = if self.axis.page == 0 {
            index
        } else {
            let p = index / self.axis.page;
            if self.page != p {
                self.enter(p)?;
            }
            index % self.axis.page
        };
        let delta = if self.width == 0 {
            0
        } else {
            let bit = local * self.width;
            let word = self.origin + (bit >> 6);
            let shift = bit & 63;
            let mut value = self.payload.word(word, self.bank)? >> shift;
            if shift + self.width > 64 {
                value |= self.payload.word(word + 1, self.bank)? << (64 - shift);
            }
            value & (u64::MAX >> (64 - self.width))
        };
        self.base
            .checked_add(local * self.step)
            .and_then(|x| x.checked_add(delta))
            .ok_or_else(|| invalid("axis arithmetic"))
    }

    pub(crate) fn cost(&self) -> Cost {
        Cost {
            entries: self.entries,
            descriptor_words: self.descriptors.touched,
            payload_words: self.payload.touched,
            identity: 0,
        }
    }
}
