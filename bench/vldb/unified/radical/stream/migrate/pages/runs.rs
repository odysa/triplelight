//! A sorted run holds a bounded contiguous interval of expiration ordinals.
//! The single shared file is read by one worker with one window per run.
use super::{invalid, record::Sink, wire, Label, PageWork, Row};
use std::{
    cmp::Reverse,
    collections::BinaryHeap,
    fs::File,
    io::{self, BufReader, BufWriter, Read, Seek, SeekFrom},
};

const BUFFER: usize = 64 << 10;
const READ_AHEAD: usize = 32 << 20;

struct Extent {
    start: u64,
    stop: u64,
    first: usize,
    size: usize,
}

pub(super) struct Accumulator<'a> {
    file: BufWriter<&'a mut File>,
    limit: usize,
    buffer: Vec<Row>,
    runs: Vec<Extent>,
    bytes: u64,
    rows: usize,
    pages: usize,
}

impl<'a> Accumulator<'a> {
    pub fn new(file: &'a mut File, limit: usize) -> io::Result<Self> {
        if file.metadata()?.len() != 0 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "expected an empty run file",
            ));
        }
        file.rewind()?;
        Ok(Self {
            file: BufWriter::with_capacity(BUFFER, file),
            limit,
            buffer: Vec::new(),
            runs: Vec::new(),
            bytes: 0,
            rows: 0,
            pages: 0,
        })
    }
    fn flush(&mut self) -> io::Result<()> {
        if self.buffer.is_empty() {
            return Ok(());
        }
        let start = self.bytes;
        self.buffer.sort_unstable();
        let size = self.buffer.len();
        for page in self.buffer.chunks(wire::PAGE) {
            self.bytes += wire::write(&mut self.file, page, size)? as u64;
            self.pages += 1;
        }
        self.runs.push(Extent {
            start,
            stop: self.bytes,
            first: self.rows,
            size,
        });
        self.buffer.clear();
        self.rows += size;
        Ok(())
    }
    pub fn finish(mut self, work: &mut PageWork) -> io::Result<Runs<'a>> {
        self.flush()?;
        let file = self.file.into_inner().map_err(|e| e.into_error())?;
        if file.metadata()?.len() != self.bytes || self.rows != work.counts.tokens {
            return Err(invalid());
        }
        work.counts.spill_bytes = self.bytes;
        work.counts.sorted_runs = self.runs.len();
        work.pages = self.pages;
        Ok(Runs {
            file,
            runs: self.runs,
        })
    }
}

impl Sink for Accumulator<'_> {
    type Token = Label;
    fn token(&mut self, key: Label) -> io::Result<Label> {
        Ok(key)
    }
    fn push(&mut self, label: Label) -> io::Result<()> {
        self.buffer.push((label, self.buffer.len() as u32));
        if self.buffer.len() == self.limit {
            self.flush()?;
        }
        Ok(())
    }
}

struct Slice<'a> {
    file: &'a File,
    extent: Extent,
    offset: u64,
    refills: usize,
}

impl Read for Slice<'_> {
    fn read(&mut self, out: &mut [u8]) -> io::Result<usize> {
        let n = out.len().min((self.extent.stop - self.offset) as usize);
        if n != 0 {
            self.file.seek(SeekFrom::Start(self.offset))?;
            self.refills += 1;
            self.file.read_exact(&mut out[..n])?;
            self.offset += n as u64;
        }
        Ok(n)
    }
}

struct Source<'a> {
    input: BufReader<Slice<'a>>,
    page: Vec<Row>,
    remaining: usize,
    index: usize,
}

impl<'a> Source<'a> {
    fn new(file: &'a File, extent: Extent, capacity: usize) -> Self {
        let remaining = extent.size;
        let offset = extent.start;
        Self {
            input: BufReader::with_capacity(
                capacity,
                Slice {
                    file,
                    extent,
                    offset,
                    refills: 0,
                },
            ),
            page: Vec::with_capacity(wire::PAGE.min(remaining)),
            remaining,
            index: 0,
        }
    }
    fn finish(self, work: &mut PageWork) {
        work.refills += self.input.get_ref().refills;
        work.windows += self.input.capacity();
        work.decoded += self.page.capacity() * size_of::<Row>();
    }
    fn next(&mut self) -> io::Result<Option<(Label, usize)>> {
        if self.page.len() == self.index {
            if self.remaining == 0 {
                let src = self.input.get_ref();
                if src.offset != src.extent.stop || !self.input.buffer().is_empty() {
                    return Err(invalid());
                }
                return Ok(None);
            }
            let n = self.remaining.min(wire::PAGE);
            let size = self.input.get_ref().extent.size;
            self.page.resize(n, ([0; 2], 0));
            wire::read(&mut self.input, &mut self.page, size)?;
            self.remaining -= n;
            self.index = 0;
        }
        let (key, local) = self.page[self.index];
        self.index += 1;
        Ok(Some((
            key,
            self.input.get_ref().extent.first + local as usize,
        )))
    }
}

pub(super) struct Runs<'a> {
    file: &'a File,
    runs: Vec<Extent>,
}

impl Runs<'_> {
    pub fn merge(
        self,
        work: &mut PageWork,
        mut emit: impl FnMut(Label, usize) -> io::Result<()>,
    ) -> io::Result<()> {
        let mut active = BinaryHeap::with_capacity(self.runs.len());
        let mut sources = Vec::with_capacity(self.runs.len());
        let window = (READ_AHEAD / self.runs.len().max(1)).clamp(1, BUFFER);
        for (i, extent) in self.runs.into_iter().enumerate() {
            let cap = window.min((extent.stop - extent.start) as usize);
            let mut source = Source::new(self.file, extent, cap);
            active.push(Reverse((source.next()?.ok_or_else(invalid)?, i)));
            sources.push(source);
        }
        let mut previous = None;
        while let Some(Reverse((pair, i))) = active.pop() {
            if previous.is_some_and(|old| old >= pair) {
                return Err(invalid());
            }
            previous = Some(pair);
            emit(pair.0, pair.1)?;
            if let Some(next) = sources[i].next()? {
                active.push(Reverse((next, i)));
            }
        }
        for source in sources {
            source.finish(work);
        }
        Ok(())
    }
}
