//! File policy for reachability diagnostics. Public frontier and join
//! counters use one append per line. A private graph record instead
//! requires exclusive access, disjoint files and rollback on failure.
use std::{
    fs::{File, OpenOptions},
    io::{self, Write},
    path::Path,
};

fn append(path: &Path) -> io::Result<File> {
    let mut options = OpenOptions::new();
    options.create(true).append(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.mode(0o600);
    }
    options.open(path)
}

/// Callers finish encoding before they open the public destination.
pub(in super::super) fn aggregate(label: &str, path: &Path, line: &str) {
    if let Err(e) = append(path).and_then(|mut f| f.write_all(line.as_bytes())) {
        let _ = writeln!(io::stderr().lock(), "{label} write failed: {e}");
    }
}

pub(in super::super) const BUFFER: usize = 8192;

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
        if !self.committed
            && let Err(e) = self.file.set_len(self.start)
        {
            let _ = writeln!(io::stderr().lock(), "TL_CRJ_TRACE rollback failed: {e}");
        }
    }
}

pub(in super::super) fn publish(
    path: &Path,
    reserved: [Option<&Path>; 2],
    encode: impl FnOnce(&mut io::BufWriter<&File>) -> io::Result<()>,
) -> io::Result<()> {
    // Check every public destination plus the other private channel.
    // Resolve names only for an explicitly requested tape. A name match
    // also covers files that have not been created yet.
    let other = [
        "TL_CRJ_FACTOR_LOG",
        "TL_CRJ_SUPPORT_LOG",
        "TL_CRJ_BRIDGE_LOG",
        "TL_CRJ_DOMAIN_LOG",
        "TL_CRJ_CLOSED_LOG",
        "TL_CRJ_OPEN_LOG",
        "TL_FACTOR_PATH_LOG",
        "TL_MEMORY_LOG",
        "TL_REPR_LOG",
    ]
    .map(std::env::var_os);
    let protected = || {
        reserved
            .into_iter()
            .flatten()
            .chain(other.iter().filter_map(|p| p.as_deref().map(Path::new)))
    };
    if protected().any(|p| p == path) {
        return Err(io::Error::other(
            "private transcript requires a distinct destination",
        ));
    }
    match path.symlink_metadata() {
        Ok(m) if !m.is_file() => {
            return Err(io::Error::other(
                "private transcript requires a regular file",
            ));
        }
        Err(e) if e.kind() != io::ErrorKind::NotFound => return Err(e),
        _ => {}
    }
    let file = append(path)?;
    file.try_lock().map_err(|e| match e {
        std::fs::TryLockError::Error(e) => e,
        std::fs::TryLockError::WouldBlock => io::Error::other("private transcript is busy"),
    })?;
    let meta = file.metadata()?;
    if !meta.is_file() {
        return Err(io::Error::other(
            "private transcript requires a regular file",
        ));
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        if meta.mode() & 0o077 != 0 || meta.nlink() != 1 {
            return Err(io::Error::other(
                "private transcript requires a separate owner-only file",
            ));
        }
        for p in protected() {
            match p.metadata() {
                Ok(m) if (m.dev(), m.ino()) == (meta.dev(), meta.ino()) => {
                    return Err(io::Error::other(
                        "private transcript aliases another stream",
                    ));
                }
                Err(e) if e.kind() != io::ErrorKind::NotFound => return Err(e),
                _ => {}
            }
        }
    }
    let mut pending = Pending {
        file,
        start: meta.len(),
        committed: false,
    };
    let mut w = io::BufWriter::with_capacity(BUFFER, &pending.file);
    encode(&mut w)?;
    w.flush()?;
    pending.committed = true;
    Ok(())
}

#[cfg(test)]
#[test]
fn failed_or_cancelled_append_restores_the_previous_record() {
    use crate::Interrupt;
    let path = std::env::temp_dir().join(format!("tl-append-{}-rollback", std::process::id()));
    File::create_new(&path).unwrap();
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o600)).unwrap();
    }
    publish(&path, [None, None], |w| w.write_all(b"first\n")).unwrap();
    let fail = publish(&path, [None, None], |w| {
        w.write_all(&[b'x'; BUFFER + 1])?;
        Err(io::Error::other("injected after a buffer flush"))
    });
    assert!(fail.is_err());
    assert_eq!(std::fs::read(&path).unwrap(), b"first\n");
    let stop = Interrupt::new();
    let cancelled = std::panic::catch_unwind(|| {
        publish(&path, [None, None], |w| {
            w.write_all(&[b'y'; BUFFER + 1])?;
            stop.cancel();
            stop.check();
            Ok(())
        })
    });
    assert!(cancelled.unwrap_err().is::<crate::limits::Interrupted>());
    publish(&path, [None, None], |w| w.write_all(b"third\n")).unwrap();
    assert_eq!(std::fs::read(&path).unwrap(), b"first\nthird\n");
    std::fs::remove_file(path).unwrap();
}
