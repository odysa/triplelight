use super::*;

/// A child process spawned while a database closes holds a copy of its LOCK descriptor until it execs. Model
/// that copy with a clone of the same open file description, released shortly after close: reopening must wait
/// for it instead of reporting the closed database as still open.
#[test]
fn reopen_waits_out_a_briefly_inherited_lock_descriptor() {
    let dir = std::env::temp_dir().join(format!("rdf-inherited-lock-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    let store = Store::open(&dir, None, 1).unwrap();
    let inherited = store._directory_lock.try_clone().unwrap();
    drop(store);
    let releaser = std::thread::spawn(move || {
        std::thread::sleep(std::time::Duration::from_millis(20));
        drop(inherited);
    });
    let reopened = Store::open(&dir, None, 1).expect("reopen after the inherited descriptor closes");
    releaser.join().unwrap();
    // A database that really is open still reports WouldBlock after the bounded wait.
    let err = Store::open(&dir, None, 1).err().expect("second open of an open directory");
    assert_eq!(err.kind(), std::io::ErrorKind::WouldBlock);
    drop(reopened);
    std::fs::remove_dir_all(dir).unwrap();
}
