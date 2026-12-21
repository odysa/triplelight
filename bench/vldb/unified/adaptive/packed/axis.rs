//! Account for navigation derived while an archive leaf is open.
//! Slot permutations are local and disappear with the leaf.
use super::{guard, lower, Field, Input, Packed, Sink, Work};
use std::io;
mod cycle;
pub(in crate::adaptive) use cycle::{Layout, SlotRanks};

#[derive(Default, Debug, Clone, Copy)]
pub(crate) struct Synthesis {
    pub(crate) parts: u64,
    pub(crate) rows: u64,
    pub(crate) representatives: u64,
    pub(crate) planes: u64,
    pub(crate) reads: u64,
    pub(crate) peak: u64,
    pub(crate) reorder_reads: u64,
    pub(crate) reorder_slots: u64,
}

impl Synthesis {
    fn restore_order(&mut self, n: usize, marked: bool, moved: usize) {
        // One read of each rank, one mark per slot if present and one
        // read of each moved rank. Write counts are reported separately.
        let reads = (n + n * usize::from(marked) + moved) as u64;
        self.reads += reads;
        self.reorder_reads += reads;
        self.reorder_slots += moved as u64;
    }

    fn fragment(&mut self, n: usize, d: usize, carrier_reads: u64) {
        let lane = n.div_ceil(8);
        let width = (usize::BITS - (d - 1).leading_zeros()) as usize;
        self.parts += 1;
        self.rows += n as u64;
        self.representatives += d as u64;
        self.planes += (lane * width) as u64;
        self.reads += carrier_reads;
        self.peak = self.peak.max(2 * n as u64);
    }

    pub(in crate::adaptive) fn charge(&mut self, leaf: Self, work: &mut Work) {
        self.parts += leaf.parts;
        self.rows += leaf.rows;
        self.representatives += leaf.representatives;
        self.planes += leaf.planes;
        self.reads += leaf.reads;
        self.reorder_reads += leaf.reorder_reads;
        self.reorder_slots += leaf.reorder_slots;
        self.peak = self
            .peak
            .max(leaf.representatives + leaf.planes + leaf.peak);
        work.sorted += leaf.rows;
        work.buffered += 3 * leaf.rows + leaf.representatives + leaf.reorder_slots;
        work.read_bytes += leaf.reads;
    }
}

struct Representatives {
    slots: Box<[u8]>,
    reads: u16,
    layout: Layout,
}

impl Representatives {
    fn new(slots: Box<[u8]>, width: usize, layout: Layout) -> Self {
        // Each of at most 256 representatives costs at most 18 bytes.
        let reads = slots
            .iter()
            .map(|&slot| {
                let shift = usize::from(slot) * width % 64;
                // One representative byte, one width byte, one or two packed words.
                10 + 8 * u16::from(shift + width > 64)
            })
            .sum();
        Self {
            slots,
            reads,
            layout,
        }
    }
}

/// Ordinary labels retain their full u32 alphabet length. Events
/// have at most 256 slots, leaving spare high bits in that count.
#[derive(Clone, Copy)]
enum Form {
    Labels,
    Events(Layout),
}

impl Form {
    const EXTENDED: usize = 1 << 31;

    fn fields(self, len: usize, width: usize) -> (usize, u8) {
        match self {
            Self::Labels => (len, width as u8),
            Self::Events(Layout::Ascending) => (len, 128 + width as u8),
            Self::Events(Layout::Cyclic) if width == 64 => (len, 128),
            Self::Events(Layout::Cyclic) => (len, 192 + width as u8),
            Self::Events(Layout::Expanded) => (len | Self::EXTENDED, 128 + width as u8),
        }
    }

    fn parse(count: usize, tag: u8) -> io::Result<(Self, usize, usize)> {
        if tag <= 64 {
            return Ok((Self::Labels, count, usize::from(tag)));
        }
        guard(tag >= 128)?;
        let (mode, width) = match tag {
            128 => (Layout::Cyclic, 64),
            129..=192 => (Layout::Ascending, tag - 128),
            _ => (Layout::Cyclic, tag - 192),
        };
        let layout = if count & Self::EXTENDED != 0 {
            guard(mode == Layout::Ascending)?;
            Layout::Expanded
        } else {
            mode
        };
        Ok((
            Self::Events(layout),
            count & !Self::EXTENDED,
            usize::from(width),
        ))
    }
}

