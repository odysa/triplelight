//! Benchmark-only child of disk_index::packed::tests in a detached worker tree.
//! Each role owns one immutable native V5 index. The file name assigns a
//! distinct counter slot. No probe code is linked into production builds.
use super::*;
use crate::disk_index::{cache_trace_enabled, cache_trace_snapshot, set_cache_budget_mb};
use sha2::{Digest, Sha256};
use std::{fmt::Write, path::Path};

const OWNER: usize = 589_048;
const ANCHOR: usize = 1 << 20;
const ROLES: [(&str, usize); 3] = [("pos", 3), ("spo", 0), ("pso", 2)];

fn hex(bytes: &[u8]) -> String {
    let mut out = String::with_capacity(2 * bytes.len());
    for b in bytes {
        write!(out, "{b:02x}").unwrap();
    }
    out
}

struct Case {
    name: &'static str,
    n: u64,
    shift: u32,
}

impl Case {
    fn index(&self, root: &Path, lane: usize) -> DiskIndex {
        let path = root.join(ROLES[lane].0);
        let mut file = fs::File::create_new(&path).unwrap();
        let count = self.n * [1, 17, 18][lane];
        let ids = (0..count).map(|i| {
            let scaled = if lane == 0 { 16 * i } else { i };
            let absent = (self.name == "empty" && lane == 1) || (lane == 2 && i % 48 == 16);
            1 + (scaled << self.shift) + u64::from(absent)
        });
        write_index_format(&mut file, count, rows(lane as u64 + 1, ids).map(Ok), V5).unwrap();
        drop(file);
        let index = DiskIndex::open_with_share(&path, 7).unwrap();
        fs::remove_file(path).unwrap();
        assert_eq!(balance(&index), OWNER);
        let payload = index
            .blocks
            .iter()
            .map(|b| u64::from(b.length))
            .sum::<u64>();
        let frames = index.blocks.len();
        let identity = hex(&index.identity());
        let name = self.name;
        eprintln!(
            "budget_file name={name} lane={lane} count={count} frames={frames} payload={payload} identity={identity}"
        );
        index
    }
}

fn pool(index: &DiskIndex) -> &Pool {
    index.packed.as_deref().unwrap()
}

fn balance(index: &DiskIndex) -> usize {
    pool(index).available.load(Ordering::Relaxed)
}

#[derive(Default)]
struct Answer {
    last: u64,
    count: u64,
    hash: Sha256,
}

impl Answer {
    fn push(&mut self, id: TermId) {
        assert!(id.0 > self.last);
        self.hash.update(id.0.to_le_bytes());
        self.last = id.0;
        self.count += 1;
    }

    fn fallback(&mut self, keys: &[(&DiskIndex, Key)]) -> (u64, u64) {
        assert_eq!(self.count, 0, "direct emission before refusal");
        let ((index, source), rest) = keys.split_first().unwrap();
        let mut cursor = index.cursor();
        let mut targets = rest
            .iter()
            .map(|(side, key)| (side.cursor(), *key))
            .collect::<Vec<_>>();
        let (mut seeks, mut probes) = (0, 0);
        let mut next = TermId(0);
        loop {
            seeks += 1;
            let Some(id) = cursor.seek_value(source, next).unwrap() else {
                break;
            };
            assert!(id >= next);
            if targets.iter_mut().all(|(target, [a, b])| {
                probes += 1;
                target.count(&[*a, *b, id]).unwrap() == 1
            }) {
                self.push(id);
            }
            next = TermId(id.0.checked_add(1).unwrap());
        }
        (seeks, probes)
    }
}

struct Meter {
    previous: [[u64; 5]; 9],
    lanes: usize,
}

impl Meter {
    fn close(&mut self, stage: &str) {
        let now = cache_trace_snapshot();
        for (lane, &(_, slot)) in ROLES.iter().take(self.lanes).enumerate() {
            let delta: [u64; 5] = std::array::from_fn(|j| now[slot][j] - self.previous[slot][j]);
            let [hits, misses, reads, bytes, evicted] = delta;
            eprintln!(
                "budget_io stage={stage} lane={lane} hits={hits} misses={misses} reads={reads} bytes={bytes} evicted={evicted}"
            );
        }
        for i in 0..now.len() {
            if !ROLES[..self.lanes].iter().any(|r| r.1 == i) {
                assert_eq!(now[i], self.previous[i]);
            }
        }
        self.previous = now;
    }
}

