//! Ascending sparse logical positions on original SEG packed axes.
//! Fixed buffers charge every fetched byte, including packed neighbors.
use super::Column;
use crate::{check, invalid};
use std::{fs::File, io, os::unix::fs::FileExt};

const CHUNK: usize = 4096;

struct Reader<'a> {
    file: &'a File,
    start: u64,
    end: u64,
    base: u64,
    previous: u64,
    cache: [u8; CHUNK],
    touched: u64,
    loaded: u64,
}

impl<'a> Reader<'a> {
    fn new(file: &'a File, start: u64, end: u64) -> Self {
        Self {
            file,
            start,
            end,
            base: u64::MAX,
            previous: u64::MAX,
            cache: [0; CHUNK],
            touched: 0,
            loaded: 0,
        }
    }

    fn word(&mut self, pos: u64) -> io::Result<u64> {
        check(pos < (self.end - self.start) / 8, "packed extent")?;
        let offset = pos * 8;
        if pos != self.previous {
            check(
                self.previous == u64::MAX || self.previous < pos,
                "nonmonotone word",
            )?;
            self.previous = pos;
            self.touched += 1;
        }
        let base = offset & !(CHUNK as u64 - 1);
        if base != self.base {
            let n = (self.end - self.start - base).min(CHUNK as u64);
            self.file
                .read_exact_at(&mut self.cache[..n as usize], self.start + base)?;
            self.loaded += n;
            self.base = base;
        }
        let at = (offset - base) as usize;
        Ok(u64::from_le_bytes(
            self.cache[at..at + 8].try_into().unwrap(),
        ))
    }
}

#[derive(Default, Clone, Copy)]
pub(crate) struct Cost {
    pub entries: u64,
    pub descriptor_words: u64,
    pub payload_words: u64,
    pub fetched: u64,
    pub identity: u64,
}

pub(crate) struct Access<'a> {
    axis: Column<'a>,
    descriptors: Reader<'a>,
    payload: Reader<'a>,
    page: u64,
    base: u64,
    origin: u64,
    step: u64,
    width: u64,
    entries: u64,
    next: u64,
}

impl<'a> Access<'a> {
    pub(crate) fn new(c: Column<'a>) -> Self {
        Self {
            axis: c,
            descriptors: Reader::new(c.source, c.directory, c.data),
            payload: Reader::new(c.source, c.data, c.end),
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
        self.base = self.descriptors.word(2 * p)?;
        let meta = self.descriptors.word(2 * p + 1)?;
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
            let mut value = self.payload.word(word)? >> shift;
            if shift + self.width > 64 {
                value |= self.payload.word(word + 1)? << (64 - shift);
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
            fetched: self.descriptors.loaded + self.payload.loaded,
            identity: 0,
        }
    }
}
