//! Pair adjacent object labels in a consecutive range of reversed
//! prefix residues. Only the resulting interval has a final plane.
mod book;
pub(super) use book::Book;
mod query;

use super::super::bits::RowPath;
use super::{malformed, width, Bands, Bits, Code, Decoder, Encoder, Head, Matrix, Work};
use std::io;

#[derive(Clone, Copy)]
pub(in super::super) enum Terminal {
    Singleton,
    Compose,
    Project,
    Price,
    Force,
    First,
    Last,
}

impl Terminal {
    pub(in super::super) fn requested() -> Option<Self> {
        match std::env::var("TL_SUCCINCT_TERMINAL").as_deref() {
            Ok("singleton") => Some(Self::Singleton),
            Ok("compose") => Some(Self::Compose),
            Ok("project") => Some(Self::Project),
            Ok("price") => Some(Self::Price),
            Ok("force") => Some(Self::Force),
            Ok("first") => Some(Self::First),
            Ok("last") => Some(Self::Last),
            _ => None,
        }
    }
}

#[derive(Clone, Copy, PartialEq)]
enum Gather {
    Off,
    Direct,
    Carry,
}

impl Gather {
    fn requested() -> Self {
        match std::env::var("TL_SUCCINCT_TERMINAL_GATHER").as_deref() {
            Ok("direct") => Self::Direct,
            Ok("carry") => Self::Carry,
            _ => Self::Off,
        }
    }
}

pub(super) struct Tail {
    gather: Gather,
    book: Book,
    start: usize,
    bits: Bits,
}

pub(super) struct Clip<'a> {
    starts: &'a Bits,
    high: &'a Matrix,
    tail: &'a Tail,
}

impl Bands {
    fn clipped(starts: Bits, labels: Matrix, tail: Tail) -> Self {
        Self {
            starts,
            labels,
            head: Head::Clipped(Box::new(tail)),
            shift: 0,
            child: None,
            excess: None,
            navigation: Default::default(),
        }
    }

    pub(super) fn assemble_clip<C: Code>(
        mut input: Vec<C>,
        starts: Bits,
        sigma: usize,
        book: Book,
    ) -> Self {
        for x in &mut input {
            *x = C::ordinal(book.encode(x.value()));
        }
        Self::assembled_digits(input, starts, sigma, book)
    }

    pub(super) fn assembled_digits<C: Code>(
        input: Vec<C>,
        starts: Bits,
        sigma: usize,
        book: Book,
    ) -> Self {
        let mut high = C::finish(input, sigma, false);
        let (start, bits) = high.clip(book.interval());
        Self::clipped(
            starts,
            high,
            Tail {
                book,
                start,
                bits,
                gather: Gather::requested(),
            },
        )
    }

    pub(in super::super) fn decode_clip(
        input: &mut Decoder,
        n: usize,
        m: usize,
        sigma: usize,
        singleton: bool,
    ) -> io::Result<Self> {
        let book = Book::open(sigma, input.number()?).ok_or_else(malformed)?;
        if sigma > n || n > 1 << 31 {
            return Err(malformed());
        }
        let k = 1 << (width(sigma) - 1);
        let full = width(sigma) - usize::from(singleton);
        input.require(Bits::stream_bytes(n) * full as u128)?;
        let starts = if singleton {
            if n != m {
                return Err(malformed());
            }
            Bits::starts(0, std::iter::empty())
        } else {
            let starts = Bits::decode(input, n)?;
            if !starts.valid_starts(m) {
                return Err(malformed());
            }
            starts
        };
        let high = Matrix::decode(input, n, k, false)?;
        let span = high.residues(book.interval());
        let bits = Bits::decode(input, span.len())?;
        let tail = Tail {
            gather: Gather::requested(),
            book,
            start: span.start,
            bits,
        };
        let mut w = Work::default();
        let (q, b) = book.join(sigma - 1);
        let (lower, end) = high.lower_span(0..n, q, &mut w);
        if end.is_empty() || lower + end.len() != n {
            return Err(malformed());
        }
        // A final incomplete pair may use only its lower member.
        if b == 0
            && book.split(q).1
            && tail.bits.rank(end.end - span.start, &mut w)
                != tail.bits.rank(end.start - span.start, &mut w)
        {
            return Err(malformed());
        }
        Ok(Self::clipped(starts, high, tail))
    }

