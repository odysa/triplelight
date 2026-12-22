//! Incremental writer. Only one page and the trailing page directory
//! are retained. Opening certifies the original order and all signs.
use super::column::{Column, Packed};
use super::compile::Forest;
use super::translation::{Effort, Projection};
use super::tree::{Node, Tree};
use super::{invalid, prefix, Encoding, Policy, Relation, PAGE};
use crate::contract::{Size, Triple, Work};
use std::io::{self, Write};

#[derive(Clone, Copy, PartialEq, Eq)]
enum Version {
    Original,
    Projected,
    Leading,
}

impl Version {
    fn tag(self) -> &'static [u8; 8] {
        match self {
            Self::Original => b"TLSG0001",
            Self::Projected => b"TLSG0002",
            Self::Leading => b"TLSG0003",
        }
    }
    fn for_policy(policy: Policy) -> Self {
        if policy.leading() {
            Self::Leading
        } else if policy.encoding() == Encoding::Frame {
            Self::Original
        } else {
            Self::Projected
        }
    }
    fn read(data: &[u8]) -> io::Result<Self> {
        [Self::Original, Self::Projected, Self::Leading]
            .into_iter()
            .find(|v| data.ends_with(v.tag()))
            .ok_or_else(invalid)
    }
}

#[derive(Default)]
pub struct Report {
    rows: u64,
    pages: u64,
    packets: u64,
    roots_saved: u64,
    implicit: u64,
    masks: u64,
    active: u64,
    runs: [u64; 3],
    size: Size,
    effort: Effort,
}
impl Report {
    pub fn describe(&self) {
        self.effort.describe();
        println!("forest rows={} pages={} packets={} single={} monotone={} compact={} explicit={} s_runs={} p_runs={} o_runs={}",
                 self.rows,self.pages,self.packets,self.roots_saved,self.implicit,self.masks,self.active,self.runs[0],self.runs[1],self.runs[2]);
        println!(
            "size payload={} navigation={} replicas={} framing={}",
            self.size.payload, self.size.navigation, self.size.replicas, self.size.framing
        );
    }
    pub fn bytes(&self) -> u64 {
        self.size.payload + self.size.navigation + self.size.framing
    }
    fn page(
        &mut self,
        len: usize,
        ids: usize,
        n: usize,
        roots: u64,
        runs: [u32; 3],
        active: usize,
        compact: bool,
    ) {
        self.rows += n as u64;
        self.pages += 1;
        self.packets += roots.count_ones() as u64;
        self.roots_saved += u64::from(roots == 1);
        self.implicit += u64::from(active == 0);
        self.masks += u64::from(compact);
        self.active += active as u64;
        for (sum, k) in self.runs.iter_mut().zip(runs) {
            *sum += k as u64;
        }
        self.size.payload += (24 + ids) as u64;
        self.size.navigation += (len - 27 - ids) as u64;
        self.size.framing += 3;
    }
    fn finish(mut self, effort: Effort) -> Self {
        self.effort = effort;
        self.size.framing += 16;
        self.size.navigation += 8 * (self.pages + 1);
        self
    }
}

fn number(out: &mut dyn Write, x: u64) -> io::Result<()> {
    out.write_all(&x.to_le_bytes())
}
fn bits(data: &[u8]) -> u64 {
    u64::from_le_bytes(data[..8].try_into().unwrap())
}
fn pop<'a>(input: &mut &'a [u8], n: usize) -> io::Result<&'a [u8]> {
    let (a, b) = input.split_at_checked(n).ok_or_else(invalid)?;
    *input = b;
    Ok(a)
}

fn pack(
    out: &mut dyn Write,
    rows: &[Triple],
    policy: Policy,
    stats: &mut Report,
    effort: &mut Effort,
) -> io::Result<()> {
    let Forest {
        roots,
        lanes,
        controls,
    } = Forest::new(rows, policy);
    let n = rows.len();
    let groups = lanes
        .each_ref()
        .map(|values| Packed::from(&values[..n], roots, policy.encoding(), effort));
    let mut flags = groups.each_ref().map(|v| v.projection.field());
    let count = n - roots.count_ones() as usize;
    let mut mask = 0u64;
    for (i, &command) in controls[..count].iter().enumerate() {
        if command != 0 {
            mask |= 1 << i;
        }
    }
    let used = mask.count_ones() as usize;
    let compact = used > 0 && used + 8 < count;
    if compact {
        flags[0] |= 128;
    }
    if used == 0 {
        flags[1] |= 128;
    }
    if roots == 1 {
        flags[2] |= 128;
    }
    let mut header = 51;
    out.write_all(&flags)?;
    if roots != 1 {
        number(out, roots)?;
        header += 8;
    }
    for c in &groups {
        number(out, c.projection.base())?;
        number(out, c.marks)?;
    }
    let mut ids = 0;
    for group in &groups {
        if let Some(mask) = group.projection.mask() {
            number(out, mask)?;
            ids += 8;
        }
        out.write_all(&group.bytes)?;
        ids += group.bytes.len();
    }
    let commands = if compact {
        number(out, mask)?;
        for &code in controls[..count].iter().filter(|&&x| x != 0) {
            out.write_all(&[code])?;
        }
        used + 8
    } else if used > 0 {
        out.write_all(&controls[..count])?;
        count
    } else {
        0
    };
    stats.page(
        header + ids + commands,
        ids,
        n,
        roots,
        groups.each_ref().map(|g| g.marks.count_ones()),
        used,
        compact,
    );
    Ok(())
}