/// Ordinarily one delta per label. When occurrences own an axis,
/// the same column names every position in major order. In that case
/// a rank points at a representative occurrence, with no copied ID table.
pub(in crate::adaptive) struct Axis {
    first: u64,
    gaps: Packed,
    representatives: Option<Representatives>,
}

/// The count operator can consume an event column in its native
/// run order without asking for a dictionary or inverse matrix.
enum Column {
    Labels(Axis),
    Events(Occurrences),
}

impl Column {
    /// Decode the physical type before deciding whether to consume
    /// an event stream directly or reconstruct a logical rank axis.
    fn read(src: &mut Input, n: usize) -> io::Result<Self> {
        let first = src.u64()?;
        let count = src.u32()?;
        let (form, count, width) = Form::parse(count, src.u8()?)?;
        guard((1..=n).contains(&count))?;
        if let Form::Events(layout) = form {
            guard(count == n && n <= 256)?;
            return Ok(Self::Events(Occurrences {
                layout,
                first,
                gaps: Packed::body(src, n, width)?,
            }));
        }
        let gaps = Packed::body(src, count, width)?;
        Axis::dictionary(first, gaps).map(Column::Labels)
    }
}

pub(super) struct Occurrences {
    layout: Layout,
    first: u64,
    gaps: Packed,
}

pub(super) struct Slot {
    pub(super) index: usize,
    pub(super) value: u64,
    pub(super) owner: usize,
    pub(super) fresh: bool,
    pub(super) piece: usize,
    pub(super) delivery: [u8; 4],
    pub(super) end: bool,
}

impl Occurrences {
    /// Unverified origin and physical ordering for a prospective
    /// ordered scan. Only validation can admit the resulting cursor.
    pub(super) fn scan_header(&self) -> (u64, bool) {
        (self.first, self.layout != Layout::Ascending)
    }

    /// The direct count and ordered-reader operators share one
    /// validation pass. Any constructed cursor remains private
    /// until every value and every boundary has passed.
    pub(super) fn validated(
        &self,
        ends: impl ExactSizeIterator<Item = bool>,
        w: &mut Work,
        mut accept: impl FnMut(Slot) -> io::Result<()>,
    ) -> io::Result<(u64, usize)> {
        guard(ends.len() == self.gaps.len)?;
        let mut owner = 0;
        let mut order = cycle::Sequence::default();
        let (mut lo, mut hi) = (u64::MAX, 0);
        for (index, (value, end)) in self.sweep(w).zip(ends).enumerate() {
            let (fresh, piece, cut) = order.push(index, value, end)?;
            accept(Slot {
                index,
                value,
                owner,
                fresh,
                piece,
                delivery: cut.delivery(),
                end,
            })?;
            owner += usize::from(end);
            lo = lo.min(value);
            hi = hi.max(value);
        }
        order.finish(self.layout)?;
        Ok((self.base(lo, hi)?, owner))
    }
    fn sweep(&self, w: &mut Work) -> impl ExactSizeIterator<Item = u64> + '_ {
        w.read_bytes += 8;
        self.gaps.sweep(w)
    }

    pub(super) fn offset(&self, slot: usize, w: &mut Work) -> u64 {
        self.gaps.get(slot, w)
    }

    /// Check after a complete pass and before translating any offset.
    fn base(&self, min: u64, max: u64) -> io::Result<u64> {
        let tail = self.gaps.len * self.gaps.width % 64;
        guard(
            min == 0
                && self.first.checked_add(max).is_some()
                && 64 - max.leading_zeros() as usize == self.gaps.width
                && (tail == 0 || self.gaps.words.last().unwrap() >> tail == 0),
        )?;
        Ok(self.first)
    }
}

/// Estimates and uncharged bounds for planning. Actual lookups
/// and sweeps go through Axis and debit the caller's work meter.
pub(in crate::adaptive) struct Header<'a>(&'a Axis);

impl Header<'_> {
    pub(in crate::adaptive) fn sweep_bytes(&self) -> u64 {
        13 + self
            .0
            .representatives
            .as_ref()
            .map_or(8 * self.0.gaps.words.len() as u64, |r| u64::from(r.reads))
    }

    /// Lower bound on the work of rank(). Its 13-byte header
    /// supplies the base, number of labels and packed gap width.
    pub(in crate::adaptive) fn probe_floor(&self, id: u64, in_bounds: bool) -> u64 {
        if self.0.gaps.width == 0 {
            return 13 + 9 * u64::from(id.saturating_sub(self.0.first) < self.0.len() as u64);
        }
        if id <= self.0.first {
            return 13 + 17;
        }
        let steps = (self.0.len() + 1).ilog2();
        13 + 17 * (u64::from(steps) + u64::from(in_bounds))
    }

    pub(in crate::adaptive) fn base(&self) -> u64 {
        self.0.first
    }
}

