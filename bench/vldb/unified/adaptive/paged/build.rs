mod group;
mod partition;
use super::{checksum, screen, Entry, ARITY, CHECK, DESCRIPTOR, FOOTER, GRID, MAGIC};
use crate::{
    adaptive::{Policy, Relation},
    contract::{Index, Size, Triple},
};
pub(crate) use group::{deferred, grouped};
pub(crate) use partition::Plan;
use std::io::{self, Write};

struct Writer<'a> {
    out: &'a mut dyn Write,
    levels: Vec<Vec<Entry>>,
    layout: Directory<'a>,
    size: Size,
}

/// The wire identifier and its descriptor rules must change together.
enum Directory<'a> {
    Base(&'static [u8; 8]),
    Occupancy(Box<screen::Cascade<'a>>),
}

impl<'a> Writer<'a> {
    fn new(
        out: &'a mut dyn Write,
        cap: usize,
        policy: Policy,
        layout: Directory<'a>,
    ) -> io::Result<Self> {
        if !(1..=u32::MAX as usize).contains(&cap) || policy.route_fragments {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "expected valid u32 row limit and independent windows",
            ));
        }
        Ok(Self {
            out,
            levels: Vec::new(),
            layout,
            size: Size::default(),
        })
    }

    fn collapse(&mut self, depth: usize) -> io::Result<Entry> {
        let entries = &mut self.levels[depth];
        let mut parent = Entry::empty();
        let mut data = Vec::with_capacity(entries.len() * DESCRIPTOR);
        for child in entries.drain(..) {
            let actual = match &mut self.layout {
                Directory::Occupancy(state) => state.publish(child, depth)?,
                Directory::Base(_) => child,
            };
            parent.extend(actual.low);
            parent.extend(actual.high);
            let physical = if depth == 0
                && matches!(self.layout, Directory::Base(super::ATLAS | super::LAZY))
            {
                super::atlas::Header::physical(child.bytes)?
            } else {
                actual.bytes
            };
            parent.bytes = parent
                .bytes
                .checked_add(physical)
                .ok_or_else(|| io::Error::other("page tree size overflow"))?;
            child.append(&mut data);
        }
        if let Directory::Occupancy(state) = &mut self.layout {
            state.close(depth);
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
            if let Directory::Occupancy(state) = &mut self.layout {
                entry = state.place(entry, depth)?;
            }
            self.levels[depth].push(entry);
            if self.levels[depth].len() < ARITY {
                return Ok(());
            }
            entry = self.collapse(depth)?;
            depth += 1;
        }
    }

    fn axis_page(&mut self, data: &[u8]) -> io::Result<()> {
        self.out.write_all(data)?;
        // Include the entire incidence stream in navigation, even the
        // endpoint information that used to reside in the payload.
        self.size.framing += 12;
        self.size.navigation += (data.len() - 12) as u64;
        Ok(())
    }

    fn payload(&mut self, index: Relation) -> io::Result<u64> {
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
        Ok(payload + navigation + replicas + framing)
    }

    fn leaf(&mut self, index: Relation, mut span: Entry) -> io::Result<()> {
        span.bytes = self.payload(index)?;
        self.push(0, span)
    }

    fn finish(mut self, rows: u64, limit: u32) -> io::Result<Size> {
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
        footer.extend(match self.layout {
            Directory::Base(magic) => magic,
            Directory::Occupancy(_) => screen::MAGIC,
        });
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
    let mut writer = Writer::new(out, cap, policy, Directory::Base(MAGIC))?;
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
    writer.finish(count, cap as u32)
}

/// Pack consecutive SPO windows into rank slices of POS, optionally OPS.
/// Ties are broken in the specified orders, including for constant
/// predicates. This preserves the full-scan pending-row bound.
pub(crate) fn grid(
    input: impl IntoIterator<Item = io::Result<Triple>>,
    out: &mut dyn Write,
    cap: usize,
    plan: Plan,
    policy: Policy,
    demand: impl Fn(u64, bool, u64) -> u16,
) -> io::Result<Size> {
    let writer = Writer::new(out, cap, policy, Directory::Base(GRID))?;
    writer.strips(input, cap, plan, policy, demand)
}

/// Only independent local archives at the bounded strip capacity.
pub(crate) fn screened(
    input: impl IntoIterator<Item = io::Result<Triple>>,
    out: &mut dyn Write,
    cap: usize,
    plan: Plan,
    policy: Policy,
    mode: screen::Screening,
    estimate: &mut screen::Estimate,
) -> io::Result<Size> {
    if cap > 256
        || !matches!(
            policy.strategy,
            crate::adaptive::Strategy::Minimum {
                policy: crate::adaptive::Compression::PrivateBoth,
                ..
            }
        )
    {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "screened layout needs private supports and at most 256 rows per strip",
        ));
    }
    let layout = Directory::Occupancy(screen::Cascade::new(mode, estimate));
    let writer = Writer::new(out, cap, policy, layout)?;
    writer.strips(input, cap, plan, policy, |_, _, _| 1)
}

impl Writer<'_> {
    fn strips(
        mut self,
        input: impl IntoIterator<Item = io::Result<Triple>>,
        cap: usize,
        plan: Plan,
        policy: Policy,
        demand: impl Fn(u64, bool, u64) -> u16,
    ) -> io::Result<Size> {
        let count = partition::partition(input, cap, plan, |strip| {
            let mut entry = Entry::empty();
            let data = strip.iter().copied().map(|row| {
                entry.extend(row);
                Ok(row)
            });
            let relation = Relation::streamed(data, None, cap, policy, &demand)?;
            if let Directory::Occupancy(state) = &mut self.layout {
                state.leaf(entry, strip);
            }
            self.leaf(relation, entry)
        })?;
        self.finish(count, cap as u32)
    }
}
