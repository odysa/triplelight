//! Experimental alphabetic subject grammar over opaque RDF IDs.
//! One label = (predicate, object). Its owner rules form an antichain
//! of subject intervals. The incidence can use one map or a mirrored pair.
mod access;
#[cfg(feature = "footprint")]
mod diagnostics;
mod grammar;
mod incidence;
pub use grammar::Shape;
#[cfg(feature = "placement")]
pub use incidence::placement;
pub use incidence::{
    Certificate, CycleCheck, Routing, SampleAudit, ScanMethod, ScanWork, Validation,
};
#[cfg(feature = "orientation")]
pub use incidence::{Orientation, Transition};
mod packed;
mod predicates;
#[cfg(feature = "footprint")]
pub use diagnostics::Lines;
pub use predicates::PredicateMode;
use predicates::Predicates;
pub(crate) mod flow;
pub mod reach;
mod rect;
pub use rect::{Cover, GeometryWork, JointGoal, JointReport, Probe, Workload};
mod spans;
pub use spans::SpanIndex;
pub mod stair;
pub mod stream;

use crate::contract::{Index, Order, Size, Triple, Work};
use grammar::stride::{Order as SubjectOrder, Series};
use packed::{invalid, Column, Image};
use spans::Spans;
use std::io;
use std::ops::Range;

type Tail = (Order, [u64; 2]);

pub struct Relation {
    layout: SubjectOrder,
    total: u64,
    subjects: Column,
    ranges: Spans,
    receivers: Spans,
    p: Predicates,
    o: Column,
    by_label: Column,
    mapping: incidence::Map,
    by_subject: Column,
    reversed: Column,
}

fn partition(mut span: Range<usize>, mut before: impl FnMut(usize) -> bool) -> usize {
    while span.start < span.end {
        let mid = span.start + (span.end - span.start) / 2;
        if before(mid) {
            span.start = mid + 1
        } else {
            span.end = mid
        }
    }
    span.start
}

fn run(col: &Column, id: usize, w: &mut Work) -> Range<usize> {
    col.at(id, w) as usize..col.at(id + 1, w) as usize
}

fn write_header(
    out: &mut dyn io::Write,
    total: u64,
    ranges: &Spans,
    receivers: &Spans,
    layout: SubjectOrder,
    route: Routing,
    predicates: PredicateMode,
) -> io::Result<()> {
    let mut version = *b"TLRAD001";
    version[3] = predicates.marker();
    if !receivers.implicit() {
        version[4] = if receivers.crossing() { b'Y' } else { b'X' };
    }
    if layout.step().is_some() {
        version[4] = if layout.split() { b'Q' } else { b'P' };
    }
    version[5] = ranges.code();
    version[6] = receivers.code();
    version[7] += match route {
        Routing::Grid => 6 + u8::from(ranges.crossing()),
        other => other as u8 + 3 * u8::from(ranges.crossing()),
    };
    out.write_all(&version)?;
    out.write_all(&total.to_le_bytes())?;
    if let Some(step) = layout.step() {
        out.write_all(&(step as u64).to_le_bytes())?;
    }
    Ok(())
}

impl Relation {
    pub fn build_with(sorted: &[Triple], shape: Shape) -> Self {
        Self::routed(sorted, shape, Routing::Mirrored)
    }

    pub fn routed(sorted: &[Triple], shape: Shape, routing: Routing) -> Self {
        let (subjects, rules) = grammar::factorize(sorted, shape);
        Self::encode(&subjects, rules, routing)
    }

    /// Select a separate representation for the predicate of each PO label.
    pub fn catalogued(
        sorted: &[Triple],
        shape: Shape,
        routing: Routing,
        mode: PredicateMode,
    ) -> Self {
        let (subjects, rules) = grammar::factorize(sorted, shape);
        Self::encode_catalog(&subjects, rules, routing, mode)
    }
    pub fn predicate_mode(&self) -> PredicateMode {
        self.p.mode()
    }

    /// Minimize terminal occurrences using one extra residue order.
    /// A forced candidate with no savings retains ordinary runs.
    pub fn strided(sorted: &[Triple], route: Routing, force: Option<usize>) -> Self {
        Self::projected(sorted, route, force, false)
    }

    /// Allow an ordinary prefix and suffix around the strided middle.
    pub fn spliced(sorted: &[Triple], route: Routing, force: Option<usize>) -> Self {
        Self::projected(sorted, route, force, true)
    }

