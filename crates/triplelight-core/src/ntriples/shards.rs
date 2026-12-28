//! Opening /dev/stdin repeatedly can yield descriptors with one seek
//! position even when the underlying object is a regular file.
use std::{
    fs::File,
    io::{self, BufReader, Read},
    ops::Range,
    path::Path,
    sync::Arc,
};

#[cfg(unix)]
type Source = File;
#[cfg(not(unix))]
type Source = std::sync::Mutex<File>;

/// A disjoint range of a regular file, or the only reader of a stream.
pub struct FileShard {
    source: Arc<Source>,
    span: Option<Range<u64>>,
}

impl FileShard {
    /// Split at line breaks in file order. An empty regular file has no shards.
    pub fn open(path: &Path, parts: usize) -> io::Result<Vec<Self>> {
        Self::split(File::open(path)?, parts.max(1))
    }

    fn split(file: File, parts: usize) -> io::Result<Vec<Self>> {
        let metadata = file.metadata()?;
        #[cfg(not(unix))]
        let file = std::sync::Mutex::new(file);
        let source = Arc::new(file);
        if !metadata.is_file() {
            return Ok(vec![Self { source, span: None }]);
        }
        let size = metadata.len();
        let mut start = 0;
        let mut shards = Vec::new();
        for i in 1..parts {
            if start == size {
                break;
            }
            let target = (u128::from(size) * i as u128 / parts as u128) as u64;
            if target <= start {
                continue;
            }
            let end = Self::boundary(&source, target, size)?;
            shards.push(Self {
                source: source.clone(),
                span: Some(start..end),
            });
            start = end;
        }
        if start < size {
            shards.push(Self {
                source,
                span: Some(start..size),
            });
        }
        Ok(shards)
    }

    // Start one byte before the target so a cut already on a line start
    // stays there. Keep CRLF together even across the buffer boundary.
    fn boundary(source: &Arc<Source>, target: u64, size: u64) -> io::Result<u64> {
        let mut pos = target - 1;
        let mut reader = Self {
            source: source.clone(),
            span: Some(pos..size),
        };
        let mut buf = [0; 4096];
        let mut cr = false;
        loop {
            let n = reader.read(&mut buf)?;
            if n == 0 {
                return Ok(size);
            }
            for &byte in &buf[..n] {
                if byte == b'\n' {
                    return Ok(pos + 1);
                }
                if cr {
                    return Ok(pos);
                }
                cr = byte == b'\r';
                pos += 1;
            }
        }
    }

    /// Buffer the parser's input and report the exact byte count when known.
    /// A pipe can report zero length and still carry statements.
    pub fn into_reader(self) -> (BufReader<Self>, Option<u64>) {
        let size = self.span.as_ref().map(|range| range.end - range.start);
        (BufReader::with_capacity(256 * 1024, self), size)
    }
}

impl Read for FileShard {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        #[cfg(unix)]
        let mut input = &*self.source;
        #[cfg(not(unix))]
        let mut input = self
            .source
            .lock()
            .map_err(|_| io::Error::other("file lock poisoned"))?;

        let Some(range) = &mut self.span else {
            return input.read(buf);
        };
        let n = (range.end - range.start).min(buf.len() as u64) as usize;
        if n == 0 {
            return Ok(0);
        }
        // Reject a short file instead of publishing a partial snapshot.
        #[cfg(unix)]
        {
            use std::os::unix::fs::FileExt;
            input.read_exact_at(&mut buf[..n], range.start)?;
        }
        #[cfg(not(unix))]
        {
            use std::io::{Seek, SeekFrom};
            input.seek(SeekFrom::Start(range.start))?;
            input.read_exact(&mut buf[..n])?;
        }
        range.start += n as u64;
        Ok(n)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{ErrorKind, Seek, SeekFrom};

    #[test]
    fn interleaved_ranges_observe_a_single_file_even_after_replacement() {
        let path = std::env::temp_dir().join(format!("tl-fd-shards-{}", std::process::id()));
        let text = b"abc\ndef\rghi\r\njkl";
        std::fs::write(&path, text).unwrap();
        let mut parent = File::open(&path).unwrap();
        parent.seek(SeekFrom::Start(2)).unwrap();
        let mut parts = FileShard::split(parent.try_clone().unwrap(), 4).unwrap();
        assert_eq!(parts.len(), 4);
        #[cfg(unix)]
        {
            std::fs::remove_file(&path).unwrap();
            std::fs::write(&path, b"another file").unwrap();
        }
        let mut bytes = vec![Vec::new(); parts.len()];
        let mut byte = [0];
        for _ in 0..text.len() {
            for (i, reader) in parts.iter_mut().enumerate().rev() {
                assert_eq!(reader.read(&mut []).unwrap(), 0);
                if reader.read(&mut byte).unwrap() != 0 {
                    bytes[i].push(byte[0]);
                }
            }
        }
        assert_eq!(bytes, [b"abc\n".as_slice(), b"def\r", b"ghi\r\n", b"jkl"]);
        #[cfg(unix)]
        assert_eq!(parent.stream_position().unwrap(), 2);
        std::fs::remove_file(path).unwrap();
    }

    #[test]
    fn a_short_range_is_an_error_even_at_a_line_boundary() {
        let path = std::env::temp_dir().join(format!("tl-short-shard-{}", std::process::id()));
        std::fs::write(&path, b"abc\ndef\n").unwrap();
        let mut parts = FileShard::open(&path, 2).unwrap();
        std::fs::write(&path, b"abc\n").unwrap();
        assert_eq!(
            parts[1].read(&mut [0; 4]).unwrap_err().kind(),
            ErrorKind::UnexpectedEof
        );
        std::fs::remove_file(path).unwrap();
    }
}