pub fn write_sorted<I>(source: I, policy: Policy, output: &mut dyn Write) -> io::Result<Report>
where
    I: IntoIterator<Item = io::Result<Triple>>,
{
    if usize::BITS != 64 {
        return Err(invalid());
    }
    let mut stats = Report::default();
    let mut effort = Effort::default();
    let mut offsets = vec![0];
    let mut last = None;
    let mut page = Vec::with_capacity(PAGE);
    for item in source {
        let row = item?;
        if last.is_some_and(|p| p > row) {
            return Err(invalid());
        }
        if Some(row) == last {
            continue;
        }
        page.push(row);
        last = Some(row);
        if page.len() == PAGE {
            pack(output, &page, policy, &mut stats, &mut effort)?;
            offsets.push(stats.bytes());
            page.clear();
        }
    }
    if !page.is_empty() {
        pack(output, &page, policy, &mut stats, &mut effort)?;
        offsets.push(stats.bytes());
    }
    for x in offsets {
        number(output, x)?;
    }
    number(output, stats.rows)?;
    output.write_all(Version::for_policy(policy).tag())?;
    Ok(stats.finish(effort))
}

#[derive(Clone, Copy)]
pub(super) struct Page<'a> {
    tree: Tree<'a>,
    roots: u64,
    n: usize,
}

impl<'a> Page<'a> {
    pub fn tree(self) -> Tree<'a> {
        self.tree
    }
    pub fn len(self) -> usize {
        self.n
    }
    pub fn block(self, at: usize) -> Node {
        let prior = (self.roots & prefix(at)).count_ones() as usize;
        let next = (self.roots & !prefix(at + 1)).trailing_zeros() as usize;
        Node::block(at, self.n.min(next) - at, prior)
    }
    pub fn starts(self) -> impl Iterator<Item = usize> {
        let mut roots = self.roots;
        std::iter::from_fn(move || {
            if roots == 0 {
                return None;
            }
            let k = roots.trailing_zeros() as usize;
            roots &= roots - 1;
            Some(k)
        })
    }

    fn parse(
        mut raw: &'a [u8],
        n: usize,
        w: &mut Work,
        audit: Option<(&mut Report, &mut Option<Triple>, Version)>,
    ) -> io::Result<Self> {
        let len = raw.len();
        let fields = pop(&mut raw, 3)?;
        let (compact, implicit, single) = (fields[0] >= 128, fields[1] >= 128, fields[2] >= 128);
        let roots = if single { 1 } else { bits(pop(&mut raw, 8)?) };
        if roots & 1 == 0
            || roots & !prefix(n) != 0
            || single != (roots == 1)
            || compact && implicit
        {
            return Err(invalid());
        }
        let head = pop(&mut raw, 48)?;
        w.read_bytes += 51 + 8 * u64::from(!single);
        let mut lane = |i: usize| {
            let base = bits(&head[16 * i..]);
            let field = fields[i] & 127;
            let projection = if field <= 64 {
                Projection::dense(base, field)
            } else {
                if matches!(audit, Some((_, _, Version::Original))) {
                    return Err(invalid());
                }
                let mask = bits(pop(&mut raw, 8)?);
                if mask.count_ones() != u32::from(field - 64) {
                    return Err(invalid());
                }
                w.read_bytes += 8;
                Projection::sparse(base, mask)
            };
            Column::open(&mut raw, projection, bits(&head[16 * i + 8..]))
        };
        let roles = [lane(0)?, lane(1)?, lane(2)?];
        let count = n - roots.count_ones() as usize;
        let explicit = if compact {
            w.read_bytes += 8;
            bits(pop(&mut raw, 8)?)
        } else if implicit {
            0
        } else {
            prefix(count)
        };
        if explicit & !prefix(count) != 0 || raw.len() != explicit.count_ones() as usize {
            return Err(invalid());
        }
        let tree = Tree::new(roles, explicit, raw);
        let page = Self { tree, roots, n };
        if let Some((stats, prior, version)) = audit {
            let used = raw.iter().filter(|&&v| v != 0).count();
            if (used == 0) != implicit
                || compact != (used > 0 && used + 8 < count)
                || compact && used != raw.len()
            {
                return Err(invalid());
            }
            for role in roles {
                role.validate(n, roots)?;
            }
            for i in page.starts() {
                tree.validate(page.block(i), prior, w, version == Version::Leading)?;
            }
            let ids = roles.iter().map(|c| c.bytes()).sum();
            stats.page(
                len,
                ids,
                n,
                roots,
                roles.map(|c| c.all_starts().count_ones()),
                used,
                compact,
            );
        }
        Ok(page)
    }
}

