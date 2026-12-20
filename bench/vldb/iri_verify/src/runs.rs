//! Sort full canonical row bytes, including all quotes and delimiters.
//! A shorter IRI need not sort first when the next byte is below '"'.
use super::{Fault, MAX_RECORD};
use flate2::{Compression, read::GzDecoder, write::GzEncoder};
use sha2::{Digest, Sha256};
use std::cmp::Reverse;
use std::collections::BinaryHeap;
use std::fs::File;
use std::io::{self, BufRead, BufReader, BufWriter, Read, Write};
use std::path::Path;

const ARENA: usize = 32 << 20;
const ENTRIES: usize = 512 << 10;
const RUNS: usize = 128;

struct Slot {
    start: u32,
    len: u32,
    copies: u64,
    rank: u64,
}

impl Slot {
    fn row<'a>(&self, data: &'a [u8]) -> &'a [u8] {
        let start = self.start as usize;
        &data[start..start + self.len as usize]
    }
}

// Charge every compressed byte, including the trailer, before writing it.
struct Meter<'a> {
    file: File,
    left: &'a mut u64,
}

impl Write for Meter<'_> {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        if bytes.len() as u64 > *self.left {
            return Err(io::ErrorKind::FileTooLarge.into());
        }
        self.file.write_all(bytes)?;
        *self.left -= bytes.len() as u64;
        Ok(bytes.len())
    }
    fn flush(&mut self) -> io::Result<()> {
        self.file.flush()
    }
}

pub struct Sorter<'a> {
    dir: &'a Path,
    left: u64,
    files: usize,
    data: Vec<u8>,
    slots: Vec<Slot>,
}

impl<'a> Sorter<'a> {
    pub fn new(dir: &'a Path, limit: u64) -> Self {
        Self {
            dir,
            left: limit,
            files: 0,
            data: Vec::with_capacity(ARENA),
            slots: Vec::with_capacity(ENTRIES),
        }
    }

    pub fn push(&mut self, row: &[u8]) -> Result<(), Fault> {
        if let Some(last) = self.slots.last_mut()
            && last.row(&self.data) == row
        {
            last.copies += 1;
            return Ok(());
        }
        if self.slots.len() == ENTRIES || self.data.len() + row.len() > ARENA {
            self.spill()?;
        }
        self.slots.push(Slot {
            start: self.data.len() as u32,
            len: row.len() as u32,
            copies: 1,
            rank: 0,
        });
        self.data.extend_from_slice(row);
        Ok(())
    }

    fn sort(&mut self) -> usize {
        // Prove a common prefix over the whole batch before eliding it
        // in sort comparisons and writing it once in the run header.
        let mut common = self.slots.first().map_or(0, |slot| slot.len as usize);
        for slot in self.slots.iter().skip(1) {
            let row = slot.row(&self.data);
            common = common.min(row.len());
            if self.data[..common] != row[..common] {
                common = self.data.iter().zip(row).position(|(a, b)| a != b).unwrap();
            }
        }
        // Cache the next eight bytes beside the offsets. Equal short keys
        // still compare the complete canonical suffix, including punctuation.
        for slot in &mut self.slots {
            let tail = &slot.row(&self.data)[common..];
            let n = tail.len().min(8);
            let mut bytes = [0; 8];
            bytes[..n].copy_from_slice(&tail[..n]);
            slot.rank = u64::from_be_bytes(bytes);
        }
        self.slots.sort_unstable_by(|a, b| {
            a.rank
                .cmp(&b.rank)
                .then_with(|| a.row(&self.data)[common..].cmp(&b.row(&self.data)[common..]))
        });
        common
    }

    fn spill(&mut self) -> Result<(), Fault> {
        if self.files == RUNS {
            return Err(Fault::Replay);
        }
        let common = self.sort();
        let file = File::create_new(self.dir.join(self.files.to_string()))?;
        let sink = Meter {
            file,
            left: &mut self.left,
        };
        let mut out = BufWriter::new(GzEncoder::new(sink, Compression::fast()));
        out.write_all(&(common as u32).to_le_bytes())?;
        out.write_all(&self.data[..common])?;
        for entry in &self.slots {
            out.write_all(&entry.len.to_le_bytes())?;
            out.write_all(&entry.copies.to_le_bytes())?;
            out.write_all(&entry.row(&self.data)[common..])?;
        }
        out.into_inner().map_err(|e| e.into_error())?.finish()?;
        self.files += 1;
        self.slots.clear();
        self.data.clear();
        Ok(())
    }

