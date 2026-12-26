//! The untimed prefix collector reads one private append range after each
//! serialized request. Publish the outcome of that append in the public
//! dispatch. A declined batch or a partial proof has no range to publish.
use super::{Config, File, Meter, Mode, Path, Space, Write, append, io};

const BUFFER: usize = 8192;

pub(super) fn enabled(cfg: &Config) -> bool {
    cfg.trace.is_some() && cfg.replay.is_none()
        && matches!(cfg.mode, Mode::Paired | Mode::Meeting)
        && std::env::var_os("TL_CRJ_STRIP").is_none()
}

/// Keep the old length until the complete newline-terminated record has
/// been flushed and the last cancellation check passed. The writer drops
/// before the guard on both an I/O error and a query interrupt.
struct Pending {
    file: File,
    start: u64,
    committed: bool,
}

impl Drop for Pending {
    fn drop(&mut self) {
        if !self.committed && let Err(e) = self.file.set_len(self.start) {
            eprintln!("TL_CRJ_TRACE rollback failed: {e}");
        }
    }
}

fn publish(path: &Path, log: Option<&Path>, encode: impl FnOnce(&mut io::BufWriter<&File>) -> io::Result<()>) -> io::Result<()> {
    if Some(path) == log {
        return Err(io::Error::other("private transcript and dispatch must be separate"))
    }
    let file = append(path)?;
    file.try_lock().map_err(|e| match e {
        std::fs::TryLockError::Error(e) => e,
        std::fs::TryLockError::WouldBlock => io::Error::other("private transcript is busy"),
    })?;
    let meta = file.metadata()?;
    if !meta.is_file() {
        return Err(io::Error::other("private transcript requires a regular file"))
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        if meta.mode() & 0o077 != 0 || log.and_then(|p| p.metadata().ok())
            .is_some_and(|m| (m.dev(), m.ino()) == (meta.dev(), meta.ino()))
        {
            return Err(io::Error::other("private transcript requires a separate owner-only file"))
        }
    }
    let mut pending = Pending { file, start: meta.len(), committed: false };
    let mut w = io::BufWriter::with_capacity(BUFFER, &pending.file);
    encode(&mut w)?;
    w.flush()?;
    pending.committed = true;
    Ok(())
}

impl Meter {
    pub(super) fn expanded_report(
        &self, cfg: &Config, mode: Mode, flags: [bool; 3], pairs: usize, reason: &str,
        mut space: Option<&mut Space<'_>>,
    ) -> (u64, Option<&'static str>) {
        let status = if enabled(cfg) && cfg.mode == mode && self.cap.is_none() {
            Some(self.record(cfg, flags, pairs, reason, space.as_deref_mut()))
        } else {
            None
        };
        (space.map_or(0, |s| s.peak()), status)
    }

    fn record(
        &self, cfg: &Config, [plus, inverse, known]: [bool; 3], pairs: usize, reason: &str,
        space: Option<&mut Space<'_>>,
    ) -> &'static str {
        if reason != "eligible" { return "declined" }
        let Some(tape) = &self.trace else { return self.trace_limit.unwrap_or("omitted") };
        if tape.events.len() as u64 != self.events || tape.decisions.len() != pairs {
            return "incomplete"
        }
        let (Some(path), Some(space)) = (&cfg.trace, space) else { return "incomplete" };
        let mut result = Ok(());
        // No second copy of the tape. Its vectors remain charged throughout
        // serialization. A final scratch refusal cannot invalidate the answer.
        let charged = space.scratch(|s| {
            s.check();
            s.input(BUFFER as u64)?;
            result = publish(path, cfg.log.as_deref(), |w| {
                tape.encode(w, cfg.mode.name(), plus, inverse, known, None, |i| {
                    if i.is_multiple_of(256) { s.check() }
                })?;
                s.check();
                Ok(())
            });
            Some(())
        });
        if charged.is_none() { return "omitted" }
        match result {
            Ok(()) => "complete",
            Err(e) => {
                eprintln!("TL_CRJ_TRACE write failed: {e}");
                "write_error"
            }
        }
    }
}

#[cfg(test)]
#[test]
fn failed_or_cancelled_append_restores_the_previous_record() {
    use crate::Interrupt;
    let files = super::tape_tests::Files::new();
    let path = files.0.join("trace");
    publish(&path, None, |w| w.write_all(b"first\n")).unwrap();
    let fail = publish(&path, None, |w| {
        w.write_all(&[b'x'; BUFFER + 1])?;
        Err(io::Error::other("injected after a buffer flush"))
    });
    assert!(fail.is_err());
    assert_eq!(std::fs::read(&path).unwrap(), b"first\n");
    let stop = Interrupt::new();
    let cancelled = std::panic::catch_unwind(|| {
        publish(&path, None, |w| {
            w.write_all(&[b'y'; BUFFER + 1])?;
            stop.cancel();
            stop.check();
            Ok(())
        })
    });
    assert!(cancelled.unwrap_err().is::<crate::limits::Interrupted>());
    publish(&path, None, |w| w.write_all(b"third\n")).unwrap();
    assert_eq!(std::fs::read(path).unwrap(), b"first\nthird\n");
}
