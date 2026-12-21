//! A single scratch file for sorted runs of (predicate, object, local slot).
//! Readers share one descriptor and a bounded aggregate readahead target.
use std::cmp::Reverse;
use std::collections::BinaryHeap;
use std::fs::File;
use std::io::{self, BufWriter, Read, Seek, SeekFrom, Write};

type Record = [u64; 3];
const WIDTH: usize = 24;
const READAHEAD: usize = 8 << 20;

pub(super) struct Spool<'a> {
    file: &'a mut File,
    buffer: Vec<Record>,
    limit: usize,
    cuts: Vec<u64>,
}

impl<'a> Spool<'a> {
    pub fn new(file: &'a mut File, limit: usize) -> io::Result<Self> {
        if limit == 0 || file.metadata()?.len() != 0 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "need a nonzero block size and an empty spill file",
            ));
        }
        file.rewind()?;
        Ok(Self {
            file,
            buffer: Vec::with_capacity(limit),
            limit,
            cuts: vec![0],
        })
    }
    pub fn put(&mut self, row: Record) -> io::Result<()> {
        self.buffer.push(row);
        if self.buffer.len() == self.limit {
            self.flush()?
        }
        Ok(())
    }
    fn flush(&mut self) -> io::Result<()> {
        if self.buffer.is_empty() {
            return Ok(());
        }
        self.buffer.sort_unstable();
        let mut writer = BufWriter::new(&mut *self.file);
        for v in self.buffer.iter().flatten() {
            writer.write_all(&v.to_le_bytes())?;
        }
        writer.flush()?;
        self.cuts
            .push(self.cuts.last().unwrap() + (self.buffer.len() * WIDTH) as u64);
        self.buffer.clear();
        Ok(())
    }
    pub fn merge(mut self, mut emit: impl FnMut(Record)) -> io::Result<(usize, u64)> {
        self.flush()?;
        drop(self.buffer);
        let count = self.cuts.len() - 1;
        let bytes = *self.cuts.last().unwrap();
        if self.file.metadata()?.len() != bytes {
            return Err(io::Error::other("changed spill extent"));
        }
        if count == 0 {
            return Ok((0, 0));
        }
        let capacity = (READAHEAD / count / WIDTH).clamp(1, 2048) * WIDTH;
        let mut readers = self
            .cuts
            .windows(2)
            .map(|pair| Reader {
                offset: pair[0],
                stop: pair[1],
                window: vec![0; capacity.min((pair[1] - pair[0]) as usize)],
                cursor: 0,
                valid: 0,
            })
            .collect::<Vec<_>>();
        let mut queue = BinaryHeap::with_capacity(count);
        for (i, reader) in readers.iter_mut().enumerate() {
            if let Some(entry) = reader.take(self.file)? {
                queue.push(Reverse((entry, i)));
            }
        }
        while let Some(Reverse((value, i))) = queue.pop() {
            emit(value);
            if let Some(entry) = readers[i].take(self.file)? {
                queue.push(Reverse((entry, i)));
            }
        }
        Ok((count, bytes))
    }
}

struct Reader {
    offset: u64,
    stop: u64,
    window: Vec<u8>,
    cursor: usize,
    valid: usize,
}

impl Reader {
    fn take(&mut self, file: &mut File) -> io::Result<Option<Record>> {
        if self.cursor == self.valid {
            if self.offset == self.stop {
                return Ok(None);
            }
            let take = self.window.len().min((self.stop - self.offset) as usize);
            file.seek(SeekFrom::Start(self.offset))?;
            file.read_exact(&mut self.window[..take])?;
            self.offset += take as u64;
            self.cursor = 0;
            self.valid = take;
        }
        let mut out = [0; 3];
        for v in &mut out {
            let bytes = &self.window[self.cursor..self.cursor + 8];
            *v = u64::from_le_bytes(bytes.try_into().unwrap());
            self.cursor += 8;
        }
        Ok(Some(out))
    }
}