fn exercise(indexes: &[Option<DiskIndex>], credit: usize, owner: usize) {
    let mut reads = Meter {
        previous: cache_trace_snapshot(),
        lanes: indexes.len(),
    };
    let keys = indexes
        .iter()
        .enumerate()
        .map(|(i, index)| {
            let index = index.as_ref().unwrap();
            let prefix = key(i as u64 + 1);
            assert_eq!(index.range(&prefix).unwrap(), 0..index.len());
            (index, prefix)
        })
        .collect::<Vec<_>>();
    reads.close("discovery");
    let (active, peers) = (Cell::new(0), Cell::new(0));
    let check = || {
        let own = credit - balance(keys[owner].0);
        let other = keys
            .iter()
            .enumerate()
            .filter(|(i, _)| *i != owner)
            .map(|(_, (index, _))| OWNER - balance(index))
            .sum::<usize>();
        active.set(active.get().max(own));
        peers.set(peers.get().max(other));
    };
    let mut output = Answer::default();
    let direct = if std::env::var_os("TL_BUDGET_CURSOR").is_some() {
        None
    } else {
        let mut visit = |id| {
            check();
            output.push(id);
        };
        let lenders = scratch::lenders(indexes);
        if keys.len() == 2 {
            filter::pair(
                lenders,
                filter::Mode::Fence,
                [keys[0], keys[1]],
                &check,
                &mut Some(&mut visit),
            )
        } else {
            filter::many(
                lenders,
                filter::Multi::Window,
                &keys,
                &check,
                &mut Some(&mut visit),
            )
        }
        .unwrap()
    };
    reads.close("direct");
    for (i, (index, _)) in keys.iter().enumerate() {
        assert_eq!(balance(index), if i == owner { credit } else { OWNER });
    }
    let (seeks, probes) = if let Some(n) = direct {
        assert_eq!(n, output.count);
        (0, 0)
    } else {
        output.fallback(&keys)
    };
    reads.close("fallback");
    let packed = u8::from(direct.is_some());
    let (local, borrowed) = (active.get(), peers.get());
    let count = output.count;
    let digest = hex(&output.hash.finalize());
    eprintln!(
        "budget_reply packed={packed} count={count} digest={digest} local={local} borrowed={borrowed} seeks={seeks} probes={probes}"
    );
}

#[test]
fn measure() {
    let root = std::env::var_os("TL_BUDGET_FOLDER").unwrap();
    set_cache_budget_mb(64).unwrap();
    assert_eq!(size_of::<usize>(), 8);
    assert!(cache_trace_enabled());
    for (name, n, shift) in [
        ("one", 1024, 19),
        ("short", 4096, 19),
        ("thin", 16640, 0),
        ("wide", 65536, 19),
        ("three", 32768, 17),
        ("empty", 16640, 4),
    ] {
        let case = Case { name, n, shift };
        let lanes = if name == "three" { 3 } else { 2 };
        let owner = usize::from(lanes == 2);
        let mut indexes = (0..lanes)
            .map(|lane| Some(case.index(Path::new(&root), lane)))
            .collect::<Vec<_>>();
        for pressure in [
            None,
            Some(0),
            Some(32),
            Some(64),
            Some(128),
            Some(192),
            Some(256),
        ] {
            for index in indexes.iter().flatten() {
                index.clear_cache().unwrap();
            }
            let index = indexes[owner].as_mut().unwrap();
            let held = pressure.map(|k| k << 10).unwrap_or(0);
            let anchor = pressure.is_none();
            let initial = if anchor { ANCHOR } else { OWNER };
            let original = anchor.then(|| {
                index
                    .packed
                    .replace(Box::new(Pool::new(Mode::Stream, Shape::Adaptive, ANCHOR)))
                    .unwrap()
            });
            let debit = (held > 0).then(|| {
                pool(index)
                    .reserve(held, Reservation::Scratch)
                    .unwrap()
                    .unwrap()
            });
            let credit = initial - held;
            for repeat in 0..2 {
                eprintln!("budget_begin name={name} credit={credit} held={held} repeat={repeat}");
                exercise(&indexes, credit, owner);
            }
            drop(debit);
            let index = indexes[owner].as_mut().unwrap();
            assert_eq!(balance(index), initial);
            if let Some(pool) = original {
                index.packed = Some(pool);
            }
        }
    }
}
