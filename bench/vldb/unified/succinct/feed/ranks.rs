//! Temporary exact rank maps. A dense tag never pays for the gaps
//! between RDF term kinds. All four high bits remain opaque.
use super::{invalid, Bits};
use crate::contract::Work;
use std::io;

enum Search<'a> {
    Interval,
    Bitmap(Bits),
    Sorted(&'a [u64]),
}

struct Part<'a> {
    start: usize,
    low: u64,
    high: u64,
    method: Search<'a>,
}

impl<'a> Part<'a> {
    fn new(start: usize, ids: &'a [u64]) -> Self {
        let low = ids[0];
        let high = ids[ids.len() - 1];
        let span = (high - low + 1) as usize;
        let method = if span == ids.len() {
            Search::Interval
        } else if span <= 2 * ids.len() {
            Search::Bitmap(Bits::starts(span, ids.iter().map(|id| (id - low) as usize)))
        } else {
            Search::Sorted(ids)
        };
        Self {
            start,
            low,
            high,
            method,
        }
    }

    fn find(&self, id: u64) -> Option<usize> {
        if !(self.low..=self.high).contains(&id) {
            return None;
        }
        let i = (id - self.low) as usize;
        let local = match &self.method {
            Search::Interval => i,
            Search::Bitmap(bits) => {
                let w = &mut Work::default();
                if !bits.test(i, w) {
                    return None;
                }
                bits.rank(i, w)
            }
            Search::Sorted(ids) => ids.binary_search(&id).ok()?,
        };
        Some(self.start + local)
    }
}

pub(super) struct Ranks<'a>([Option<Part<'a>>; 16]);

impl<'a> Ranks<'a> {
    pub(super) fn new(ids: &'a [u64]) -> Self {
        let mut start = 0;
        Self(std::array::from_fn(|t| {
            let rest = &ids[start..];
            let len = rest.partition_point(|&id| (id >> 60) as usize == t);
            let part = (len != 0).then(|| Part::new(start, &rest[..len]));
            start += len;
            part
        }))
    }

    pub(super) fn find(&self, id: u64) -> io::Result<usize> {
        self.0[(id >> 60) as usize]
            .as_ref()
            .and_then(|part| part.find(id))
            .ok_or_else(|| invalid("unknown term in SPO feed"))
    }
}
