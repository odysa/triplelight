//! Same-directory synchronized no-replace publication inside private staging.
use crate::ensure;
use std::{
    fs::{self, File},
    io::{self, BufWriter, Write},
    path::{Path, PathBuf},
};
struct Stage(PathBuf);
impl Drop for Stage {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}
pub fn synced<T>(
    target: &str,
    lane: u8,
    write: impl FnOnce(&mut BufWriter<File>) -> io::Result<T>,
) -> io::Result<T> {
    let path = Path::new(target);
    ensure(
        path.file_name().is_some() && !path.try_exists()?,
        "invalid or existing target",
    )?;
    let tmp = path.with_file_name(format!(".rect-{}-{lane}.tmp", std::process::id()));
    ensure(tmp != path, "reserved temporary name")?;
    let file = File::create_new(&tmp)?;
    let stage = Stage(tmp);
    let mut stream = BufWriter::with_capacity(1 << 20, file);
    let value = write(&mut stream)?;
    stream.flush()?;
    stream.get_ref().sync_all()?;
    drop(stream);
    fs::hard_link(&stage.0, path)?;
    Ok(value)
}
