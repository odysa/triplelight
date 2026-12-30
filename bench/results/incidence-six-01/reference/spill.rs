//! Oversized leading keys only. Store exclusive, anonymous runs of
//! sorted (second, third) pairs, dropping every run at the key boundary.
use super::{Pair, Report, invalid};
use std::cmp::Reverse;
use std::collections::BinaryHeap;
use std::fs::{self, File, OpenOptions};
use std::io::{self, BufReader, BufWriter, Read, Seek, Write};
use std::os::unix::fs::OpenOptionsExt;
use std::sync::atomic::{AtomicU64, Ordering};

const BUFFER: usize = 128 << 10;
const FAN_IN: usize = 64;

struct Run {
    file: BufReader<File>,
    left: u64,
}

impl Run {
    fn write(
        rows: u64,
        fill: impl FnOnce(&mut BufWriter<File>) -> io::Result<()>,
    ) -> io::Result<Self> {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        let sequence = NEXT.fetch_add(1, Ordering::Relaxed);
        let path =
            std::env::temp_dir().join(format!("reorder-{}-{sequence}.pairs", std::process::id()));
        let file = OpenOptions::new()
            .read(true)
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(&path)?;
        // Unlink before writing. A failure or killed process cannot leave rows behind.
        fs::remove_file(path)?;
        let mut writer = BufWriter::with_capacity(BUFFER, file);
        fill(&mut writer)?;
        writer.flush()?;
        let mut file = writer.into_inner().map_err(|e| e.into_error())?;
        if file.metadata()?.len() != rows * 16 {
            return Err(invalid("bad temporary run length"));
        }
        file.rewind()?;
        Ok(Self {
            file: BufReader::with_capacity(BUFFER, file),
            left: rows,
        })
    }

    fn pop(&mut self) -> io::Result<Option<Pair>> {
        if self.left == 0 {
            return Ok(None);
        }
        let mut buf = [0; 16];
        self.file.read_exact(&mut buf)?;
        self.left -= 1;
        Ok(Some([
            u64::from_le_bytes(buf[..8].try_into().unwrap()),
            u64::from_le_bytes(buf[8..].try_into().unwrap()),
        ]))
    }
}

fn encode(out: &mut BufWriter<File>, pair: Pair) -> io::Result<()> {
    for id in pair {
        out.write_all(&id.to_le_bytes())?;
    }
    Ok(())
}

#[derive(Default)]
pub(super) struct Runs {
    files: Vec<Run>,
    rows: u64,
}

impl Runs {
    pub(super) fn is_empty(&self) -> bool {
        self.files.is_empty()
    }

    pub(super) fn push(&mut self, pairs: &[Pair], report: &mut Report) -> io::Result<()> {
        // The full WDBench input has room for at most 38 runs even if
        // every row shared one first key. Keep the bound for larger feeds.
        if self.files.len() == FAN_IN {
            let n = self.rows;
            let combined = Run::write(n, |out| self.drain(false, |p| encode(out, p)))?;
            report.disk = report.disk.max(32 * u128::from(n));
            report.writes += 16 * u128::from(n);
            self.files.push(combined);
            self.rows = n;
        }
        self.files.push(Run::write(pairs.len() as u64, |out| {
            for &pair in pairs {
                encode(out, pair)?;
            }
            Ok(())
        })?);
        self.rows += pairs.len() as u64;
        report.disk = report.disk.max(16 * u128::from(self.rows));
        report.writes += 16 * pairs.len() as u128;
        Ok(())
    }

    pub(super) fn drain(
        &mut self,
        ordered: bool,
        mut emit: impl FnMut(Pair) -> io::Result<()>,
    ) -> io::Result<()> {
        if ordered {
            for file in &mut self.files {
                while let Some(pair) = file.pop()? {
                    emit(pair)?;
                }
            }
        } else {
            let mut heads = BinaryHeap::with_capacity(self.files.len());
            for (i, file) in self.files.iter_mut().enumerate() {
                if let Some(pair) = file.pop()? {
                    heads.push(Reverse((pair, i)));
                }
            }
            while let Some(Reverse((pair, i))) = heads.pop() {
                emit(pair)?;
                if let Some(next) = self.files[i].pop()? {
                    heads.push(Reverse((next, i)));
                }
            }
        }
        self.files.clear();
        self.rows = 0;
        Ok(())
    }
}
