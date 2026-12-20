//! Standalone release probe compiled by v5_replay.py against two source trees.
mod block_codec;

mod model {
    // Same tuple representation as triplelight-core/src/model.rs.
    #[derive(Copy, Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
    pub struct TermId(pub u64);
}

use model::TermId;
use std::{
    fs::File,
    hint::black_box,
    io::{BufReader, Read},
    time::Instant,
};

type Row = [TermId; 3];
const ROWS: usize = 256;

fn decode(frame: &[u8], rows: &mut Vec<Row>) {
    #[cfg(legacy)]
    block_codec::decode_into(frame, ROWS, black_box(true), rows).unwrap();
    #[cfg(not(legacy))]
    black_box(block_codec::Format::Rotated(block_codec::Packing::Fast))
        .decode_into(frame, ROWS, rows)
        .unwrap();
}

fn encode(rows: &[Row]) -> Vec<u8> {
    #[cfg(legacy)]
    let bytes = block_codec::encode(rows, black_box(true));
    #[cfg(not(legacy))]
    let bytes = block_codec::encode(rows, black_box(true), black_box(block_codec::Packing::Fast));
    bytes.unwrap()
}

fn take<const N: usize>(source: &mut impl Read) -> [u8; N] {
    let mut buf = [0; N];
    source.read_exact(&mut buf).unwrap();
    buf
}

fn main() {
    let mut input = BufReader::new(File::open(std::env::args_os().nth(1).unwrap()).unwrap());
    let count = u32::from_le_bytes(take(&mut input)) as usize;
    let mut samples = Vec::with_capacity(count);
    let mut decoded = Vec::new();
    let mut bytes = 0;
    let mut capacities = 0;
    let mut peak = 0;
    for _ in 0..count {
        let size = u32::from_le_bytes(take(&mut input)) as usize;
        let mut frame = vec![0; size];
        input.read_exact(&mut frame).unwrap();
        let rows: Vec<Row> = (0..ROWS)
            .map(|_| std::array::from_fn(|_| TermId(u64::from_le_bytes(take(&mut input)))))
            .collect();
        let encoded = encode(&rows);
        assert_eq!(encoded, frame);
        decode(&frame, &mut decoded);
        assert_eq!(decoded, rows);
        bytes += size;
        capacities += encoded.capacity();
        peak = peak.max(encoded.capacity());
        samples.push((rows, frame));
    }
    assert_eq!(input.read(&mut [0]).unwrap(), 0);
    let output_bytes = decoded.capacity() * size_of::<Row>();
    for round in 0..8 {
        let start = Instant::now();
        for (rows, _) in &samples {
            black_box(encode(black_box(rows)));
        }
        let encode_ns = start.elapsed().as_nanos();
        let start = Instant::now();
        for (_, frame) in &samples {
            decode(black_box(frame), &mut decoded);
            black_box(&decoded);
        }
        let decode_ns = start.elapsed().as_nanos();
        println!(
            "{round},{count},{bytes},{capacities},{peak},{output_bytes},{encode_ns},{decode_ns}"
        );
    }
}
