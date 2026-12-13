use super::*;
#[test]
fn direct_commit_waits_for_update_writer() {
    let dir = std::env::temp_dir().join(format!("rdf-writer-lock-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    let store = Arc::new(Store::open(&dir, None, 1).unwrap());
    let guard = store.writer.lock().unwrap();
    let (started_tx, started_rx) = std::sync::mpsc::channel();
    let (done_tx, done_rx) = std::sync::mpsc::channel();
    let thread_store = Arc::clone(&store);
    let worker = std::thread::spawn(move || {
        started_tx.send(()).unwrap();
        let result = thread_store.commit(&[]);
        done_tx.send(result.is_ok()).unwrap();
    });
    started_rx.recv().unwrap();
    assert!(done_rx.recv_timeout(std::time::Duration::from_millis(100)).is_err());
    drop(guard);
    assert!(done_rx.recv_timeout(std::time::Duration::from_secs(10)).unwrap());
    worker.join().unwrap();
    drop(store);
    std::fs::remove_dir_all(dir).unwrap();
}