    pub fn finish(mut self, hash: &mut Sha256, count: u64) -> Result<u64, Fault> {
        let mut remaining = count;
        if self.files == 0 {
            self.sort();
            for entry in &self.slots {
                feed(hash, entry.row(&self.data), entry.copies, &mut remaining)?;
            }
        } else {
            self.spill()?;
            drop(self.slots);
            drop(self.data);
            let mut readers = Vec::new();
            let mut heap = BinaryHeap::new();
            for i in 0..self.files {
                let file = File::open(self.dir.join(i.to_string()))?;
                let mut input = BufReader::new(GzDecoder::new(file));
                let common = length(&mut input)?;
                let mut row = vec![0; common];
                input.read_exact(&mut row)?;
                let copies = read(&mut input, &mut row, common)?.ok_or(Fault::Io)?;
                heap.push(Reverse((row, i, copies)));
                readers.push((input, common));
            }
            while let Some(Reverse((mut row, i, copies))) = heap.pop() {
                feed(hash, &row, copies, &mut remaining)?;
                let (input, common) = &mut readers[i];
                if let Some(n) = read(input, &mut row, *common)? {
                    heap.push(Reverse((row, i, n)));
                }
            }
        }
        if remaining != 0 {
            return Err(Fault::Io);
        }
        Ok(self.left)
    }
}

fn length(input: &mut impl BufRead) -> Result<usize, Fault> {
    let mut len = [0; 4];
    input.read_exact(&mut len)?;
    let n = u32::from_le_bytes(len) as usize;
    if n > MAX_RECORD + 1 {
        return Err(Fault::Io);
    }
    Ok(n)
}

fn read(input: &mut impl BufRead, row: &mut Vec<u8>, common: usize) -> Result<Option<u64>, Fault> {
    if input.fill_buf()?.is_empty() {
        return Ok(None);
    }
    let n = length(input)?;
    let mut copies = [0; 8];
    input.read_exact(&mut copies)?;
    if n < common || n == 0 {
        return Err(Fault::Io);
    }
    row.resize(n, 0);
    input.read_exact(&mut row[common..])?;
    Ok(Some(u64::from_le_bytes(copies)))
}

fn feed(hash: &mut Sha256, row: &[u8], copies: u64, remaining: &mut u64) -> Result<(), Fault> {
    if copies == 0 || copies > *remaining {
        return Err(Fault::Io);
    }
    *remaining -= copies;
    for _ in 0..copies {
        hash.update(row);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    #[test]
    fn merge_keeps_copies_and_rejects_corrupt_runs() {
        let dir = std::env::temp_dir().join(format!("verify-test-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        let run = |cap, corrupt| {
            let mut hash = Sha256::new();
            let mut sorter = Sorter::new(&dir, cap);
            let result = (|| {
                for _ in 0..3 {
                    for value in [b"\n[2]", b"\n[1]", b"\n[1]"] {
                        sorter.push(value)?;
                    }
                    sorter.spill()?;
                }
                if corrupt {
                    let file = fs::OpenOptions::new().write(true).open(dir.join("0"))?;
                    file.set_len(file.metadata()?.len() - 1)?;
                }
                sorter.push(b"\n[0]")?;
                let left = sorter.finish(&mut hash, 10)?;
                assert_eq!(
                    hash.finalize(),
                    Sha256::digest(b"\n[0]\n[1]\n[1]\n[1]\n[1]\n[1]\n[1]\n[2]\n[2]\n[2]")
                );
                Ok::<_, Fault>(cap - left)
            })();
            for entry in fs::read_dir(&dir).unwrap() {
                fs::remove_file(entry.unwrap().path()).unwrap();
            }
            result
        };
        let peak = run(1024, false).unwrap();
        assert_eq!(run(peak, false).unwrap(), peak);
        assert!(matches!(run(peak - 1, false), Err(Fault::Replay)));
        assert!(matches!(run(peak, true), Err(Fault::Io)));
        fs::remove_dir(&dir).unwrap();
    }
}
