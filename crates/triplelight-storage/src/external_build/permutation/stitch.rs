//! Run generation during ID translation. A single sorted tape serves as
//! both the input of the SPO merge and a replay source for other orders.
use super::{FixedSort, Perm, bad, balanced_budget, write_index};
use crate::{block_codec::scratch, external_build::ranges, fixed_sort::sort_grouped};
use std::{
    cmp::Reverse,
    collections::BinaryHeap,
    fs::{self, File, OpenOptions},
    io::{self, BufRead, BufReader, BufWriter, Write},
    ops::Range,
    path::Path,
};

type Key = [u8; 12];
const BUF: usize = 128 << 10;
const MAX_CHAINS: usize = 512;

struct Run {
    first: Key,
    last: Key,
    rows: usize,
    bytes: Range<u64>,
}

pub(super) struct Tape {
    packed: bool,
    runs: Vec<Run>,
    count: u64,
    bytes: u64,
}

pub(super) struct Builder {
    tape: Tape,
    capacity: usize,
    pending: Vec<Key>,
    buffer: Vec<u8>,
}

impl Builder {
    pub(super) fn new(budget: usize, packed: bool) -> Self {
        Self {
            tape: Tape {
                packed,
                runs: Vec::new(),
                count: 0,
                bytes: 0,
            },
            capacity: (budget / size_of::<Key>()).max(1),
            pending: Vec::new(),
            buffer: Vec::new(),
        }
    }

    pub(super) fn push(&mut self, file: &mut impl Write, key: Key) -> io::Result<()> {
        if self.pending.len() == self.capacity {
            self.spill(file)?;
        }
        if self.pending.capacity() == 0 {
            self.pending
                .try_reserve_exact(self.capacity)
                .map_err(io::Error::other)?;
        }
        self.pending.push(key);
        Ok(())
    }

    pub(super) fn spill(&mut self, file: &mut impl Write) -> io::Result<()> {
        if self.pending.is_empty() {
            return Ok(());
        }
        sort_grouped::<12, 4>(&mut self.pending);
        let start = self.tape.bytes;
        for page in self.pending.chunks(scratch::ROWS) {
            let len = scratch::write(file, page, self.tape.packed, &mut self.buffer)?;
            self.tape.bytes = self
                .tape
                .bytes
                .checked_add(len as u64)
                .ok_or_else(|| bad("run size overflow"))?;
        }
        let rows = self.pending.len();
        self.tape.count = self
            .tape
            .count
            .checked_add(rows as u64)
            .ok_or_else(|| bad("run length overflow"))?;
        self.tape.runs.push(Run {
            first: self.pending[0],
            last: self.pending[rows - 1],
            rows,
            bytes: start..self.tape.bytes,
        });
        self.pending.clear();
        Ok(())
    }

    pub(super) fn finish(mut self, file: &mut impl Write, count: u64) -> io::Result<Tape> {
        self.spill(file)?;
        if self.tape.count != count {
            return Err(bad("wrong number of run rows"));
        }
        Ok(self.tape)
    }
}

impl Tape {
    fn check_len(&self, file: &File) -> io::Result<()> {
        if file.metadata()?.len() != self.bytes {
            return Err(bad("wrong run file size"));
        }
        Ok(())
    }

    pub(super) fn build(
        &self,
        input: &Path,
        output: &Path,
        perm: Perm,
        budget: usize,
    ) -> io::Result<[u8; 32]> {
        let parent = input.parent().ok_or_else(|| bad("missing run directory"))?;
        let file = File::open(input)?;
        self.check_len(&file)?;
        if perm == Perm::Spo {
            return self.merge(&file, parent, output, perm, budget);
        }

        // Every order needs all rows, but only SPO needs them globally
        // sorted. Sequential physical replay avoids repeating that merge.
        let order = perm.order();
        let stream = Cursor::new(&file, self.runs.iter().collect()).map(|record| {
            let key = record?;
            let (fields, _) = key.as_chunks::<4>();
            Ok::<Key, io::Error>(order.map(|i| fields[i]).as_flattened().try_into().unwrap())
        });
        if self.count <= (budget / 12) as u64 {
            let mut rows = Vec::new();
            rows.try_reserve_exact(self.count as usize)
                .map_err(io::Error::other)?;
            for row in stream {
                rows.push(row?);
            }
            sort_grouped::<12, 4>(&mut rows);
            if std::env::var_os("TL_BUILD_TRACE").is_some() {
                eprintln!(
                    "[build runs] perm={perm:?} rows={} bytes=0 in_memory=true",
                    self.count
                );
            }
            return write_index::<3, 12>(output, rows.into_iter().map(Ok));
        }

        let temp = parent.join(format!(".order-{}", perm as u8));
        let mut writer = BufWriter::with_capacity(
            BUF,
            OpenOptions::new()
                .write(true)
                .create_new(true)
                .open(&temp)?,
        );
        let mut sorted = Builder::new(balanced_budget::<12>(self.count, budget), self.packed);
        for row in stream {
            sorted.push(&mut writer, row?)?;
        }
        let tape = sorted.finish(&mut writer, self.count)?;
        writer.flush()?;
        drop(writer);
        let file = File::open(&temp)?;
        tape.check_len(&file)?;
        let identity = tape.merge(&file, parent, output, perm, budget)?;
        drop(file);
        fs::remove_file(temp)?;
        Ok(identity)
    }

