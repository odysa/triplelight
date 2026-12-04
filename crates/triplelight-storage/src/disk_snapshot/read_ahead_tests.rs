//! #187 read-ahead on a kept-order scan, against demand reads, through the store API.
use super::*;
use triplelight_rdf::{NamedNode, Triple};
use std::sync::Arc;

#[test]
fn kept_scan_uses_read_ahead_and_positioned_scan_leaves_it_idle() {
    use crate::memory_manager::Pool;
    use std::time::{Duration, Instant};

    let iri = |s: &str| NamedNode::new(format!("http://ex/{s}")).unwrap();
    let triples = (0..10_000)
        .map(|i| Triple::new(iri(&format!("s{i:05}")), iri("p"), iri("o")));
    let source = MemorySnapshot::from_triples(triples);
    let path = std::env::temp_dir().join(format!("rdf-kept-prefetch-{}", std::process::id()));
    DiskSnapshot::create(&path, &source).unwrap();
    let mut demand = DiskSnapshot::open(&path).unwrap();
    demand.read_ahead = false;
    // Its own budget: the process budget is shared with other tests' stores.
    let mut prefetched = DiskSnapshot::open_with_memory(&path, crate::memory_manager::MemoryManager::new(1 << 30)).unwrap();
    prefetched.read_ahead = true;
    let budget = Arc::clone(prefetched.memory());

    let mut positioned = prefetched.scan_from(Perm::Spo, &[], TermId(1));
    assert!(positioned.next().unwrap().is_ok());
    assert_eq!(budget.used(Pool::Pipeline), 0);
    drop(positioned);
    prefetched.index(Perm::Spo).clear_cache().unwrap();

    let mut scan = prefetched.scan(Perm::Spo, &[]);
    assert_eq!(scan.next().unwrap().unwrap().len(), 4096);
    let pipeline = budget.used(Pool::Pipeline);
    let cache = budget.used(Pool::Cache);
    assert!(pipeline > 0 && cache > 0);
    assert_eq!(budget.total(), pipeline + cache + budget.used(Pool::Resident));
    assert!(budget.total() <= budget.limit());
    drop(scan);
    let deadline = Instant::now() + Duration::from_secs(2);
    while budget.used(Pool::Pipeline) != 0 && Instant::now() < deadline {
        std::thread::sleep(Duration::from_millis(1));
    }
    assert_eq!(budget.used(Pool::Pipeline), 0);

    let read = |snapshot: &DiskSnapshot| {
        snapshot.scan(Perm::Spo, &[])
            .map(|batch| batch.unwrap().cols)
            .collect::<Vec<_>>()
    };
    assert_eq!(read(&demand), read(&prefetched));
    assert_eq!(budget.used(Pool::Pipeline), 0);
    fs::remove_dir_all(path).unwrap();
}
