//! Publish complete binary files only. A link never replaces existing data.
use super::{Result, ensure, invalid};
use std::{
    fs::{self, File},
    io::{BufWriter, Write},
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
};

struct Stage(PathBuf);
impl Drop for Stage {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}
fn staged(target: &Path) -> Result<(Stage, File)> {
    static SERIAL: AtomicU64 = AtomicU64::new(0);
    ensure(target.file_name().is_some(), "invalid output name")?;
    let id = SERIAL.fetch_add(1, Ordering::Relaxed);
    let temp = target.with_file_name(format!(".rect-{}-{id}.tmp", std::process::id()));
    ensure(temp != target, "reserved stage path")?;
    let file = File::create_new(&temp)?;
    Ok((Stage(temp), file))
}
fn publish<T>(
    path: &str,
    sync: bool,
    write: impl FnOnce(&mut BufWriter<File>) -> Result<T>,
) -> Result<T> {
    let target = Path::new(path);
    if target.try_exists()? {
        return Err(invalid("output file already exists"));
    }
    let (stage, file) = staged(target)?;
    let mut writer = BufWriter::with_capacity(1 << 20, file);
    let result = write(&mut writer)?;
    writer.flush()?;
    if sync {
        writer.get_ref().sync_all()?
    }
    drop(writer);
    fs::hard_link(&stage.0, target)?;
    Ok(result)
}
pub fn commit<T>(path: &str, write: impl FnOnce(&mut BufWriter<File>) -> Result<T>) -> Result<T> {
    publish(path, false, write)
}
pub fn image(path: &str, bytes: &[u8]) -> Result<()> {
    publish(path, true, |out| out.write_all(bytes))
}

#[test]
fn complete_or_absent() {
    let dir = std::env::temp_dir().join(format!("rect-test-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let path = dir.join("answer");
    let f = path.to_str().unwrap();
    assert!(
        commit(f, |w| {
            w.write_all(b"partial")?;
            Err::<(), _>(invalid("no answer"))
        })
        .is_err()
    );
    assert_eq!(fs::read_dir(&dir).unwrap().count(), 0);
    commit(f, |w| w.write_all(b"abc")).unwrap();
    assert!(image(f, b"d").is_err());
    assert_eq!(fs::read(&path).unwrap(), b"abc");
    assert_eq!(fs::read_dir(&dir).unwrap().count(), 1);
    fs::remove_file(path).unwrap();
    fs::remove_dir(dir).unwrap();
}