    fn projected(sorted: &[Triple], route: Routing, force: Option<usize>, split: bool) -> Self {
        let (subjects, layout, rules) = grammar::stride::build(sorted, force, split);
        let mut db = Self::encode(&subjects, rules, route);
        db.layout = layout;
        db
    }

    pub fn stride(&self) -> Option<usize> {
        self.layout.step()
    }

    fn encode(
        subjects: &[u64],
        rules: impl Iterator<Item = grammar::Production>,
        routing: Routing,
    ) -> Self {
        Self::encode_catalog(subjects, rules, routing, PredicateMode::Flat)
    }
    fn encode_catalog(
        subjects: &[u64],
        rules: impl Iterator<Item = grammar::Production>,
        routing: Routing,
        mode: PredicateMode,
    ) -> Self {
        let mut total = 0;
        let mut starts = Vec::new();
        let mut lengths = Vec::new();
        let mut offsets = vec![0];
        let mut tokens = Vec::new();
        for (id, (span, labels)) in rules.enumerate() {
            let (from, end) = (span.start, span.end);
            starts.push(from as u64);
            lengths.push((end - from) as u64);
            total += (end - from) as u64 * labels.len() as u64;
            tokens.extend(labels.into_iter().map(|x| (x, id)));
            offsets.push(tokens.len() as u64);
        }
        let ranges = Spans::build(&starts, &lengths);
        drop((starts, lengths));
        let by_subject = Column::increasing(&offsets);
        tokens.sort_unstable();
        let count = tokens.len();
        let mut mapping = incidence::Builder::new(routing, count);
        let mut labels = Vec::new();
        let mut p = Vec::new();
        let mut o = Vec::new();
        for (post, ([a, b], id)) in tokens.into_iter().enumerate() {
            if p.last() != Some(&a) || o.last() != Some(&b) {
                labels.push(post as u64);
                p.push(a);
                o.push(b);
            }
            mapping.connect(post, id, offsets[id] as usize, p.len() - 1);
            offsets[id] += 1;
        }
        labels.push(count as u64);
        let mut reversed = (0..p.len() as u64).collect::<Vec<_>>();
        reversed.sort_unstable_by_key(|&i| (o[i as usize], p[i as usize]));
        Relation {
            layout: SubjectOrder::default(),
            total,
            subjects: Column::increasing(subjects),
            ranges,
            receivers: Spans::build(&[], &[]),
            p: Predicates::build(&p, mode),
            o: Column::new(&o),
            by_label: Column::increasing(&labels),
            mapping: mapping.finish(),
            by_subject,
            reversed: Column::new(&reversed),
        }
    }

    fn heads(&self) -> usize {
        self.by_subject.len() - 1
    }
    fn rank(&self, s: u64, w: &mut Work) -> usize {
        partition(0..self.subjects.len(), |i| self.subjects.at(i, w) < s)
    }
    fn subject(&self, s: u64, w: &mut Work) -> Option<usize> {
        let i = self.rank(s, w);
        (i < self.subjects.len() && self.subjects.at(i, w) == s).then_some(i)
    }

    fn pair(&self, t: usize, w: &mut Work) -> [u64; 2] {
        [self.p.get(t, w), self.o.get(t, w)]
    }

    fn terminal(&self, key: [u64; 2], w: &mut Work) -> Option<usize> {
        if self.p.mode() != PredicateMode::Flat {
            let span = self.p.range(key[0], w);
            let end = span.end;
            let t = partition(span, |i| self.o.get(i, w) < key[1]);
            return (t < end && self.o.get(t, w) == key[1]).then_some(t);
        }
        let t = partition(0..self.p.len(), |i| self.pair(i, w) < key);
        (t < self.p.len() && self.pair(t, w) == key).then_some(t)
    }

    fn by_order(&self, axis: usize, i: usize, w: &mut Work) -> usize {
        if axis == 1 {
            i
        } else {
            self.reversed.get(i, w) as usize
        }
    }

    fn first(&self, axis: usize, i: usize, w: &mut Work) -> u64 {
        if axis == 1 {
            self.p.get(i, w)
        } else {
            let t = self.reversed.get(i, w) as usize;
            self.o.get(t, w)
        }
    }

