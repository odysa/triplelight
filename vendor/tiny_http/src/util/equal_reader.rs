use std::io::Read;
use std::io::Result as IoResult;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::channel;
use std::sync::mpsc::{Receiver, Sender};
use std::sync::Arc;

/// Unread body bytes are discarded through a buffer of this size.
const DISCARD_CHUNK: usize = 8 * 1024;
/// The most unread body bytes discarded to keep the connection usable. A reader with a poison flag and more left than
/// this sets the flag instead of reading: its connection is closed after the response rather than waiting for a body
/// the server refused (a client can declare any length and send it slowly, or not at all).
pub const DISCARD_LIMIT: usize = 64 * 1024;

/// A `Reader` that reads exactly the number of bytes from a sub-reader.
///
/// If the limit is reached, it returns EOF. If the sub-reader ends first, it returns `UnexpectedEof`. If the limit is
/// not reached when the destructor is called, the remaining bytes will be read and thrown away.
pub struct EqualReader<R>
where
    R: Read,
{
    reader: R,
    size: usize,
    last_read_signal: Sender<IoResult<()>>,
    poison: Option<Arc<AtomicBool>>,
}

impl<R> EqualReader<R>
where
    R: Read,
{
    pub fn new(reader: R, size: usize) -> (EqualReader<R>, Receiver<IoResult<()>>) {
        let (tx, rx) = channel();

        let r = EqualReader {
            reader,
            size,
            last_read_signal: tx,
            poison: None,
        };

        (r, rx)
    }

    /// Like `new`, with the connection's poison flag: see `DISCARD_LIMIT`.
    pub fn with_poison(
        reader: R,
        size: usize,
        poison: Arc<AtomicBool>,
    ) -> (EqualReader<R>, Receiver<IoResult<()>>) {
        let (mut r, rx) = EqualReader::new(reader, size);
        r.poison = Some(poison);
        (r, rx)
    }
}

impl<R> Read for EqualReader<R>
where
    R: Read,
{
    fn read(&mut self, buf: &mut [u8]) -> IoResult<usize> {
        if self.size == 0 {
            return Ok(0);
        }

        let buf = if buf.len() < self.size {
            buf
        } else {
            &mut buf[..self.size]
        };

        match self.reader.read(buf) {
            // The connection ended before the declared length: a short body must not read as a complete one.
            Ok(0) if !buf.is_empty() => Err(std::io::Error::new(
                std::io::ErrorKind::UnexpectedEof,
                "request body ended before its declared length",
            )),
            Ok(len) => {
                self.size -= len;
                Ok(len)
            }
            err @ Err(_) => err,
        }
    }
}

impl<R> Drop for EqualReader<R>
where
    R: Read,
{
    fn drop(&mut self) {
        if let Some(poison) = &self.poison {
            if self.size > DISCARD_LIMIT {
                poison.store(true, Ordering::SeqCst);
                return;
            }
        }
        // The size is the client's declared Content-Length, so the discard buffer must not be sized from it.
        let mut buf = [0u8; DISCARD_CHUNK];
        let mut remaining_to_read = self.size;

        while remaining_to_read > 0 {
            let want = remaining_to_read.min(DISCARD_CHUNK);

            match self.reader.read(&mut buf[..want]) {
                Err(e) => {
                    self.last_read_signal.send(Err(e)).ok();
                    break;
                }
                Ok(0) => {
                    self.last_read_signal.send(Ok(())).ok();
                    break;
                }
                Ok(other) => {
                    remaining_to_read -= other;
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::EqualReader;
    use std::io::Read;

    #[test]
    fn test_limit() {
        use std::io::Cursor;

        let mut org_reader = Cursor::new("hello world".to_string().into_bytes());

        {
            let (mut equal_reader, _) = EqualReader::new(org_reader.by_ref(), 5);

            let mut string = String::new();
            equal_reader.read_to_string(&mut string).unwrap();
            assert_eq!(string, "hello");
        }

        let mut string = String::new();
        org_reader.read_to_string(&mut string).unwrap();
        assert_eq!(string, " world");
    }

    #[test]
    fn test_not_enough() {
        use std::io::Cursor;

        let mut org_reader = Cursor::new("hello world".to_string().into_bytes());

        {
            let (mut equal_reader, _) = EqualReader::new(org_reader.by_ref(), 5);

            let mut vec = [0];
            equal_reader.read_exact(&mut vec).unwrap();
            assert_eq!(vec[0], b'h');
        }

        let mut string = String::new();
        org_reader.read_to_string(&mut string).unwrap();
        assert_eq!(string, " world");
    }

    /// Records the largest read it was asked for; serves `left` bytes, then EOF.
    struct Probe {
        left: usize,
        largest_read: usize,
    }

    impl Read for Probe {
        fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
            self.largest_read = self.largest_read.max(buf.len());
            let n = buf.len().min(self.left);
            self.left -= n;
            Ok(n)
        }
    }

    #[test]
    fn a_huge_declared_length_is_discarded_in_fixed_chunks() {
        let mut probe = Probe { left: 100_000, largest_read: 0 };
        {
            let (_equal_reader, _) = EqualReader::new(&mut probe, 1 << 40);
        }
        assert_eq!(probe.left, 0, "the bytes that did arrive are drained");
        assert!(probe.largest_read <= super::DISCARD_CHUNK, "read of {} bytes", probe.largest_read);
    }
}
