use std::io::{Error, ErrorKind, Read, Result as IoResult};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;

/// A reader that fails every read once its flag is set: a connection whose request body was refused and left unread
/// stops there, instead of reading that body as its next request.
pub struct Poisonable<R> {
    inner: R,
    flag: Arc<AtomicBool>,
}

impl<R> Poisonable<R> {
    pub fn new(inner: R, flag: Arc<AtomicBool>) -> Poisonable<R> {
        Poisonable { inner, flag }
    }
}

impl<R: Read> Read for Poisonable<R> {
    fn read(&mut self, buf: &mut [u8]) -> IoResult<usize> {
        if self.flag.load(Ordering::SeqCst) {
            return Err(Error::new(ErrorKind::ConnectionAborted, "request body refused and left unread"));
        }
        self.inner.read(buf)
    }
}

/// A request body that sets its connection's flag if it is dropped before its end (a chunked body has no declared
/// length to discard by, so an unfinished one always ends the connection).
pub struct PoisonUnlessDrained<R> {
    inner: R,
    done: bool,
    flag: Option<Arc<AtomicBool>>,
}

impl<R> PoisonUnlessDrained<R> {
    pub fn new(inner: R, flag: Option<Arc<AtomicBool>>) -> PoisonUnlessDrained<R> {
        PoisonUnlessDrained { inner, done: false, flag }
    }
}

impl<R: Read> Read for PoisonUnlessDrained<R> {
    fn read(&mut self, buf: &mut [u8]) -> IoResult<usize> {
        let n = self.inner.read(buf)?;
        if n == 0 && !buf.is_empty() {
            self.done = true;
        }
        Ok(n)
    }
}

impl<R> Drop for PoisonUnlessDrained<R> {
    fn drop(&mut self) {
        // Runs before `inner` (and the connection's reader inside it) is released to the next request.
        if let (false, Some(flag)) = (self.done, &self.flag) {
            flag.store(true, Ordering::SeqCst);
        }
    }
}
