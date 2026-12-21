//! One optional repeat of the final build and probe. Spill::write_with
//! has closed every writer and owns the directory until both passes end.
//! Keep the actual descriptors across rollback. A changed directory entry
//! must never redirect a repeat to different input.
mod checkpoint;
mod price;
use super::{Encoding, Spill};
use crate::MemoryBudget;
use crate::limits::record::Frame;
use crate::model::TermId;
use checkpoint::Checkpoint;
pub(crate) use price::{Prices, Trial};
use std::fs::File;
use std::io::{self, BufReader, Read, Seek, SeekFrom};
use std::time::SystemTime;

struct Pin<'a> {
    run: &'a Spill,
    part: usize,
    file: File,
    length: u64,
    modified: SystemTime,
}

fn changed() -> io::Error {
    io::Error::new(
        io::ErrorKind::InvalidData,
        "spill changed during a final probe",
    )
}

impl<'a> Pin<'a> {
    fn open(run: &'a Spill, part: usize) -> io::Result<Option<Self>> {
        let file = File::open(run.path(part))?;
        let meta = file.metadata()?;
        if !meta.is_file() {
            return Err(changed());
        }
        let length = meta.len();
        let (count, expected) = run.extent(part);
        if expected.is_some_and(|n| n != length)
            || (run.encoding == Encoding::Raw
                && (count as u128 * (run.width as u128 + 1)).checked_mul(8) != Some(length as u128))
        {
            return Err(changed());
        }
        let modified = match meta.modified() {
            Ok(value) => value,
            Err(e) if e.kind() == io::ErrorKind::Unsupported => return Ok(None),
            Err(e) => return Err(e),
        };
        Ok(Some(Self {
            run,
            part,
            file,
            length,
            modified,
        }))
    }

    fn matches(&self, run: &Spill, part: usize) -> bool {
        std::ptr::eq(self.run, run) && self.part == part
    }

    /// Seek after the prior pass has dropped every buffered reader.
    fn prepare(&self, offset: Option<u64>) -> io::Result<&File> {
        self.validate()?;
        if let Some(pos) = offset
            && (pos >= self.length || (&self.file).seek(SeekFrom::Start(pos))? != pos)
        {
            return Err(changed());
        }
        Ok(&self.file)
    }

    fn validate(&self) -> io::Result<()> {
        let meta = self.file.metadata()?;
        if meta.len() != self.length || meta.modified()? != self.modified {
            return Err(changed());
        }
        Ok(())
    }
}

pub(crate) struct Replay<'a> {
    input: [Pin<'a>; 2],
    budget: &'a MemoryBudget,
    repeated: bool,
    checkpoint: Checkpoint,
}

impl Drop for Replay<'_> {
    fn drop(&mut self) {
        self.checkpoint.report(self.budget);
    }
}

impl<'a> Replay<'a> {
    pub(crate) fn covered(&self) -> io::Result<usize> {
        self.checkpoint.covered()
    }

    /// The price is in units of new header bytes. This gate precedes
    /// every allocation specific to the speculative pass.
    pub(crate) fn pin(
        budget: &'a MemoryBudget,
        build: &'a Spill,
        probe: &'a Spill,
        part: usize,
        trial: Trial,
    ) -> io::Result<Option<Self>> {
        let Some(build) = Pin::open(build, part)? else {
            return Ok(None);
        };
        let Some(probe) = Pin::open(probe, part)? else {
            return Ok(None);
        };
        if !trial.admitted(build.length, probe.length) {
            return Ok(None);
        }
        budget.trial_opened();
        let (keep, observer) = trial.start(probe.length);
        Ok(Some(Self {
            input: [build, probe],
            budget,
            repeated: false,
            checkpoint: Checkpoint::new(budget.spill_growth().checkpoint().map(|_| keep), observer),
        }))
    }

    /// Recheck after each pass and before a restart. Metadata is only
    /// an extra fault check. The query remains the sole writer.
    pub(crate) fn validate(&self) -> io::Result<()> {
        for pin in &self.input {
            pin.validate()?
        }
        Ok(())
    }

    pub(crate) fn restart(&mut self, discarded: usize) -> io::Result<()> {
        debug_assert!(!self.repeated);
        self.budget.trial_rewound(discarded);
        self.validate()?;
        self.repeated = true;
        Ok(())
    }

    pub(crate) fn deliver(&self, left: u64, right: u64) -> io::Result<bool> {
        self.checkpoint.deliver((left, right))
    }

    pub(crate) fn invalidate(&mut self, extra: usize) {
        self.checkpoint.reset();
        self.budget.discard_checkpoint(extra);
    }

    pub(crate) fn finish(&self) -> io::Result<()> {
        self.validate()?;
        self.checkpoint.complete()
    }