impl Relation {
    pub fn construct(rows: &[Triple], policy: Policy) -> (Self, Report) {
        let mut data = Vec::new();
        let stats = write_sorted(rows.iter().copied().map(Ok), policy, &mut data)
            .expect("ascending SPO on a 64-bit host");
        debug_assert_eq!(stats.bytes(), data.len() as u64);
        (
            Self {
                data,
                rows: stats.rows as usize,
                size: stats.size,
                stable: false,
            },
            stats,
        )
    }

    pub fn audited(data: &[u8]) -> io::Result<(Self, Report)> {
        let version = Version::read(data)?;
        if usize::BITS != 64 || data.len() < 24 {
            return Err(invalid());
        }
        let rows = bits(&data[data.len() - 16..]) as usize;
        let pages = rows.div_ceil(PAGE);
        let start = data
            .len()
            .checked_sub(16 + 8 * (pages + 1))
            .ok_or_else(invalid)?;
        let (body, directory) = data.split_at(start);
        if bits(directory) != 0 || bits(&directory[8 * pages..]) != start as u64 {
            return Err(invalid());
        }
        let mut prior = None;
        let mut stats = Report::default();
        let mut bill = Work::default();
        for i in 0..pages {
            let lo = bits(&directory[8 * i..]) as usize;
            let hi = bits(&directory[8 * i + 8..]) as usize;
            let n = (rows - i * PAGE).min(PAGE);
            let bytes = body.get(lo..hi).ok_or_else(invalid)?;
            Page::parse(bytes, n, &mut bill, Some((&mut stats, &mut prior, version)))?;
        }
        let stats = stats.finish(Effort::default());
        if stats.bytes() != data.len() as u64 || stats.rows != rows as u64 {
            return Err(invalid());
        }
        Ok((
            Self {
                data: data.to_vec(),
                rows,
                size: stats.size,
                stable: false,
            },
            stats,
        ))
    }
    pub(super) fn directory(&self) -> Directory<'_> {
        let pages = self.rows.div_ceil(PAGE);
        let (body, offsets) = self.data.split_at(self.data.len() - 16 - 8 * (pages + 1));
        Directory {
            body,
            offsets,
            rows: self.rows,
        }
    }
}

/// Read-only access to the verified page table and subject fences.
#[derive(Clone, Copy)]
pub(super) struct Directory<'a> {
    body: &'a [u8],
    offsets: &'a [u8],
    rows: usize,
}
impl<'a> Directory<'a> {
    pub fn subject_pages(self, lo: u64, hi: u64, w: &mut Work) -> std::ops::Range<usize> {
        let n = self.rows.div_ceil(PAGE);
        w.read_bytes += 8;
        let mut cut = |x: u64, strict: bool| {
            let (mut left, mut end) = (0, n);
            while left < end {
                let i = (left + end) / 2;
                let page = self.page(i, w);
                let row = if strict { 0 } else { page.len() - 1 };
                let value = page.tree().subject(row, w);
                if value < x || strict && value == x {
                    left = i + 1;
                } else {
                    end = i;
                }
            }
            left
        };
        let start = if lo == 0 { 0 } else { cut(lo, false) };
        let end = if hi == u64::MAX { n } else { cut(hi, true) };
        start..end
    }

    pub fn page(self, i: usize, w: &mut Work) -> Page<'a> {
        let at = 8 * i;
        let lo = bits(&self.offsets[at..]) as usize;
        let hi = bits(&self.offsets[at + 8..]) as usize;
        w.read_bytes += 16;
        let n = (self.rows - i * PAGE).min(PAGE);
        Page::parse(&self.body[lo..hi], n, w, None).expect("validated packet page")
    }
}
