//! Isolated POS experiment. Keep the target order identical for scalar
//! fallback and direct masks. Consume each sorted ID into a streaming digest.
use sha2::{Digest, Sha256};
use std::fmt::Write;
use triplelight_core::model::{Perm, TermId};
use triplelight_rdf::{NamedNode, Term};
use triplelight_storage::{Dictionary, DiskSnapshot, Snapshot, disk_index};

type Key = (Perm, [TermId; 2]);

fn scalar(snapshot: &DiskSnapshot, keys: &[Key], visit: &mut dyn FnMut(TermId)) -> (usize, usize) {
    let (&(order, source), rest) = keys.split_first().unwrap();
    let mut seeks = 0;
    let mut probes = 0;
    let mut next = TermId(0);
    loop {
        seeks += 1;
        let Some(id) = snapshot.seek(order, &source, next).unwrap() else {
            break;
        };
        assert!(id >= next);
        if rest.iter().all(|&(perm, [a, b])| {
            probes += 1;
            let n = snapshot.count(perm, &[a, b, id]).unwrap();
            assert!(n <= 1);
            n == 1
        }) {
            visit(id);
        }
        let Some(value) = id.0.checked_add(1) else {
            break;
        };
        next = TermId(value);
    }
    (seeks, probes)
}

fn measure(snapshot: &DiskSnapshot, keys: &[Key], cursor: bool, repeat: u8) {
    let mut digest = Sha256::new();
    let mut previous = None;
    let mut total = 0;
    let mut visit = |id: TermId| {
        assert!(previous.is_none_or(|last| last < id));
        previous = Some(id);
        total += 1;
        digest.update(id.0.to_le_bytes());
    };
    eprintln!("probe_begin repeat={repeat}");
    let before = disk_index::cache_trace_snapshot();
    // Every arm pays for exact prefix discovery. All submitted cases
    // are sorted by cardinality with one stable order for equal counts.
    let mut last = 0;
    for &(perm, key) in keys {
        let size = snapshot.count(perm, &key).unwrap();
        assert!(size > 0 && size >= last);
        last = size;
    }
    let direct = if cursor {
        None
    } else {
        snapshot
            .intersect_tails(keys, &|| {}, Some(&mut visit))
            .unwrap()
    };
    let (seeks, probes) = match direct {
        Some(actual) => {
            assert_eq!(actual, total);
            (0, 0)
        }
        None => {
            // A refusal can never occur after publishing a root.
            let mut observed = 0;
            let work = scalar(snapshot, keys, &mut |id| {
                visit(id);
                observed += 1;
            });
            assert_eq!(observed, total);
            work
        }
    };
    let after = disk_index::cache_trace_snapshot();
    for i in 0..after.len() {
        if i != 3 {
            assert_eq!(before[i], after[i], "unexpected activity outside POS");
        }
    }
    let counter: [u64; 5] = std::array::from_fn(|j| after[3][j].checked_sub(before[3][j]).unwrap());
    let [hits, misses, reads, bytes, evictions] = counter;
    let packed = u8::from(direct.is_some());
    let mut hash = String::with_capacity(64);
    for byte in digest.finalize() {
        write!(hash, "{byte:02x}").unwrap();
    }
    println!(
        "sample repeat={repeat} packed={packed} count={total} digest={hash} seeks={seeks} probes={probes} hits={hits} misses={misses} reads={reads} bytes={bytes} evictions={evictions}"
    );
}

fn main() {
    let args = std::env::args().collect::<Vec<_>>();
    let [_, root, cache, policy, names @ ..] = args.as_slice() else {
        panic!("expected STORE CACHE_MIB POLICY NAME NAME [NAME]");
    };
    assert!((2..=3).contains(&names.len()));
    assert_eq!(policy, &std::env::var("TL_PACKED_OVERLAP").unwrap());
    assert!(disk_index::cache_trace_enabled());
    disk_index::set_cache_budget_mb(cache.parse().unwrap()).unwrap();
    let snapshot = DiskSnapshot::open(root).unwrap();
    let term = |name: &str| {
        let iri = NamedNode::new(format!("urn:{name}")).unwrap();
        snapshot.lookup(&Term::from(iri)).unwrap().unwrap()
    };
    let tag = term("tag");
    let keys = names
        .iter()
        .map(|name| (Perm::Pos, [term(name), tag]))
        .collect::<Vec<_>>();
    for repeat in [0, 1] {
        measure(&snapshot, &keys, policy == "cursor", repeat);
    }
}