    fn merge(
        &self,
        file: &File,
        parent: &Path,
        output: &Path,
        perm: Perm,
        budget: usize,
    ) -> io::Result<[u8; 32]> {
        let streams = ranges::chains(&self.runs, |r| (&r.first, &r.last));
        let heads = streams.len();
        let capacity = (budget / (BUF + size_of::<Cursor>() + 128)).min(MAX_CHAINS);
        if std::env::var_os("TL_BUILD_TRACE").is_some() {
            eprintln!(
                "[build runs] perm={perm:?} rows={} bytes={} runs={} chains={heads} capacity={capacity} packed={} fallback={}",
                self.count,
                self.bytes,
                self.runs.len(),
                self.packed,
                heads > capacity
            );
        }
        if heads > capacity {
            // The tape is complete before the fallback decision. No
            // partial output can be published or merged twice.
            let mut sorter = FixedSort::new(parent, budget)?;
            for record in Cursor::new(file, self.runs.iter().collect()) {
                sorter.push(record?)?;
            }
            return write_index::<3, 12>(output, sorter.finish_stream()?);
        }
        if heads == 1 {
            return write_index::<3, 12>(
                output,
                Cursor::new(file, streams.into_iter().next().unwrap()),
            );
        }
        let merge = Merge::new(file, streams)?;
        write_index::<3, 12>(output, merge)
    }
}

struct Cursor<'a> {
    file: &'a File,
    pending: std::vec::IntoIter<&'a Run>,
    active: Option<(&'a Run, BufReader<ranges::Extent<'a>>)>,
    remaining: usize,
    page: [Key; scratch::ROWS],
    start: usize,
    end: usize,
}

impl<'a> Cursor<'a> {
    fn new(file: &'a File, runs: Vec<&'a Run>) -> Self {
        Self {
            file,
            pending: runs.into_iter(),
            active: None,
            remaining: 0,
            page: [[0; 12]; scratch::ROWS],
            start: 0,
            end: 0,
        }
    }

    fn refill(&mut self) -> io::Result<bool> {
        if self.remaining == 0 {
            let Some(run) = self.pending.next() else {
                return Ok(false);
            };
            self.active = Some((
                run,
                BufReader::with_capacity(BUF, ranges::Extent::new(self.file, run.bytes.clone())),
            ));
            self.remaining = run.rows;
        }
        let (run, reader) = self.active.as_mut().unwrap();
        let first_page = self.remaining == run.rows;
        let last = if first_page {
            run.first
        } else {
            self.page[self.end - 1]
        };
        self.start = 0;
        self.end = scratch::ROWS.min(self.remaining);
        let rows = &mut self.page[..self.end];
        scratch::read(reader, rows)?;
        if rows[0] < last || (first_page && rows[0] != run.first) || !rows.is_sorted() {
            return Err(bad("invalid run order"));
        }
        self.remaining -= self.end;
        if self.remaining == 0 && (rows[self.end - 1] != run.last || !reader.fill_buf()?.is_empty())
        {
            return Err(bad("invalid run boundary"));
        }
        Ok(true)
    }
}

impl Iterator for Cursor<'_> {
    type Item = io::Result<Key>;
    fn next(&mut self) -> Option<Self::Item> {
        if self.start == self.end {
            match self.refill() {
                Ok(true) => {}
                Ok(false) => return None,
                Err(err) => return Some(Err(err)),
            }
        }
        self.start += 1;
        Some(Ok(self.page[self.start - 1]))
    }
}

struct Merge<'a> {
    streams: Vec<Cursor<'a>>,
    heap: BinaryHeap<Reverse<(Key, usize)>>,
}

impl<'a> Merge<'a> {
    fn new(file: &'a File, runs: Vec<Vec<&'a Run>>) -> io::Result<Self> {
        let mut heap = BinaryHeap::with_capacity(runs.len());
        let mut streams = Vec::with_capacity(runs.len());
        for (i, chain) in runs.into_iter().enumerate() {
            let mut cursor = Cursor::new(file, chain);
            let head = cursor.next().ok_or_else(|| bad("empty run stream"))??;
            heap.push(Reverse((head, i)));
            streams.push(cursor);
        }
        Ok(Self { streams, heap })
    }
}

impl Iterator for Merge<'_> {
    type Item = io::Result<Key>;
    fn next(&mut self) -> Option<Self::Item> {
        let mut top = self.heap.peek_mut()?;
        let Reverse((key, i)) = *top;
        match self.streams[i].next() {
            Some(Ok(next)) => *top = Reverse((next, i)),
            Some(Err(e)) => return Some(Err(e)),
            None => {
                std::collections::binary_heap::PeekMut::pop(top);
            }
        }
        Some(Ok(key))
    }
}

#[cfg(test)]
mod tests;