    fn owner(&self, position: usize, w: &mut Work) -> Series {
        let id = self.mapping.owner(position, &self.by_subject, w);
        self.series(id, w)
    }
    fn series(&self, id: usize, w: &mut Work) -> Series {
        self.layout
            .series(self.subjects.len(), self.ranges.span(id, w))
    }

    fn subject_heads(
        &self,
        rank: usize,
        w: &mut Work,
        mut emit: impl FnMut(usize, bool, &mut Work) -> bool,
    ) -> bool {
        if self.stride().is_none() {
            return self.ranges.covering(rank, w, emit);
        }
        for view in self
            .layout
            .views(self.subjects.len(), rank)
            .into_iter()
            .flatten()
        {
            if !self.ranges.covering(view, w, |h, _, w| emit(h, false, w)) {
                return false;
            }
        }
        true
    }

    fn local_label(&self, position: usize, w: &mut Work) -> usize {
        self.mapping.label(position, &self.by_label, w)
    }

    /// Keep the smaller serialized directory independently on each
    /// axis. The incidence permutation and logical heads are unchanged.
    pub fn fold_spans(mut self, method: SpanIndex) -> Self {
        self.ranges = self.ranges.fold(method);
        self.receivers = self.receivers.fold(method);
        self
    }

    /// Diagnostic boundary shared with the staircase study. Count the
    /// term columns separately from incidence and its navigation.
    #[cfg(feature = "footprint")]
    pub fn term_size(&self) -> Size {
        let mut body = packed::Body::default();
        body.payload([&self.subjects]);
        self.p.register(&mut body);
        body.payload([&self.o]);
        body.navigation([&self.reversed]);
        body.size()
    }

    /// Diagnostic only. Trace exactly the same bases and packed words
    /// as Work::read_bytes, starting cold for each request.
    #[cfg(feature = "footprint")]
    pub fn footprint<R>(&self, read: impl FnOnce(&mut Work) -> R) -> (R, Work, Lines) {
        self.body()
            .inspect(16 + 8 * u64::from(self.stride().is_some()), read)
    }
    /// Streaming line-fill model for one packed-image operation. The
    /// optional auxiliary channels are used by a full SPO sweep only.
    #[cfg(feature = "footprint")]
    pub fn cache_model<R>(
        &self,
        read: impl FnOnce(&mut Work) -> R,
    ) -> (R, Work, [diagnostics::cache::Counts; 4]) {
        self.body()
            .trace(16 + 8 * u64::from(self.stride().is_some()), read)
    }
    /// End at the logical owner or receiver group, including rank lookup.
    #[cfg(feature = "footprint")]
    pub fn incidence_probe(&self, post: bool, i: usize, w: &mut Work) -> usize {
        if post {
            self.mapping.owner(i, &self.by_subject, w)
        } else {
            self.local_label(i, w)
        }
    }

    /// Logical subject heads, PO heads and their incidence count.
    pub fn incidence_dimensions(&self) -> [usize; 3] {
        [self.heads(), self.by_label.len() - 1, self.mapping.len()]
    }

    /// Method and physical record count for each folded catalog.
    pub fn span_indexes(&self) -> [Option<(SpanIndex, usize)>; 2] {
        [self.ranges.index(), self.receivers.index()]
    }

