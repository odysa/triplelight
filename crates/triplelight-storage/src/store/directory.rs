//! Admission to a mutable store directory. Check for a bare snapshot
//! before creating anything, then hold the same lock inode for the
//! lifetime of the handle. Opening a reader never creates files.

use std::{
    fs::{self, File, OpenOptions, TryLockError},
    io::{self, Error, ErrorKind},
    path::Path,
    time::{Duration, Instant},
};

pub(super) fn writer(dir: &Path) -> io::Result<File> {
    if !dir.join("CURRENT").try_exists()? {
        // Treat these names as format markers even in builds without
        // the corresponding reader. Otherwise recovery would initialize
        // base-0 here and make the directory look like an empty database.
        if dir.join("MANIFEST").is_file() {
            return Err(Error::new(
                ErrorKind::InvalidInput,
                format!(
                    "{} is a base directory (as written by build-disk), not a store; query it directly, or create a store with --init",
                    dir.display()
                ),
            ));
        }
        if dir.join("graph.seg").is_file() && dir.join("dictionary.unified").is_file() {
            return Err(Error::new(
                ErrorKind::InvalidInput,
                format!(
                    "{} contains a read-only incidence image and cannot be initialized as a store",
                    dir.display()
                ),
            ));
        }
    }
    fs::create_dir_all(dir)?;
    let file = OpenOptions::new()
        .read(true)
        .write(true)
        .create(true)
        .truncate(false)
        .open(dir.join("LOCK"))?;
    acquire(file, File::try_lock, "database directory is already open")
}

pub(super) fn reader(dir: &Path) -> io::Result<File> {
    if !dir.join("CURRENT").is_file() {
        return Err(Error::new(
            ErrorKind::NotFound,
            format!("{} is not a store (no CURRENT)", dir.display()),
        ));
    }
    let file = File::open(dir.join("LOCK")).map_err(|e| {
        if e.kind() == ErrorKind::NotFound {
            Error::new(e.kind(), format!("{} has no LOCK file: a writer must open this store once before readers can (a read-only open never creates files)", dir.display()))
        } else {
            e
        }
    })?;
    acquire(
        file,
        File::try_lock_shared,
        "database directory is open for writing",
    )
}

// A child spawned by another thread can briefly inherit the descriptor
// until exec closes it. Both readers and writers retry with the same
// bounded backoff. A live conflicting handle still yields WouldBlock.
fn acquire(
    file: File,
    attempt: fn(&File) -> Result<(), TryLockError>,
    busy: &'static str,
) -> io::Result<File> {
    let start = Instant::now();
    let mut pause = Duration::from_millis(1);
    loop {
        match attempt(&file) {
            Ok(()) => return Ok(file),
            Err(TryLockError::Error(e)) => return Err(e),
            Err(TryLockError::WouldBlock) if start.elapsed() < Duration::from_millis(250) => {
                std::thread::sleep(pause);
                pause = (pause * 2).min(Duration::from_millis(32));
            }
            Err(TryLockError::WouldBlock) => return Err(Error::new(ErrorKind::WouldBlock, busy)),
        }
    }
}
