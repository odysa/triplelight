//! Record when a complete first SPARQL JSON binding reaches this
//! in-process writer. A serializer window can contain several rows.
use std::io::{self, Write};
use std::time::{Duration, Instant};

#[derive(Default)]
struct Cursor {
    depth: usize,
    quoted: bool,
    escape: bool,
}

impl Cursor {
    fn sees_binding(&mut self, input: &[u8]) -> bool {
        // TripleLight SELECT JSON has no nested object inside its
        // header. Depth 3 is one binding within the results object.
        for &byte in input {
            if self.escape {
                self.escape = false;
            } else if self.quoted && byte == b'\\' {
                self.escape = true;
            } else if byte == b'"' {
                self.quoted = !self.quoted;
            } else if !self.quoted {
                if byte == b'{' {
                    self.depth += 1;
                } else if byte == b'}' {
                    self.depth = self.depth.saturating_sub(1);
                    if self.depth == 2 {
                        return true;
                    }
                }
            }
        }
        false
    }
}

pub(super) struct Body {
    cursor: Cursor,
    start: Instant,
    first: Option<Duration>,
    limit: usize,
    bytes: Vec<u8>,
}

impl Body {
    pub(super) fn new(start: Instant, limit: usize) -> Self {
        Self {
            cursor: Cursor::default(),
            start,
            first: None,
            limit,
            bytes: Vec::new(),
        }
    }
    pub(super) fn finish(self) -> (Option<u128>, Vec<u8>) {
        (self.first.map(|v| v.as_nanos()), self.bytes)
    }
}

impl Write for Body {
    fn write(&mut self, input: &[u8]) -> io::Result<usize> {
        if input.len() > self.limit - self.bytes.len() {
            return Err(io::Error::other("answer exceeded byte limit"));
        }
        self.bytes.extend_from_slice(input);
        if self.first.is_none() && self.cursor.sees_binding(input) {
            self.first = Some(self.start.elapsed());
        }
        Ok(input.len())
    }
    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn marker_survives_quotes_escapes_and_arbitrary_writer_splits() {
        let start = br#"{"head":{"vars":["x"]},"results":{"bindings":["#;
        let binding = br#"{"x":{"type":"literal","value":"{ } \\ \" } "}}"#;
        for width in [1, 2, 3, 32, 4096] {
            let mut out = Body::new(Instant::now(), 1024);
            for bytes in start.chunks(width) {
                out.write_all(bytes).unwrap();
            }
            assert!(out.first.is_none());
            for data in binding[..binding.len() - 1].chunks(width) {
                out.write_all(data).unwrap();
            }
            assert!(out.first.is_none());
            out.write_all(b"}").unwrap();
            let marker = out.first.unwrap();
            out.write_all(b",{}]}}").unwrap();
            assert_eq!(out.first, Some(marker));
            assert_eq!(
                out.finish().1,
                [start.as_slice(), binding, b",{}]}}"].concat()
            );
            let mut empty = Body::new(Instant::now(), start.len() + 3);
            empty.write_all(start).unwrap();
            empty.write_all(b"]}}").unwrap();
            assert!(empty.write_all(b"1").is_err());
            assert!(empty.finish().0.is_none());
        }
    }
}
