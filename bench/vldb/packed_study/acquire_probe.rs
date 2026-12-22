//! Paired native V5 opening and replay. Included only in a private staged test worker.
mod faults;
mod io_path;
mod scan;

use super::{DiskIndex, TermId, block_codec};
use crate::disk_index::{IndexVersion, write_index_format};
use io_path::Mode;
use scan::{Lease, ResultRow};
use sha2::{Digest, Sha256};
use std::{
    fmt::Write,
    fs::{self, File},
    ops::Range,
    sync::atomic::{AtomicUsize, Ordering},
};

fn hex(data: &[u8]) -> String {
    let mut result = String::with_capacity(2 * data.len());
    for x in data {
        write!(result, "{x:02x}").unwrap();
    }
    result
}

const ROWS: u64 = 256 * 256 + 97;
const FRAMES: usize = 257;

fn id(ordinal: u64) -> u64 {
    let i = ordinal / 256;
    1 + (i << 33) + ((ordinal % 256) << ((17 * i) % 25))
}

fn fixture() -> (DiskIndex, File, String) {
    static NEXT: AtomicUsize = AtomicUsize::new(0);
    let key = NEXT.fetch_add(1, Ordering::Relaxed);
    let path = std::env::temp_dir().join(format!("tl-acquire-{}-{key}", std::process::id()));
    let mut file = File::options()
        .read(true)
        .write(true)
        .create_new(true)
        .open(&path)
        .unwrap();
    let rows = (0..ROWS).map(|i| Ok([TermId(1), TermId(2), TermId(id(i))]));
    let v5 = IndexVersion::V5(block_codec::Packing::Standard);
    write_index_format(&mut file, ROWS, rows, v5).unwrap();
    let index = DiskIndex::<3>::open(&path).unwrap();
    let data = fs::read(&path).unwrap();
    fs::remove_file(&path).unwrap();
    assert_eq!(index.blocks.len(), FRAMES);
    (index, file, hex(&Sha256::digest(&data)))
}

fn phases(d: Range<usize>, k: Range<usize>) -> [Range<usize>; 6] {
    let cut = d.len() / 4;
    let distant = if k.start >= 7 { 0..7 } else { 250..257 };
    [
        d.clone(),
        d.clone(),
        d.start + cut..d.end - cut,
        distant,
        k.clone(),
        k.start.saturating_sub(1)..(k.end + 1).min(FRAMES),
    ]
}

fn write_receipt(case: &str, cap: usize, arm: &str, phase: usize, row: ResultRow) {
    let digest = row.digest();
    let ResultRow {
        meter,
        words,
        plain,
        rows,
        matched,
        slot,
        reused,
        scratch,
        ..
    } = row;
    let io_path::Meter {
        groups,
        scalar,
        vector,
        descriptors,
        requested,
        transferred,
        into_slot,
        copied,
        shorts,
        interrupts,
        fallback,
    } = meter;
    eprintln!(
        "acquire case={case} cap={cap} arm={arm} phase={phase} digest={digest} rows={rows} matched={matched} words={words} plain={plain} slot={slot} reused={reused} scratch={scratch} groups={groups} scalar={scalar} vector={vector} descriptors={descriptors} requested={requested} transferred={transferred} into_slot={into_slot} copied={copied} shorts={shorts} interrupts={interrupts} fallback={fallback}"
    );
}

#[test]
#[ignore = "registered serial synthetic transfer"]
fn registered_acquisitions() {
    let (index, _owner, sha) = fixture();
    let width = size_of::<std::io::IoSliceMut<'_>>();
    let lengths = index
        .blocks
        .iter()
        .map(|b| b.length.to_string())
        .collect::<Vec<_>>()
        .join(",");
    eprintln!(
        "acquire_index rows={ROWS} frames={FRAMES} iovec={width} sha={sha} lengths={lengths}"
    );
    for (case, demand, keep) in [
        ("owner", 13..79, 13..79),
        ("first", 0..257, 0..1),
        ("prefix", 0..257, 0..103),
        ("center", 0..257, 89..131),
        ("straddle", 0..257, 58..207),
        ("last", 0..257, 256..257),
        ("suffix", 0..257, 154..257),
        ("offset", 33..199, 37..188),
    ] {
        let queries = phases(demand.clone(), keep.clone());
        for cap in [6171, 8192, 32768, 65536, 131072, 262144] {
            for (arm, mode) in [
                ("off", Mode::Copy),
                ("copy", Mode::Copy),
                ("split", Mode::Split),
                ("vector", Mode::Vector),
            ] {
                let extent = (arm != "off").then(|| keep.clone());
                let (slot, initial) =
                    Lease::acquire(&index, cap, demand.clone(), extent, mode, || Ok(())).unwrap();
                write_receipt(case, cap, arm, 0, initial);
                for (phase, q) in queries.iter().enumerate().skip(1) {
                    write_receipt(
                        case,
                        cap,
                        arm,
                        phase,
                        slot.replay(q.clone(), || Ok(())).unwrap(),
                    );
                }
            }
        }
    }
}