impl Axis {
    pub(in crate::adaptive) fn header(&self) -> Header<'_> {
        Header(self)
    }

    pub(in crate::adaptive) fn sweep(
        &self,
        w: &mut Work,
    ) -> impl ExactSizeIterator<Item = u64> + '_ {
        let mut local = Work::default();
        let mut ordered = self.gaps.sweep(if self.representatives.is_some() {
            w.read_bytes += self.header().sweep_bytes();
            &mut local
        } else {
            w.read_bytes += 8;
            w
        });
        (0..self.len()).map(move |i| {
            self.first
                + if let Some(reps) = &self.representatives {
                    self.gaps.get(usize::from(reps.slots[i]), &mut local)
                } else {
                    i as u64 + ordered.next().unwrap()
                }
        })
    }

    fn occurrences(labels: &[u64], ranks: &[u8], layout: Layout) -> Self {
        let first = labels[0];
        let mut slots = vec![0u8; labels.len()];
        for (i, &r) in ranks.iter().enumerate().rev() {
            slots[usize::from(r)] = u8::try_from(i).unwrap();
        }
        let values: Vec<_> = ranks
            .iter()
            .map(|&r| labels[usize::from(r)] - first)
            .collect();
        let gaps = Packed::new(&values);
        let representatives = Some(Representatives::new(
            slots.into_boxed_slice(),
            gaps.width,
            layout,
        ));
        Self {
            first,
            gaps,
            representatives,
        }
    }

    fn new(values: &[u64]) -> Self {
        let first = values[0];
        let gaps: Vec<_> = values
            .iter()
            .enumerate()
            .map(|(i, &v)| v - first - i as u64)
            .collect();
        Self {
            first,
            gaps: Packed::new(&gaps),
            representatives: None,
        }
    }

    pub(in crate::adaptive) fn len(&self) -> usize {
        self.representatives
            .as_ref()
            .map_or(self.gaps.len, |r| r.slots.len())
    }

    pub(in crate::adaptive) fn id(&self, rank: usize, work: &mut Work) -> u64 {
        work.read_bytes += 8;
        if let Some(reps) = &self.representatives {
            work.read_bytes += 1;
            self.first + self.gaps.get(usize::from(reps.slots[rank]), work)
        } else {
            self.first + rank as u64 + self.gaps.get(rank, work)
        }
    }

    pub(in crate::adaptive) fn aligned(&self, other: &Self, work: &mut Work) -> bool {
        if std::ptr::eq(self, other) {
            return true;
        }
        work.read_bytes += 18;
        self.first == other.first && self.gaps.width == 0 && other.gaps.width == 0
    }

    pub(in crate::adaptive) fn lower(&self, value: u64, work: &mut Work) -> usize {
        work.read_bytes += 13;
        if self.gaps.width == 0 || value <= self.first {
            return value.saturating_sub(self.first).min(self.len() as u64) as usize;
        }
        lower(0, self.len(), |i| self.id(i, work) < value)
    }

    pub(in crate::adaptive) fn rank(&self, value: u64, work: &mut Work) -> Option<usize> {
        let i = self.lower(value, work);
        (i < self.len() && self.id(i, work) == value).then_some(i)
    }

    fn save(&self, sink: &mut Sink) -> io::Result<()> {
        sink.put(&self.first.to_le_bytes(), Field::Data)?;
        let form = self
            .representatives
            .as_ref()
            .map_or(Form::Labels, |r| Form::Events(r.layout));
        self.gaps.save_tagged(
            sink,
            Field::Data,
            form.fields(self.gaps.len, self.gaps.width),
        )
    }

    /// Sort only slot IDs. Compact one representative of every distinct
    /// offset into the front of the same order buffer and scatter ranks.
    fn generate(
        values: Occurrences,
        owner: usize,
        usage: &mut Synthesis,
    ) -> io::Result<(Self, SlotRanks)> {
        let gaps = &values.gaps;
        let n = gaps.len;
        let mut work = Work::default();
        let mut order: Vec<_> = (0..n).map(|i| i as u8).collect();
        order.sort_unstable_by_key(|&i| (gaps.get(usize::from(i), &mut work), i));
        let mut ranks = vec![0u8; n];
        let mut nlabels = 0;
        let mut prev = None;
        for i in 0..n {
            let slot = order[i];
            let value = gaps.get(usize::from(slot), &mut work);
            guard(i != 0 || value == 0)?;
            if prev != Some(value) {
                order[nlabels] = slot;
                nlabels += 1;
                prev = Some(value);
            }
            ranks[usize::from(slot)] = (nlabels - 1) as u8;
        }
        values.base(0, prev.unwrap())?;
        let Occurrences {
            first,
            gaps,
            layout,
        } = values;
        order.truncate(nlabels);
        let representatives = Some(Representatives::new(
            order.into_boxed_slice(),
            gaps.width,
            layout,
        ));
        usage.fragment(n, nlabels, work.read_bytes);
        Ok((
            Self {
                first,
                gaps,
                representatives,
            },
            SlotRanks::new(owner, ranks, layout),
        ))
    }

    /// Ordinary label deltas describe an increasing alphabet. An
    /// event column instead has to prove its ordering per owner.
    fn dictionary(first: u64, gaps: Packed) -> io::Result<Self> {
        guard(gaps.get(0, &mut Work::default()) == 0)?;
        if gaps.width > 0 {
            let mut prior = 0;
            for i in 0..gaps.len {
                let current = gaps.get(i, &mut Work::default());
                guard(prior <= current)?;
                prior = current;
            }
        }
        let last = gaps.len - 1;
        guard(
            first
                .checked_add(last as u64)
                .and_then(|n| n.checked_add(gaps.get(last, &mut Work::default())))
                .is_some(),
        )?;
        Ok(Self {
            first,
            gaps,
            representatives: None,
        })
    }
}

