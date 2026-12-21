//! Isolated POS experiment. Keep the initial order identical for scalar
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
    let traced = disk_index::cache_trace_enabled();
    if traced {
        eprintln!("probe_begin repeat={repeat}");
    }
    let before = traced.then(disk_index::cache_trace_snapshot);
    let start = (!traced).then(std::time::Instant::now);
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
    let output = digest.finalize();
    let elapsed = start.map(|t| t.elapsed().as_nanos());
    let data = if let Some(before) = before {
        let after = disk_index::cache_trace_snapshot();
        for i in 0..after.len() {
            if i != 3 {
                assert_eq!(before[i], after[i], "unexpected activity outside POS");
            }
        }
        let delta: [u64; 5] =
            std::array::from_fn(|j| after[3][j].checked_sub(before[3][j]).unwrap());
        let [hits, misses, reads, bytes, evictions] = delta;
        format!("hits={hits} misses={misses} reads={reads} bytes={bytes} evictions={evictions}")
    } else {
        format!("ns={}", elapsed.unwrap())
    };
    let packed = u8::from(direct.is_some());
    let mut hash = String::with_capacity(64);
    for byte in output {
        write!(hash, "{byte:02x}").unwrap();
    }
    println!(
        "sample repeat={repeat} packed={packed} count={total} digest={hash} seeks={seeks} probes={probes} {data}"
    );
}

fn resolve(snapshot: &DiskSnapshot, names: &str) -> Vec<Key> {
    let term = |name: &str| {
        let iri = NamedNode::new(format!("urn:{name}")).unwrap();
        snapshot.lookup(&Term::from(iri)).unwrap().unwrap()
    };
    let tag = term("tag");
    let keys = names
        .split(',')
        .map(|name| (Perm::Pos, [term(name), tag]))
        .collect::<Vec<_>>();
    assert!((2..=3).contains(&keys.len()));
    keys
}

fn main() {
    let args = std::env::args().collect::<Vec<_>>();
    let [_, root, cache, policy, names @ ..] = args.as_slice() else {
        panic!("expected STORE CACHE_MIB POLICY NAME NAME [NAME]");
    };
    assert_eq!(policy, &std::env::var("TL_PACKED_OVERLAP").unwrap());
    let traced = disk_index::cache_trace_enabled();
    assert_eq!(traced, std::env::var_os("TL_PACKED_TRACE").is_some());
    disk_index::set_cache_budget_mb(cache.parse().unwrap()).unwrap();
    if let [stage, cases @ ..] = names
        && matches!(stage.as_str(), "--first" | "--four")
    {
        assert!(!cases.is_empty());
        for pair in cases {
            let (a, b) = pair.split_once('/').unwrap();
            let snapshot = DiskSnapshot::open(root).unwrap();
            let sides = [resolve(&snapshot, a), resolve(&snapshot, b)];
            for phase in 0..if stage == "--first" { 1 } else { 4 } {
                measure(
                    &snapshot,
                    &sides[phase % 2],
                    policy == "cursor",
                    phase as u8,
                );
            }
        }
    } else {
        // The original two-call diagnostic accepts one name per argument.
        assert!(traced);
        let snapshot = DiskSnapshot::open(root).unwrap();
        let keys = resolve(&snapshot, &names.join(","));
        for repeat in [0, 1] {
            measure(&snapshot, &keys, policy == "cursor", repeat);
        }
    }
}
