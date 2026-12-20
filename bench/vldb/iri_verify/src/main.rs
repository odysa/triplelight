//! Private subprocess for fast_select.py. Exit 3 requests a strict full replay.
mod compact;
mod runs;

use sha2::{Digest, Sha256};
use std::io::{self, Read};
use std::path::Path;
use std::process::ExitCode;

const MAX_RECORD: usize = 128 << 10;

#[derive(Debug)]
enum Fault {
    Replay,
    Rows,
    Bytes,
    Io,
}

impl From<io::Error> for Fault {
    fn from(error: io::Error) -> Self {
        match error.kind() {
            // A differently packed generic merge may fit this same budget.
            io::ErrorKind::FileTooLarge => Self::Replay,
            _ => Self::Io,
        }
    }
}

struct Input<R> {
    source: R,
    buffer: Vec<u8>,
    start: usize,
    end: usize,
    eof: bool,
    total: u64,
    wire: Sha256,
}

impl<R: Read> Input<R> {
    // Keep a whole bounded record plus its separators available. Unknown
    // or longer records will be reparsed by the strict generic verifier.
    fn window(&mut self, max: u64) -> Result<&[u8], Fault> {
        if !self.eof && self.end - self.start <= MAX_RECORD + 4 {
            self.buffer.copy_within(self.start..self.end, 0);
            self.end -= self.start;
            self.start = 0;
            while self.end < self.buffer.len() {
                let n = self.source.read(&mut self.buffer[self.end..])?;
                if n == 0 {
                    self.eof = true;
                    break;
                }
                self.total += n as u64;
                if self.total > max {
                    return Err(Fault::Bytes);
                }
                self.wire.update(&self.buffer[self.end..self.end + n]);
                self.end += n;
            }
        }
        Ok(&self.buffer[self.start..self.end])
    }
}

fn hex(hash: Sha256) -> String {
    use std::fmt::Write;
    let mut result = String::with_capacity(64);
    for byte in hash.finalize() {
        write!(result, "{byte:02x}").unwrap();
    }
    result
}

fn verify() -> Result<(), Fault> {
    let args: Vec<_> = std::env::args().collect();
    let [_, dir, order, rows, bytes, scratch] = args.as_slice() else {
        return Err(Fault::Io);
    };
    let max_rows: u64 = rows.parse().map_err(|_| Fault::Io)?;
    let max_bytes: u64 = bytes.parse().map_err(|_| Fault::Io)?;
    let limit: u64 = scratch.parse().map_err(|_| Fault::Io)?;
    let mut sorter = match order.as_str() {
        "ordered" => None,
        "bag" => Some(runs::Sorter::new(Path::new(dir), limit)),
        _ => return Err(Fault::Io),
    };
    let mut input = Input {
        source: io::stdin().lock(),
        buffer: vec![0; MAX_RECORD * 2],
        start: 0,
        end: 0,
        eof: false,
        total: 0,
        wire: Sha256::new(),
    };
    let (layout, consumed) =
        compact::Layout::parse(input.window(max_bytes)?).ok_or(Fault::Replay)?;
    input.start += consumed;
    let mut hash = Sha256::new();
    hash.update(&layout.projection);
    let mut row = Vec::new();
    let mut count = 0;
    loop {
        let data = input.window(max_bytes)?;
        // A window this short is only returned at EOF. No trailing bytes,
        // trailing comma or partial binding can produce a successful digest.
        if data == b"]}}" {
            break;
        }
        let sep = usize::from(count != 0);
        if sep != 0 && data.first() != Some(&b',') {
            return Err(Fault::Replay);
        }
        let used = layout
            .binding(&data[sep..], &mut row)
            .ok_or(Fault::Replay)?;
        input.start += used + sep;
        count += 1;
        if count > max_rows {
            return Err(Fault::Rows);
        }
        if let Some(sorter) = &mut sorter {
            sorter.push(&row)?;
        } else {
            hash.update(&row);
        }
    }
    let peak = match sorter {
        Some(sorter) => limit - sorter.finish(&mut hash, count)?,
        None => 0,
    };
    println!(
        "{count} {} {} {} {peak}",
        hex(hash),
        input.total,
        hex(input.wire)
    );
    Ok(())
}

fn main() -> ExitCode {
    let status = match verify() {
        Ok(()) => return ExitCode::SUCCESS,
        Err(Fault::Replay) => return ExitCode::from(3),
        Err(Fault::Bytes) => "oversized_bytes",
        Err(Fault::Rows) => "oversized_rows",
        Err(Fault::Io) => "io_error",
    };
    println!("{status}");
    ExitCode::from(2)
}