/// The two axes own their storage together. At most one side can
/// derive the relation from the run order of its peer.
pub(in crate::adaptive) struct Endpoints([Axis; 2]);

impl std::ops::Index<usize> for Endpoints {
    type Output = Axis;
    fn index(&self, i: usize) -> &Axis {
        &self.0[i]
    }
}

/// Physical orientation belongs to the column pair. Both direct
/// readers and the materialized reader consume the same case.
pub(super) struct Bound {
    pub(super) major: usize,
    pub(super) peer: Axis,
    pub(super) values: Occurrences,
}

pub(super) enum Columns {
    Labels([Axis; 2]),
    Bound(Bound),
}

impl Columns {
    pub(super) fn read(src: &mut Input, n: usize) -> io::Result<Self> {
        Ok(match [Column::read(src, n)?, Column::read(src, n)?] {
            [Column::Labels(a), Column::Labels(b)] => Self::Labels([a, b]),
            [Column::Labels(peer), Column::Events(values)] => Self::Bound(Bound {
                major: 0,
                peer,
                values,
            }),
            [Column::Events(values), Column::Labels(peer)] => Self::Bound(Bound {
                major: 1,
                peer,
                values,
            }),
            _ => {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidData,
                    "two occurrence axes",
                ))
            }
        })
    }
}

impl Endpoints {
    pub(super) fn ranked(axes: [Axis; 2]) -> Self {
        Self(axes)
    }
    pub(in crate::adaptive) fn new(
        labels: &[Vec<u64>; 2],
        carrier: Option<(usize, &[u8], Layout)>,
    ) -> Self {
        Self([0, 1].map(|i| match carrier {
            Some((minor, ranks, layout)) if minor == i => {
                Axis::occurrences(&labels[i], ranks, layout)
            }
            _ => Axis::new(&labels[i]),
        }))
    }

    pub(in crate::adaptive) fn both(&self) -> &[Axis; 2] {
        &self.0
    }
    pub(in crate::adaptive) fn save(&self, sink: &mut Sink) -> io::Result<()> {
        self.0[0].save(sink)?;
        self.0[1].save(sink)
    }

    pub(in crate::adaptive) fn open(
        src: &mut Input,
        n: usize,
        usage: &mut Synthesis,
    ) -> io::Result<(Self, Option<SlotRanks>)> {
        match Columns::read(src, n)? {
            Columns::Labels(axes) => Ok((Self(axes), None)),
            Columns::Bound(Bound {
                major,
                peer,
                values,
            }) => {
                let (axis, ranks) = Axis::generate(values, major, usage)?;
                let axes = if major == 0 {
                    [peer, axis]
                } else {
                    [axis, peer]
                };
                Ok((Self(axes), Some(ranks)))
            }
        }
    }
}