    fn source(&self, run: &Spill, part: usize) -> io::Result<(&File, bool, u64)> {
        for (index, pin) in self.input.iter().enumerate() {
            if pin.matches(run, part) {
                let probe = index == 1;
                let (record, offset) = if probe && self.repeated {
                    self.checkpoint.position()?
                } else {
                    (0, 0)
                };
                if record >= run.rows(part) {
                    return Err(changed());
                }
                let file = pin.prepare(self.repeated.then_some(offset))?;
                if probe && self.repeated {
                    self.checkpoint.opened(self.budget);
                }
                return Ok((file, probe, record));
            }
        }
        Err(changed())
    }

    fn next_probe(&self, ordinal: u64, offset: u64) -> io::Result<()> {
        self.checkpoint.record(ordinal, offset)
    }

    fn close(&self, records: u64, fetched: u64, unread: usize) {
        self.budget
            .trial_scan(self.repeated, records, fetched - unread as u64, fetched);
    }
}

enum Source<'a> {
    Single(File),
    Pinned {
        file: &'a File,
        replay: &'a Replay<'a>,
        fetched: u64,
        probe: bool,
    },
}

impl Read for Source<'_> {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        match self {
            Self::Single(file) => file.read(buf),
            Self::Pinned { file, fetched, .. } => {
                let n = file.read(buf)?;
                *fetched += n as u64;
                Ok(n)
            }
        }
    }
}

/// One file at a time. Count a record only after decoding, before
/// delivering it to a consumer that may cancel or fail to grow.
pub(super) struct Cursor<'a> {
    file: BufReader<Source<'a>>,
    raw: Vec<u8>,
    records: u64,
    first: u64,
    encoding: Encoding,
}

impl<'a> Cursor<'a> {
    pub(super) fn open(
        run: &Spill,
        part: usize,
        buffer: usize,
        replay: Option<&'a Replay<'_>>,
    ) -> io::Result<Self> {
        let (source, first) = match replay {
            Some(replay) => {
                let (file, probe, mark) = replay.source(run, part)?;
                (
                    Source::Pinned {
                        file,
                        replay,
                        fetched: 0,
                        probe,
                    },
                    mark,
                )
            }
            None => (Source::Single(File::open(run.path(part))?), 0),
        };
        Ok(Self {
            file: BufReader::with_capacity(buffer, source),
            raw: vec![0; 8 * (run.width + 1)],
            records: 0,
            first,
            encoding: run.encoding,
        })
    }

    /// The current offset excludes unread buffered bytes. The end
    /// check uses the original file position even after a seek.
    pub(super) fn next(&self, rows: u64, check: &impl Fn()) -> io::Result<Option<bool>> {
        let current = self.first.checked_add(self.records).ok_or_else(changed)?;
        if current >= rows {
            return Ok(None);
        }
        if self.records.is_multiple_of(4096) {
            check()
        }
        if let Source::Pinned {
            replay,
            fetched,
            probe: true,
            ..
        } = self.file.get_ref()
        {
            replay.next_probe(self.records, fetched - self.file.buffer().len() as u64)?;
        }
        Ok(Some(current + 1 == rows))
    }

    fn row(&mut self, out: &mut Vec<TermId>, last: bool) -> io::Result<u64> {
        let seq = self
            .encoding
            .decode_into(&mut self.file, &mut self.raw, last, out)?;
        self.records += 1;
        Ok(seq)
    }

    pub(super) fn frame(&mut self, last: bool) -> io::Result<Frame<'_>> {
        let frame = Frame::read(&mut self.file, &mut self.raw, last)?;
        self.records += 1;
        Ok(frame)
    }
}

impl Drop for Cursor<'_> {
    fn drop(&mut self) {
        if let Source::Pinned {
            replay, fetched, ..
        } = self.file.get_ref()
        {
            replay.close(self.records, *fetched, self.file.buffer().len());
        }
    }
}

/// A scan may borrow a single decoded row for every invocation.
/// A false result stops only at a complete record boundary.
pub(crate) fn scan_rows(
    run: &Spill,
    f: usize,
    buffer: usize,
    reuse: bool,
    replay: Option<&Replay<'_>>,
    check: impl Fn(),
    mut accept: impl FnMut(u64, &[TermId]) -> bool,
) -> io::Result<bool> {
    let mut cursor = Cursor::open(run, f, buffer, replay)?;
    let mut scratch = reuse.then(|| Vec::with_capacity(run.width));
    let rows = run.rows(f);
    while let Some(last) = cursor.next(rows, &check)? {
        let mut once;
        let row = match &mut scratch {
            Some(row) => row,
            None => {
                once = Vec::with_capacity(run.width);
                &mut once
            }
        };
        let seq = cursor.row(row, last)?;
        if !accept(seq, row) {
            return Ok(false);
        }
    }
    Ok(true)
}
