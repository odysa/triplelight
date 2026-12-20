//! In-memory per-frame ablations over a deterministic, stratified sample
//! from an existing RDFIDX05 store. Run the ignored test in release mode.

use super::{BLOCK_ROWS, DiskIndex, Format, Packing, Policy};
use crate::block_codec;
use std::{fs::File, hint::black_box, io::Read, path::PathBuf, time::Instant};

#[test]
#[ignore]
fn adaptive_frame_ablation() {
    let dir = PathBuf::from(std::env::var_os("TL_FRAME_DIR").expect("set TL_FRAME_DIR"));
    let variants = [
        ("v5", None),
        ("gap", Some(Policy::Gap)),
        ("dict", Some(Policy::Dictionary)),
        ("all", Some(Policy::All)),
    ];
    eprintln!(
        "order,variant,round,frames,rows,index_bytes,gap_lanes,dict_lanes,encode_ns,decode_ns"
    );
    for order in ["spo", "osp", "pos", "pso"] {
        let path = dir.join(order);
        let mut header = [0; 8];
        File::open(&path).unwrap().read_exact(&mut header).unwrap();
        assert_eq!(&header, super::MAGIC_V5);
        let index = DiskIndex::<3>::open(path).unwrap();
        let full = index.len() / BLOCK_ROWS;
        let n = full.min(1024);
        assert!(n > 0);
        let mut seed = 44_u64;
        let mut sample = Vec::new();
        for i in 0..n {
            seed ^= seed << 13;
            seed ^= seed >> 7;
            seed ^= seed << 17;
            let start = i * full / n;
            let end = (i + 1) * full / n;
            let id = start + seed % (end - start);
            let rows = index.read_block(id).unwrap();
            let encoded = block_codec::encode(&rows, true, Packing::Fast).unwrap();
            sample.push((rows, encoded.len()));
        }
        drop(index);

        // Rotate the four variants through every slot twice. Verify each
        // answer before timing. Exclude data access, checksums and sorting.
        for round in 0..8 {
            for slot in 0..variants.len() {
                let (name, mode) = variants[(slot + round) % variants.len()];
                let codec = if mode.is_none() {
                    Format::Rotated(Packing::Fast)
                } else {
                    Format::Adaptive
                };
                let encode = |rows: &[_]| match mode {
                    Some(policy) => policy.encode(rows).unwrap(),
                    None => block_codec::encode(rows, true, Packing::Fast).unwrap(),
                };
                let mut out = Vec::new();
                let mut size = 0;
                let mut gaps = 0;
                let mut dicts = 0;
                let mut frames = Vec::new();
                for (rows, bound) in &sample {
                    let frame = encode(rows);
                    codec.decode_into(&frame, rows.len(), &mut out).unwrap();
                    assert_eq!(&out, rows);
                    assert!(frame.len() <= *bound);
                    size += 36 + frame.len();
                    for flag in &frame[24..27] {
                        gaps += usize::from((65..=127).contains(flag));
                        dicts += usize::from(*flag == 193);
                    }
                    frames.push(frame);
                }
                let start = Instant::now();
                for (rows, _) in &sample {
                    black_box(encode(black_box(rows)));
                }
                let enc = start.elapsed().as_nanos();
                let start = Instant::now();
                for frame in &frames {
                    codec
                        .decode_into(black_box(frame), BLOCK_ROWS as usize, &mut out)
                        .unwrap();
                    black_box(&out);
                }
                let dec = start.elapsed().as_nanos();
                eprintln!(
                    "{order},{name},{round},{n},{},{size},{gaps},{dicts},{enc},{dec}",
                    n * BLOCK_ROWS
                );
            }
        }
    }
}
