use super::{checksum, Entry, ARITY, CHECK, DESCRIPTOR, FOOTER, GRID, MAGIC};
use crate::{
    adaptive::{Policy, Relation},
    contract::{Index, Size, Triple},
};
use std::io::{self, Write};

struct Writer<'a> {
    out: &'a mut dyn Write,
    levels: Vec<Vec<Entry>>,
    size: Size,
}

impl<'a> Writer<'a> {
    fn new(out: &'a mut dyn Write, cap: usize, policy: Policy) -> io::Result<Self> {
        if !(1..=u32::MAX as usize).contains(&cap) || policy.route_fragments {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "expected valid u32 row limit and independent windows",
            ));
        }
        Ok(Self {
            out,
            levels: Vec::new(),
            size: Size::default(),
        })
    }

    fn collapse(&mut self, depth: usize) -> io::Result<Entry> {
        let entries = &mut self.levels[depth];
        let mut parent = Entry::empty();
        let mut data = Vec::with_capacity(entries.len() * DESCRIPTOR);
        for child in entries.drain(..) {
            parent.extend(child.low);
            parent.extend(child.high);
            parent.bytes = parent
                .bytes
                .checked_add(child.bytes)
                .ok_or_else(|| io::Error::other("page tree size overflow"))?;
            child.append(&mut data);
        }
        self.out.write_all(&data)?;
        self.out.write_all(&checksum(&data))?;
        parent.bytes = parent
            .bytes
            .checked_add((data.len() + CHECK) as u64)
            .ok_or_else(|| io::Error::other("page tree size overflow"))?;
        self.size.navigation += data.len() as u64;
        self.size.framing += CHECK as u64;
        Ok(parent)
    }

    fn push(&mut self, mut depth: usize, mut entry: Entry) -> io::Result<()> {
        loop {
            if self.levels.len() == depth {
                self.levels.push(Vec::new());
            }
            self.levels[depth].push(entry);
            if self.levels[depth].len() < ARITY {
                return Ok(());
            }
            entry = self.collapse(depth)?;
            depth += 1;
        }
    }

    fn leaf(&mut self, index: Relation, mut span: Entry) -> io::Result<()> {
        let Size {
            payload,
            navigation,
            replicas,
            framing,
        } = index.size();
        index.write(self.out)?;
        self.size.payload += payload;
        self.size.navigation += navigation;
        self.size.replicas += replicas;
        self.size.framing += framing;
        span.bytes = payload + navigation + replicas + framing;
        self.push(0, span)
    }

    fn finish(mut self, rows: u64, limit: u32, magic: &[u8; 8]) -> io::Result<Size> {
        let mut depth = 0;
        while depth + 1 < self.levels.len() {
            if !self.levels[depth].is_empty() {
                let entry = self.collapse(depth)?;
                self.push(depth + 1, entry)?;
            }
            depth += 1;
        }
        if self.levels.last().is_some_and(|roots| roots.len() > 1) {
            self.collapse(depth)?;
        }
        let mut footer = Vec::with_capacity(FOOTER - CHECK);
        footer.extend(magic);
        footer.extend(rows.to_le_bytes());
        footer.extend(limit.to_le_bytes());
        self.out.write_all(&footer)?;
        self.out.write_all(&checksum(&footer))?;
        self.size.framing += FOOTER as u64;
        Ok(self.size)
    }
}

/// Truncated output after any error must be discarded by the caller.
/// Input is a strictly sorted set. The sink starts at file offset zero.
pub(crate) fn write(
    input: impl IntoIterator<Item = io::Result<Triple>>,
    out: &mut dyn Write,
    cap: usize,
    policy: Policy,
    demand: impl Fn(u64, bool, u64) -> u16,
) -> io::Result<Size> {
    let mut writer = Writer::new(out, cap, policy)?;
    let mut source = input.into_iter().fuse();
    let mut previous = None;
    let mut count = 0u64;
    loop {
        let mut entry = Entry::empty();
        let mut n = 0usize;
        let window = source.by_ref().take(cap).map(|triple| {
            let row = triple?;
            if n == 0 && previous.is_some_and(|last| last >= row) {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidData,
                    "expected ascending SPO",
                ));
            }
            previous = Some(row);
            n += 1;
            entry.extend(row);
            Ok(row)
        });
        let leaf = Relation::streamed(window, None, cap, policy, &demand)?;
        if n != 0 {
            count = count
                .checked_add(n as u64)
                .ok_or_else(|| io::Error::other("triple count overflow"))?;
            writer.leaf(leaf, entry)?;
        }
        if n < cap {
            break;
        }
    }
    writer.finish(count, cap as u32, MAGIC)
}

/// Pack consecutive SPO windows into rank slices of POS, then OPS.
/// Ties are broken in the specified orders, including for constant
/// predicates. This preserves the full-scan pending-row bound.
pub(crate) fn grid(
    input: impl IntoIterator<Item = io::Result<Triple>>,
    out: &mut dyn Write,
    cap: usize,
    factor: usize,
    policy: Policy,
    demand: impl Fn(u64, bool, u64) -> u16,
) -> io::Result<Size> {
    let mut writer = Writer::new(out, cap, policy)?;
    let invalid = || io::Error::new(io::ErrorKind::InvalidInput, "invalid grid dimensions");
    let group = cap.checked_mul(factor).ok_or_else(invalid)?;
    let width = group.checked_mul(factor).ok_or_else(invalid)?;
    if !factor.is_power_of_two() || width > isize::MAX as usize / size_of::<Triple>() {
        return Err(invalid());
    }
    let mut source = input.into_iter().fuse();
    let mut window = Vec::new();
    let mut previous = None;
    let mut count = 0u64;
    loop {
        window.clear();
        for row in source.by_ref().take(width) {
            let row = row?;
            if previous.is_some_and(|last| last >= row) {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidData,
                    "expected ascending SPO",
                ));
            }
            previous = Some(row);
            window.push(row);
        }
        count = count
            .checked_add(window.len() as u64)
            .ok_or_else(|| io::Error::other("triple count overflow"))?;
        window.sort_unstable_by_key(|&[s, p, o]| [p, o, s]);
        for band in window.chunks_mut(group) {
            band.sort_unstable_by_key(|&[s, p, o]| [o, p, s]);
            for strip in band.chunks_mut(cap) {
                strip.sort_unstable();
                let mut entry = Entry::empty();
                let data = strip.iter().copied().map(|row| {
                    entry.extend(row);
                    Ok(row)
                });
                writer.leaf(Relation::streamed(data, None, cap, policy, &demand)?, entry)?;
            }
        }
        if window.len() < width {
            return writer.finish(count, cap as u32, GRID);
        }
    }
}
