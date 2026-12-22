use super::super::Column;
use super::*;
use crate::contract::Index;
use crate::radical::{Cover, CycleCheck, Relation, Routing, Shape, SpanIndex, Validation};

/// Simulate a short-read transport. Every successful call follows an
/// interruption. A terminal error, if requested, occurs at the EOF check.
struct Chunks<'a> {
    bytes: &'a [u8],
    limit: usize,
    interrupted: bool,
    terminal_error: bool,
}

impl<'a> Chunks<'a> {
    fn new(bytes: &'a [u8], limit: usize) -> Self {
        Self {
            bytes,
            limit,
            interrupted: true,
            terminal_error: false,
        }
    }
}

impl Read for Chunks<'_> {
    fn read(&mut self, bytes: &mut [u8]) -> io::Result<usize> {
        self.interrupted = !self.interrupted;
        if !self.interrupted {
            return Err(io::ErrorKind::Interrupted.into());
        }
        if self.terminal_error && self.bytes.is_empty() {
            return Err(io::ErrorKind::BrokenPipe.into());
        }
        let n = bytes.len().min(self.limit);
        self.bytes.read(&mut bytes[..n])
    }
}

fn image(db: &Relation) -> Vec<u8> {
    let mut bytes = Vec::new();
    db.write(&mut bytes).unwrap();
    bytes
}

fn check(db: Relation) {
    let bytes = image(&db);
    for policy in [
        Validation::Original,
        Validation::Heads,
        Validation::Ready,
        Validation::Smaller,
    ] {
        let (_, reference) = Relation::open_checked(&bytes, policy).unwrap();
        let mut input = Chunks::new(&bytes, 3);
        let (loaded, receipt) =
            Relation::open_reader(&mut input, bytes.len() as u64, policy).unwrap();
        assert!(input.bytes.is_empty());
        assert_eq!(reference, receipt);
        assert_eq!(image(&loaded), bytes);
        let mut input = Chunks::new(&bytes, 7);
        let (walked, report) =
            Relation::open_reader_with(&mut input, bytes.len() as u64, policy, CycleCheck::Walk)
                .unwrap();
        assert_eq!(image(&walked), bytes);
        assert_eq!(report.method, receipt.method);
        assert_eq!(report.workspace, receipt.workspace);
        assert_eq!(report.incidence_bytes, receipt.incidence_bytes);
        assert_eq!(report.owner_checks, receipt.owner_checks);
        #[cfg(feature = "footprint")]
        assert_eq!(report.check_bytes, receipt.check_bytes);
        match (report.samples, receipt.samples) {
            (Some(w), Some(b)) => {
                assert_eq!(
                    (w.method, b.method),
                    (CycleCheck::Walk, CycleCheck::Rebuild)
                );
                assert_eq!((w.count, w.packed_bytes), (b.count, b.packed_bytes));
                assert!(w.workspace <= b.workspace);
            }
            (None, None) => {}
            _ => panic!("sample eligibility changed"),
        }
    }
}

#[test]
fn all_routings_including_folded_and_nontrivial_stride() {
    let rows = (0..98)
        .flat_map(|s| [[s, 0, s % 2], [s, 0, s % 2], [s, u64::MAX, u64::MAX]])
        .collect::<Vec<_>>();
    let tiles = (0..256)
        .flat_map(|s| (0..2).map(move |j| [s, 9, (s / 2) * 2 + j]))
        .collect::<Vec<_>>();
    for route in [
        Routing::Forward,
        Routing::Reverse,
        Routing::Mirrored,
        Routing::Grid,
    ] {
        for shape in [Shape::Flat, Shape::Balanced, Shape::Local, Shape::Runs] {
            check(Relation::routed(&rows, shape, route));
            check(Relation::routed(&[], shape, route));
        }
        for builder in [Relation::strided, Relation::spliced] {
            let db = builder(&rows, route, Some(2));
            assert_eq!(db.stride(), Some(2));
            check(db);
        }
        for method in [SpanIndex::Search, SpanIndex::Rank] {
            let db = Relation::rectangles(&tiles, Cover::Minimum, route).fold_spans(method);
            assert_eq!(db.span_indexes(), [Some((method, 1)); 2]);
            check(db);
            check(Relation::rectangles(&tiles, Cover::Classes, route).fold_spans(method));
        }
    }
}

#[test]
fn length_and_actual_eof_are_independent_requirements() {
    let mut bytes = image(&Relation::routed(
        &[[0, 1, 2], [1, 0, 3], [2, 0, 2]],
        Shape::Runs,
        Routing::Reverse,
    ));
    let n = bytes.len();
    let bad = |mut bytes: &[u8], len: usize| {
        assert!(Relation::open_reader(&mut bytes, len as u64, Validation::Ready).is_err());
    };
    for cut in 0..n {
        bad(&bytes[..cut], n);
        bad(&bytes, cut);
    }
    bad(&bytes, n + 1);
    let mut input = Chunks::new(&bytes, 1);
    input.terminal_error = true;
    assert_eq!(
        Relation::open_reader(&mut input, n as u64, Validation::Ready)
            .err()
            .unwrap()
            .kind(),
        io::ErrorKind::BrokenPipe
    );
    bytes.push(0);
    bad(&bytes, n);
    bad(&bytes, n + 1);
}

#[test]
fn packed_values_cross_batch_edges_and_preserve_high_bits() {
    for k in [
        0,
        1,
        BATCH / 8 - 1,
        BATCH / 8,
        BATCH / 8 + 1,
        BATCH / 4 + 19,
    ] {
        let words = (0..k)
            .map(|i| {
                if i % 2 == 0 {
                    i as u64
                } else {
                    u64::MAX - i as u64
                }
            })
            .collect::<Vec<_>>();
        let source = Column::new(&words);
        let mut bytes = Vec::new();
        source.write(&mut bytes).unwrap();
        for step in [1, 7, 8, 997, BATCH] {
            let mut stream = Chunks::new(&bytes, step);
            let mut reader = Image::new(&mut stream, bytes.len() as u64);
            assert!(reader.column().unwrap() == source);
            reader.finish().unwrap();
        }
    }
}

#[test]
fn invalid_width_or_impossible_extent_precedes_payload_allocation() {
    for (len, width) in [(1u64, 65u8), (u64::MAX, 64), (u64::MAX, 1), (1 << 40, 23)] {
        let mut bytes = [0u8; 17];
        bytes[..8].copy_from_slice(&len.to_le_bytes());
        bytes[16] = width;
        let mut source = bytes.as_slice();
        let mut reader = Image::new(&mut source, bytes.len() as u64);
        assert_eq!(
            reader.column().err().unwrap().kind(),
            io::ErrorKind::InvalidData
        );
    }
}
