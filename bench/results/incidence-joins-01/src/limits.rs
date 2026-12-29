//! Per-invocation logical limits. Physical memory also depends on the
//! allocator and the operator. Use an OS limit for a hard RSS envelope.
use super::{Result, ensure, integer};
use std::{fs::File, io::Read};

#[derive(Clone, Copy)]
pub struct Limits {
    pub rows: usize,
    pub bytes: usize,
    pub cells: usize,
}
impl Default for Limits {
    fn default() -> Self {
        Self {
            rows: 128_000_000,
            bytes: 2 << 30,
            cells: 12_000_000,
        }
    }
}
impl Limits {
    pub fn parse(a: &[String]) -> Result<(Self, &[String])> {
        if let [name, r, b, c, tail @ ..] = a {
            if name == "--limits" {
                let rows = integer(r)? as usize;
                let bytes = integer(b)? as usize;
                let cells = integer(c)? as usize;
                ensure(
                    rows <= u32::MAX as usize
                        && bytes < isize::MAX as usize
                        && cells <= 6 * u32::MAX as usize,
                    "limits exceed addressable range",
                )?;
                return Ok((Self { rows, bytes, cells }, tail));
            }
        }
        Ok((Self::default(), a))
    }
    pub fn load(self, path: &str) -> Result<Vec<u8>> {
        let file = File::open(path)?;
        let meta = file.metadata()?;
        let n = meta.len() as usize;
        ensure(
            meta.is_file() && n <= self.bytes,
            "image byte limit or non-file",
        )?;
        let mut data = vec![0; n];
        let mut reader = file.take(n as u64 + 1);
        reader.read_exact(&mut data)?;
        ensure(reader.read(&mut [0])? == 0, "image length changed")?;
        Ok(data)
    }
    pub fn check(self, size: usize) -> Result<()> {
        ensure(size <= self.cells, "operator cell limit")
    }
}
