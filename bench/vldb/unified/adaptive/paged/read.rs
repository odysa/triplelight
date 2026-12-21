use super::{checksum, guard, read_word, Entry, ARITY, CHECK, DESCRIPTOR, FOOTER, MAGIC};
use crate::{
    adaptive::Relation,
    contract::{Index, Order, Triple, Work, ORDERS},
};
use std::io::{self, Read, Seek, SeekFrom};

/// All file bytes are counted in addition to local index accesses.
#[derive(Default)]
pub(crate) struct Traffic {
    pub(crate) directory: u64,
    pub(crate) images: u64,
    pub(crate) leaves: u64,
    pub(crate) parts: u64,
    pub(crate) local: Work,
}

#[derive(Clone, Copy)]
pub(crate) struct Query<'a> {
    order: Order,
    prefix: &'a [u64],
    lo: u64,
    hi: Option<u64>,
}

impl<'a> Query<'a> {
    pub(crate) fn new(
        order: Order,
        prefix: &'a [u64],
        lo: u64,
        hi: Option<u64>,
    ) -> io::Result<Self> {
        if !ORDERS.contains(&order) || prefix.len() > 3 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "invalid prefix",
            ));
        }
        if !order[prefix.len()..].is_sorted() {
            return Err(io::Error::new(
                io::ErrorKind::Unsupported,
                "requires a global merge",
            ));
        }
        // A fully fixed key has no next coordinate to restrict.
        let (lo, hi) = if prefix.len() == 3 {
            (0, None)
        } else {
            (lo, hi)
        };
        Ok(Self {
            order,
            prefix,
            lo,
            hi,
        })
    }

    fn overlaps(&self, e: &Entry) -> bool {
        for (&v, &k) in self.prefix.iter().zip(&self.order) {
            if v < e.low[k] || v > e.high[k] {
                return false;
            }
        }
        self.order
            .get(self.prefix.len())
            .is_none_or(|&k| e.high[k] >= self.lo && self.hi.is_none_or(|hi| hi > e.low[k]))
    }
}

#[derive(Clone, Copy)]
struct Span {
    start: u64,
    bytes: u64,
    rows: u64,
    height: u32,
}

pub(crate) struct Archive<R> {
    source: R,
    root: Span,
    cap: u64,
}

impl<R: Read + Seek> Archive<R> {
    pub(crate) fn open(mut source: R, traffic: &mut Traffic) -> io::Result<Self> {
        let bytes = source.seek(SeekFrom::End(-(FOOTER as i64)))?;
        let mut data = [0u8; FOOTER];
        source.read_exact(&mut data)?;
        traffic.directory += FOOTER as u64;
        let (head, tail) = data.split_at(FOOTER - CHECK);
        guard(&head[..8] == MAGIC && checksum(head) == tail)?;
        let rows = read_word(&head[8..]);
        let cap = u64::from(u32::from_le_bytes(head[16..].try_into().unwrap()));
        guard(cap != 0 && (bytes == 0) == (rows == 0))?;
        let mut remaining = rows.div_ceil(cap);
        let mut height = 0;
        while remaining > 1 {
            remaining = remaining.div_ceil(ARITY as u64);
            height += 1;
        }
        Ok(Self {
            source,
            cap,
            root: Span {
                start: 0,
                bytes,
                rows,
                height,
            },
        })
    }

    fn leaf(
        &mut self,
        span: Span,
        q: Query<'_>,
        t: &mut Traffic,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> io::Result<bool> {
        guard(span.bytes >= 28)?;
        let mut bytes = vec![0u8; usize::try_from(span.bytes).map_err(io::Error::other)?];
        self.source.seek(SeekFrom::Start(span.start))?;
        self.source.read_exact(&mut bytes)?;
        t.images += span.bytes;
        t.leaves += 1;
        guard(&bytes[..8] == b"TLTILE01" && read_word(&bytes[12..]) == span.rows)?;
        t.parts += u64::from(u32::from_le_bytes(bytes[8..12].try_into().unwrap()));
        let leaf = Relation::open(&bytes)?;
        let mut more = true;
        leaf.visit(q.order, q.prefix, q.lo, q.hi, &mut t.local, &mut |r| {
            more = emit(r);
            more
        });
        Ok(more)
    }

    fn walk(
        &mut self,
        span: Span,
        q: Query<'_>,
        t: &mut Traffic,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> io::Result<bool> {
        if span.height == 0 {
            return self.leaf(span, q, t, emit);
        }
        // This height spans at most 64 children and all but the last
        // child contain a complete power of 64 windows.
        let height = span.height - 1;
        let width = self.cap * (ARITY as u64).pow(height);
        let n = span.rows.div_ceil(width);
        let len = n * DESCRIPTOR as u64 + CHECK as u64;
        guard(n > 0 && n <= ARITY as u64 && len < span.bytes)?;
        let at = span.start + (span.bytes - len);
        self.source.seek(SeekFrom::Start(at))?;
        let mut data = vec![0u8; len as usize];
        self.source.read_exact(&mut data)?;
        t.directory += len;
        let (entries, tail) = data.split_at(data.len() - CHECK);
        guard(checksum(entries) == tail)?;
        let (mut start, mut remaining) = (span.start, span.rows);
        for raw in entries.as_chunks::<DESCRIPTOR>().0 {
            let entry = Entry::read(raw)?;
            guard(entry.bytes <= at - start)?;
            let rows = remaining.min(width);
            let child = Span {
                start,
                bytes: entry.bytes,
                rows,
                height,
            };
            if q.overlaps(&entry) && !self.walk(child, q, t, emit)? {
                return Ok(false);
            }
            start += entry.bytes;
            remaining -= rows;
        }
        guard(start == at && remaining == 0)?;
        Ok(true)
    }

    pub(crate) fn visit(
        &mut self,
        q: Query<'_>,
        traffic: &mut Traffic,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> io::Result<()> {
        if self.root.rows > 0 && (q.prefix.len() == 3 || q.hi.is_none_or(|hi| hi > q.lo)) {
            self.walk(self.root, q, traffic, emit)?;
        }
        Ok(())
    }
}