    fn body(&self) -> packed::Body<'_> {
        let mut body = packed::Body::default();
        body.payload([&self.subjects]);
        self.ranges.payload(&mut body);
        self.p.register(&mut body);
        body.payload([&self.o, &self.by_label]);
        self.mapping.payload(&mut body);
        self.ranges.links(&mut body);
        body.navigation([&self.reversed]);
        self.mapping.lookup(&mut body, &self.by_subject);
        if !self.receivers.implicit() {
            self.receivers.payload(&mut body);
            self.receivers.links(&mut body);
        }
        self.ranges.extension(&mut body);
        self.receivers.extension(&mut body);
        body
    }

    /// Same checks as Index::open. Report the transition from reading
    /// columns and checking permutation shortcuts to verifying the relation.
    pub fn open_observed(mut image: &[u8], before_validate: impl FnOnce()) -> io::Result<Self> {
        let len = image.len() as u64;
        let relation = Self::decode_image(Image::new(&mut image, len), CycleCheck::Rebuild)?;
        before_validate();
        relation.validate()?;
        Ok(relation)
    }

    /// Check the same wire invariants using an alternative certificate
    /// on ordinary reverse images. Unsupported layouts retain the original
    /// validator. The returned method records the actual choice.
    pub fn open_checked(mut image: &[u8], method: Validation) -> io::Result<(Self, Certificate)> {
        let len = image.len() as u64;
        Self::open_reader(&mut image, len, method)
    }

    /// Consume one complete image without allocating a second image-sized
    /// buffer. The byte length should come from the backing file. Requires
    /// EOF after the image, checks all columns and retains them in memory.
    pub fn open_reader(
        source: &mut dyn io::Read,
        len: u64,
        method: Validation,
    ) -> io::Result<(Self, Certificate)> {
        Self::open_reader_with(source, len, method, CycleCheck::Rebuild)
    }

    /// Select a separate proof for globally sampled permutations.
    /// Grid and mirrored incidence retain their own decoding checks.
    pub fn open_reader_with(
        source: &mut dyn io::Read,
        len: u64,
        method: Validation,
        check: CycleCheck,
    ) -> io::Result<(Self, Certificate)> {
        let image = Image::new(source, len);
        #[cfg(feature = "footprint")]
        let (relation, mut receipt) = {
            let (decoded, parse) = diagnostics::count(|| Self::decode_image(image, check));
            let relation = decoded?;
            let (result, check) = diagnostics::count(|| relation.validate_using(method));
            let mut receipt = result?;
            receipt.decode_bytes = parse;
            receipt.check_bytes = check;
            (relation, receipt)
        };
        #[cfg(not(feature = "footprint"))]
        let (relation, mut receipt) = {
            let relation = Self::decode_image(image, check)?;
            let receipt = relation.validate_using(method)?;
            (relation, receipt)
        };
        receipt.samples = relation.mapping.samples(check);
        Ok((relation, receipt))
    }

    fn decode_image(mut image: Image<'_>, check: CycleCheck) -> io::Result<Self> {
        let [b'T', b'L', b'R', marker, kind, left, right, version] = image.fixed::<8>()? else {
            return Err(invalid());
        };
        if !(b'1'..=b'8').contains(&version) {
            return Err(invalid());
        }
        let code = version - b'1';
        let mode = if code >= 6 {
            Routing::Grid
        } else {
            [Routing::Mirrored, Routing::Forward, Routing::Reverse][(code % 3) as usize]
        };
        let total = image.integer()?;
        let stride = if matches!(kind, b'P' | b'Q') {
            Some(usize::try_from(image.integer()?).map_err(|_| invalid())?)
        } else {
            None
        };
        let mut read = || image.column();
        let subjects = read()?;
        let starts = read()?;
        let lengths = read()?;
        let p = Predicates::read(&mut image, marker, total)?;
        let mut read = || image.column();
        let o = read()?;
        let by_label = read()?;
        let direct = read()?;
        let mut relation = Self {
            layout: match stride {
                Some(d) => SubjectOrder::from_stride(subjects.len(), d, kind == b'Q')
                    .ok_or_else(invalid)?,
                None => SubjectOrder::default(),
            },
            total,
            subjects,
            p,
            o,
            by_label,
            ranges: Spans::open(starts, lengths, read()?, matches!(code, 3..=5 | 7)),
            reversed: read()?,
            by_subject: read()?,
            mapping: incidence::Map::read(mode, direct, &mut image, check)?,
            receivers: match kind {
                b'D' | b'P' | b'Q' => Spans::build(&[], &[]),
                b'X' | b'Y' => {
                    let mut next = || image.column();
                    let groups = Spans::open(next()?, next()?, next()?, kind == b'Y');
                    if groups.implicit() {
                        return Err(invalid());
                    }
                    groups
                }
                _ => return Err(invalid()),
            },
        };
        relation.ranges.read_directory(left, &mut image)?;
        relation.receivers.read_directory(right, &mut image)?;
        image.finish()?;
        Ok(relation)
    }

    /// Verify boundaries, nesting, the two incidence views and set semantics.
    /// No edge expansion is needed for a shared run.
    fn validate(&self) -> io::Result<()> {
        self.validate_using(Validation::Original).map(drop)
    }

    fn validate_using(&self, method: Validation) -> io::Result<Certificate> {
        let mut w = Work::default();
        let (s, t, c) = (self.subjects.len(), self.p.len(), self.mapping.len());
        if self.by_subject.len() == 0
            || self.by_label.len() == 0
            || t != self.o.len()
            || t != self.reversed.len()
            || c as u64 > self.total
            || s as u64 > self.total
            || t as u64 > self.total
            || self.by_label.len() - 1 > c
            || self.heads() > c
        {
            return Err(invalid());
        }
        for col in [&self.by_subject, &self.by_label] {
            if col.at(0, &mut w) != 0
                || col.at(col.len() - 1, &mut w) != c as u64
                || (1..col.len()).any(|i| col.at(i - 1, &mut w) >= col.at(i, &mut w))
            {
                return Err(invalid());
            }
        }
        if (1..s).any(|i| self.subjects.at(i - 1, &mut w) >= self.subjects.at(i, &mut w)) {
            return Err(invalid());
        }
        self.layout
            .validate(s, self.heads(), &self.ranges, &mut w)?;
        let groups = self.by_label.len() - 1;
        self.receivers.validate(t, groups)?;
        let mut last = None;
        for i in 0..t {
            if i > 0 && self.pair(i - 1, &mut w) >= self.pair(i, &mut w) {
                return Err(invalid());
            }
            let j = self.reversed.get(i, &mut w) as usize;
            if j >= t {
                return Err(invalid());
            }
            let [a, b] = self.pair(j, &mut w);
            if last.is_some_and(|k| k >= [b, a]) {
                return Err(invalid());
            }
            last = Some([b, a]);
        }
        if method != Validation::Original
            && matches!(self.mapping.routing(), Routing::Reverse)
            && self.stride().is_none()
            && self.receivers.implicit()
            && c <= u32::MAX as usize
            && usize::BITS >= 64
        {
            return self.mapping.certify(
                method,
                &self.by_subject,
                &self.by_label,
                &self.ranges,
                self.total,
            );
        }
        let before = w.read_bytes;
        let mut cursors: Vec<_> = (0..self.heads())
            .map(|h| run(&self.by_subject, h, &mut w))
            .collect();
        let mut total = 0u64;
        for i in 0..groups {
            let width = self.receivers.span(i, &mut w).len() as u64;
            let mut posting = grammar::stride::Posting::new(self.layout, s);
            for at in run(&self.by_label, i, &mut w) {
                let h = self.mapping.owner(at, &self.by_subject, &mut w);
                let cur = cursors.get_mut(h).ok_or_else(invalid)?;
                if self.local_label(cur.next().ok_or_else(invalid)?, &mut w) != i {
                    return Err(invalid());
                }
                let span = self.ranges.span(h, &mut w);
                posting.accept(span.clone())?;
                let area = width.checked_mul(span.len() as u64).ok_or_else(invalid)?;
                total = total.checked_add(area).ok_or_else(invalid)?;
            }
        }
        if !self.receivers.partitioned() {
            self.disjoint(&mut w)?;
        }
        if total != self.total {
            return Err(invalid());
        }
        Ok(Certificate {
            workspace: self.heads() * size_of::<Range<usize>>(),
            owner_checks: c,
            incidence_bytes: w.read_bytes - before,
            ..Certificate::default()
        })
    }
}

