//! Staging helper. Recreate only the synthetic input needed by the historical worker.
use std::{env, fs, io, path::PathBuf};
use triplelight::storage::{DiskSnapshot, build_disk_snapshot_with_workers};

fn main() -> io::Result<()> {
    let [_, root]: [std::ffi::OsString; 2] = env::args_os()
        .collect::<Vec<_>>()
        .try_into()
        .map_err(|_| io::Error::other("expected one fixture directory"))?;
    let root = PathBuf::from(root);
    let v5 = root.join("v5");
    let input = root.join("input.nt");
    let target = root.join("seg/dictionary.unified");
    if v5.try_exists()? || target.try_exists()? {
        return Err(io::Error::other("fixture already exists"));
    }
    build_disk_snapshot_with_workers(&v5, Some(&input), 1)?;
    DiskSnapshot::open(&v5)?.verify()?;
    fs::copy(v5.join("dictionary.unified"), target)?;
    Ok(())
}
