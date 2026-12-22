//! Pair adjacent object labels in a consecutive range of reversed
//! prefix residues. Only the resulting interval has a final plane.
mod book;
pub(super) use book::Book;
mod query;

use super::{malformed, width, Bands, Bits, Code, Decoder, Encoder, Head, Matrix, Work};
use std::io;

#[derive(Clone, Copy)]
pub(in super::super) enum Terminal {
    Price,
    Force,
    First,
    Last,
}

impl Terminal {
    pub(in super::super) fn requested() -> Option<Self> {
        match std::env::var("TL_SUCCINCT_TERMINAL").as_deref() {
            Ok("price") => Some(Self::Price),
            Ok("force") => Some(Self::Force),
            Ok("first") => Some(Self::First),
            Ok("last") => Some(Self::Last),
            _ => None,
        }
    }
}

pub(super) struct Tail {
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
            let (q, bit) = book.join(x.value());
            *x = C::ordinal(2 * q + bit);
        }
        let mut high = C::finish(input, sigma, false);
        let (start, bits) = high.clip(book.interval());
        Self::clipped(starts, high, Tail { book, start, bits })
    }

    pub(in super::super) fn decode_clip(
        input: &mut Decoder,
        n: usize,
        m: usize,
        sigma: usize,
    ) -> io::Result<Self> {
        let book = Book::open(sigma, input.number()?).ok_or_else(malformed)?;
        if sigma > n || n > 1 << 31 {
            return Err(malformed());
        }
        let k = 1 << (width(sigma) - 1);
        input.require(Bits::stream_bytes(n) * width(sigma) as u128)?;
        let starts = Bits::decode(input, n)?;
        if !starts.valid_starts(m) {
            return Err(malformed());
        }
        let high = Matrix::decode(input, n, k, false)?;
        let span = high.residues(book.interval());
        let bits = Bits::decode(input, span.len())?;
        let tail = Tail {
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
        matches!(self.head, Head::Clipped(_))
    }
}

impl Clip<'_> {
    pub(super) fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        out.header(&[self.tail.book.tag() as u64])?;
        self.starts.encode(out)?;
        self.high.encode(out)?;
        self.tail.bits.encode(out)
    }
}