impl Index for Relation {
    const NAME: &'static str = "radical";
    const METERED: bool = true;
    fn build(sorted: &[Triple]) -> Self {
        Self::build_with(sorted, Shape::Balanced)
    }
    fn size(&self) -> Size {
        let mut size = self.body().size();
        size.framing += 16;
        if self.stride().is_some() {
            size.navigation += 8;
        }
        size
    }
    fn write(&self, out: &mut dyn io::Write) -> io::Result<()> {
        write_header(
            out,
            self.total,
            &self.ranges,
            &self.receivers,
            self.layout,
            self.mapping.routing(),
            self.p.mode(),
        )?;
        self.body().write(out)
    }
    fn open(image: &[u8]) -> io::Result<Self> {
        Self::open_observed(image, || {})
    }
    fn count(&self, order: Order, prefix: &[u64], w: &mut Work) -> u64 {
        self.cardinality(order, prefix, w)
    }
    fn visit(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        hi: Option<u64>,
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        self.ordered(order, prefix, lo, hi, w, emit)
    }
    fn intersect(&self, left: Tail, right: Tail, w: &mut Work, emit: &mut dyn FnMut(u64) -> bool) {
        self.common(left, right, w, Some(emit));
    }
    fn intersect_count(&self, left: Tail, right: Tail, w: &mut Work) -> u64 {
        self.common(left, right, w, None)
    }
}

#[cfg(test)]
mod tests;
