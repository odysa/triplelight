//! Packed O words land at the start of the fresh output. A list of
//! predicate starts suffices to regenerate P once the length is known.
use super::output::Output;
use super::{
    catalog::Keys,
    exceeded, merge, mismatch,
    words::{Format, Packed},
    Bounds, Label, WireWork, SECTION,
};
use crate::radical::{
    packed::{Body, HEADER},
    PredicateMode, Predicates,
};
use std::io::{self, BufWriter, SeekFrom, Write};

pub(super) struct Stream<'a, W: Output> {
    area: BufWriter<&'a mut W>,
    words: Packed,
    labels: Labels,
    limit: usize,
    mode: PredicateMode,
}

pub(super) struct Labels {
    format: [Format; 2],
    runs: Vec<(u64, usize)>,
    len: usize,
    catalog: Option<Predicates>,
}

impl<'a, W: Output> Stream<'a, W> {
    pub fn new(output: &'a mut W, bounds: Bounds, limit: usize, mode: PredicateMode) -> Self {
        let format = [0, 1].map(|i| Format::new(bounds.low[i], bounds.high[i]));
        Self {
            area: BufWriter::with_capacity(SECTION, output),
            words: format[1].writer(),
            labels: Labels {
                format,
                runs: Vec::with_capacity(limit),
                len: 0,
                catalog: None,
            },
            limit,
            mode,
        }
    }
}

impl<W: Output> Keys for Stream<'_, W> {
    type Output = Labels;
    fn push(&mut self, [p, o]: Label) -> io::Result<()> {
        let labels = &mut self.labels;
        if labels.runs.last().is_none_or(|&(last, _)| last != p) {
            if labels.runs.len() == self.limit {
                return Err(exceeded("predicate ceiling exceeded"));
            }
            labels.runs.push((p, labels.len));
        }
        self.words.push(o, &mut self.area)?;
        labels.len += 1;
        Ok(())
    }
    fn finish(self) -> io::Result<Labels> {
        let mut area = self.area;
        self.words.finish(&mut area)?;
        area.flush()?;
        let mut labels = self.labels;
        labels.catalog = Predicates::catalog(labels.runs.iter().copied(), labels.len, self.mode)?;
        Ok(labels)
    }
}

fn shift(file: &mut impl Output, bytes: u64, start: u64) -> io::Result<()> {
    if file.length()? != bytes {
        return Err(mismatch());
    }
    let mut buffer = vec![0u8; SECTION];
    let mut end = bytes;
    while end > 0 {
        let n = end.min(SECTION as u64);
        end -= n;
        let part = &mut buffer[..n as usize];
        file.seek(SeekFrom::Start(end))?;
        file.read_exact(part)?;
        file.seek(SeekFrom::Start(start + end))?;
        file.write_all(part)?;
    }
    file.rewind()
}

impl Labels {
    pub fn mode(&self) -> PredicateMode {
        self.catalog
            .as_ref()
            .map_or(PredicateMode::Flat, Predicates::mode)
    }
    fn prefix(&self) -> Option<Body<'_>> {
        let mut body = Body::default();
        self.catalog.as_ref()?.register(&mut body);
        Some(body)
    }
    pub fn predicates(&self) -> usize {
        self.runs.len()
    }
    // Insert the final prefix, P and both headers before O. Copy from
    // the end so overlap cannot destroy a lower, unread source byte.
    pub fn relocate(
        &self,
        file: &mut impl Output,
        prefix: u64,
        work: &mut WireWork,
    ) -> io::Result<u64> {
        let [p, o] = self.format;
        let catalog = self.prefix().map_or(HEADER + p.bytes(self.len), |b| {
            let size = b.size();
            size.payload + size.navigation + size.framing
        });
        let start = prefix + catalog + HEADER;
        work.moved = o.bytes(self.len);
        shift(file, work.moved, start)?;
        Ok(start)
    }
    pub fn write_front(&self, out: &mut impl Write) -> io::Result<()> {
        let [p, o] = self.format;
        if let Some(body) = self.prefix() {
            body.write(out)?;
            return o.header(self.len, out);
        }
        p.header(self.len, out)?;
        let mut keys = p.writer();
        for (i, &(key, start)) in self.runs.iter().enumerate() {
            let end = self.runs.get(i + 1).map_or(self.len, |&(_, end)| end);
            for _ in start..end {
                keys.push(key, out)?;
            }
        }
        keys.finish(out)?;
        o.header(self.len, out)
    }
    pub fn opposite(
        self,
        file: &mut impl Output,
        start: u64,
        work: &mut WireWork,
    ) -> io::Result<()> {
        merge::opposite(file, start, self.len, &self.runs, self.format[1], work)
    }
}
