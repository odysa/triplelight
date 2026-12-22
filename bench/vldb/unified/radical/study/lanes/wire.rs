//! Exactly 32 framing bytes plus the scalar arrays queried at runtime.
use super::{index::Rank, invalid, Image, Policy, Shape, LIMIT};
use std::io;

const MAGIC: &[u8; 8] = b"TLQS0001";
const HEADER: usize = 32;

struct Payload<'a>(&'a [u8]);
impl Payload<'_> {
    fn words(&mut self, count: usize) -> Vec<u64> {
        let (slice, rest) = self.0.split_at(count * 8);
        self.0 = rest;
        slice
            .chunks_exact(8)
            .map(|x| u64::from_le_bytes(x.try_into().unwrap()))
            .collect()
    }
    fn slots(&mut self, count: usize) -> Vec<u32> {
        let (slice, rest) = self.0.split_at(count * 4);
        self.0 = rest;
        slice
            .chunks_exact(4)
            .map(|x| u32::from_le_bytes(x.try_into().unwrap()))
            .collect()
    }
    fn rank(&mut self, bits: usize, count: usize) -> io::Result<Rank> {
        let words = self.words(bits.div_ceil(64));
        let before = self.slots(words.len());
        let mut total = 0;
        for (&word, &base) in words.iter().zip(&before) {
            if base != total {
                return Err(invalid("bad rank base"));
            }
            total += word.count_ones();
        }
        if total as usize != count || (bits % 64 != 0 && words.last().unwrap() >> (bits % 64) != 0)
        {
            return Err(invalid("bad rank population"));
        }
        Ok(Rank { words, before })
    }
}

impl Image {
    pub fn encode(&self) -> Vec<u8> {
        let s = self.shape;
        let mut out = Vec::with_capacity(HEADER + s.bytes());
        out.extend(MAGIC);
        for i in [s.n, s.r, s.width, s.m, s.policy as usize, 0] {
            out.extend((i as u32).to_le_bytes());
        }
        out.extend(self.starts.words.iter().flat_map(|v| v.to_le_bytes()));
        for v in [
            &self.starts.before,
            &self.select,
            &self.successor,
            &self.inverse,
        ] {
            out.extend(v.iter().flat_map(|x| x.to_le_bytes()));
        }
        out.extend(self.marks.words.iter().flat_map(|v| v.to_le_bytes()));
        for v in [&self.marks.before, &self.previous] {
            out.extend(v.iter().flat_map(|x| x.to_le_bytes()));
        }
        out.extend(self.tags.iter().flat_map(|x| x.to_le_bytes()));
        assert_eq!(out.len(), s.bytes() + HEADER);
        out
    }

    /// This is a structural parser. The caller separately checks every
    /// logical edge, in both directions, against the original source.
    pub fn open(bytes: &[u8], limit: usize) -> io::Result<Self> {
        if bytes.len() < HEADER || !bytes.starts_with(MAGIC) {
            return Err(invalid("invalid header"));
        }
        let header = |i: usize| {
            u32::from_le_bytes(bytes[8 + 4 * i..12 + 4 * i].try_into().unwrap()) as usize
        };
        let policy = match header(4) {
            0 => Policy::Posting,
            1 => Policy::Subject,
            2 => Policy::Mixed,
            3 => Policy::Dual,
            _ => return Err(invalid("invalid policy")),
        };
        let shape = Shape {
            n: header(0),
            r: header(1),
            width: header(2),
            m: header(3),
            policy,
        };
        let Shape { n, r, width, m, .. } = shape;
        if header(5) != 0
            || n > LIMIT
            || r > n
            || (n == 0) != (r == 0)
            || m > r
            || policy == Policy::Dual && m != 0
            || width > n.max(1)
            || width != 0 && width * r != n
            || shape.bytes() > limit
            || shape.bytes() + HEADER != bytes.len()
        {
            return Err(invalid("inconsistent dimensions or capacity"));
        }
        let mut payload = Payload(&bytes[HEADER..]);
        let starts = payload.rank(if width == 0 { n } else { 0 }, shape.selects())?;
        let select = payload.slots(shape.selects());
        if width == 0 {
            for (k, &value) in select.iter().enumerate() {
                let i = value as usize;
                if i >= n
                    || k == 0 && i != 0
                    || k > 0 && select[k - 1] >= value
                    || starts.words[i / 64] & (1 << (i % 64)) == 0
                {
                    return Err(invalid("invalid interval select"));
                }
            }
        }
        let successor = payload.slots(r);
        let inverse = payload.slots(shape.copies());
        let marks = payload.rank(if m == 0 { 0 } else { r }, m)?;
        let previous = payload.slots(m);
        let tags = payload.words(shape.tag_words());
        for &index in successor.iter().chain(&inverse).chain(&previous) {
            if index as usize >= r {
                return Err(invalid("stored slot outside range"));
            }
        }
        if r % 64 != 0 && tags.last().is_some_and(|w| w >> (r % 64) != 0) {
            return Err(invalid("nonzero tag padding"));
        }
        assert!(payload.0.is_empty());
        Ok(Self {
            shape,
            starts,
            select,
            successor,
            inverse,
            marks,
            previous,
            tags,
        })
    }

    pub fn report(&self) {
        let s = self.shape;
        let arrays = 8
            * (self.starts.words.capacity() + self.marks.words.capacity() + self.tags.capacity())
            + 4 * (self.starts.before.capacity()
                + self.select.capacity()
                + self.successor.capacity()
                + self.inverse.capacity()
                + self.marks.before.capacity()
                + self.previous.capacity());
        assert_eq!(arrays, s.bytes());
        let reversed: u32 = self.tags.iter().map(|x| x.count_ones()).sum();
        println!("slots={} representatives={} width={} points={} reversed={reversed} decoder={:?} resident={} header={HEADER} fixed={}",s.n,s.r,s.width,s.m,s.policy,s.bytes(),size_of::<Self>());
    }
}