    pub(super) fn clip(&self) -> Option<Clip<'_>> {
        if let Head::Clipped(tail) = &self.head {
            Some(Clip {
                starts: &self.starts,
                high: &self.labels,
                tail,
            })
        } else {
            None
        }
    }

    pub(in super::super) fn is_clipped(&self) -> bool {
        matches!(self.head, Head::Clipped(_)) || self.tree().is_some_and(|tree| tree.composed())
    }
}

impl<'a> Clip<'a> {
    pub(super) fn new(starts: &'a Bits, high: &'a Matrix, tail: &'a Tail) -> Self {
        Self { starts, high, tail }
    }
    pub(super) fn flag_label(&self, code: usize, path: &mut RowPath<'a>) -> usize {
        let (q, bit) = self.tail.book.join(code);
        if self.tail.book.split(q).1 {
            path.residue(&self.tail.bits, self.tail.start, bit != 0);
        }
        q
    }
    pub(super) fn split_digit(&self, q: usize) -> (usize, Option<(&'a Bits, usize)>) {
        let (x, pair) = self.tail.book.split(q);
        (x, pair.then_some((&self.tail.bits, self.tail.start)))
    }
    pub(super) fn capacity(&self) -> usize {
        self.tail.book.capacity()
    }

    pub(super) fn last_len(&self) -> usize {
        self.tail.bits.len()
    }

    pub(super) fn restore_codes(&self, out: &mut [u32], tmp: &mut [u32], w: &mut Work) {
        self.high
            .restore_tail(&self.tail.bits, self.tail.start, out, tmp, w);
    }

    pub(super) fn decode_codes(&self, out: &mut [u32], w: &mut Work) {
        w.buffered += out.len() as u64;
        for x in out {
            let (base, pair) = self.tail.book.split((*x >> 1) as usize);
            debug_assert!(pair || *x & 1 == 0);
            *x = base as u32 + (*x & 1);
        }
    }

    pub(super) fn gathers(&self) -> bool {
        self.tail.gather != Gather::Off
    }

    /// Child traversal has already computed the terminal slot for each
    /// high prefix. Complete the ordinal there, then undo the stable
    /// partitions once for a whole packet of labels.
    pub(super) fn gather(
        &self,
        range: std::ops::Range<usize>,
        codes: &mut [u32],
        tmp: &mut [u32],
        path: &mut [u64],
        w: &mut Work,
    ) {
        debug_assert!(self.gathers());
        if !path.is_empty() {
            self.high.sweep_packet(
                range,
                Some((&self.tail.bits, self.tail.start)),
                codes,
                tmp,
                path,
                w,
            );
            self.decode_codes(codes, w);
            return;
        }
        let (mut cached, mut word) = (usize::MAX, 0);
        self.high.decode_by(
            range,
            (self.high.remaining(), 0),
            codes,
            tmp,
            w,
            |q, i, w| {
                let (x, pair) = self.tail.book.split(q as usize);
                let bit = if pair {
                    let j = i - self.tail.start;
                    if self.tail.gather == Gather::Direct || j / 64 != cached {
                        cached = j / 64;
                        word = self.tail.bits.slice(cached * 64, 64, w);
                    }
                    ((word >> (j % 64)) & 1) as u32
                } else {
                    0
                };
                x as u32 + bit
            },
        );
    }

    pub(super) fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        out.header(&[self.tail.book.tag() as u64])?;
        self.starts.encode(out)?;
        self.high.encode(out)?;
        self.tail.bits.encode(out)
    }
}

#[cfg(test)]
mod packets;
