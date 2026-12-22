//! Deterministic returns on every possible prefix, plus true V5 file errors.
use super::{
    fixture,
    io_path::{Meter, Mode, Source},
    scan::Lease,
};
use std::{
    collections::VecDeque,
    io::{self, ErrorKind, IoSliceMut},
    ops::Range,
    os::unix::fs::FileExt,
};

enum Return {
    Limit(usize),
    Error(ErrorKind),
    TooMany,
}

#[derive(Default)]
struct Fake {
    script: VecDeque<Return>,
    offset: u64,
}

fn sequence(pos: usize) -> u8 {
    (pos % 251) as u8
}

impl Source for Fake {
    fn submit(&mut self, views: &mut [IoSliceMut<'_>], at: i64) -> io::Result<usize> {
        assert_eq!(self.offset, at as u64);
        let length: usize = views.iter().map(|v| v.len()).sum();
        let bytes = match self.script.pop_front() {
            Some(Return::Error(kind)) => return Err(kind.into()),
            Some(Return::TooMany) => return Ok(length + 1),
            Some(Return::Limit(n)) => length.min(n),
            None => length,
        };
        let mut left = bytes;
        for v in views {
            let n = left.min(v.len());
            for b in &mut v[..n] {
                *b = sequence(self.offset as usize);
                self.offset += 1;
            }
            left -= n;
        }
        assert_eq!(left, 0);
        Ok(bytes)
    }
}

fn reconstruct(length: usize, keep: Range<usize>, mode: Mode, script: VecDeque<Return>) -> Meter {
    let mut io = Fake { offset: 43, script };
    let mut meter = Meter::default();
    let mut tmp = vec![255; length];
    let mut held = vec![255; keep.len()];
    meter
        .group(
            &mut io,
            43,
            mode,
            &mut tmp,
            keep.clone(),
            &mut held,
            &mut || Ok(()),
        )
        .unwrap();
    for (pos, b) in tmp.into_iter().enumerate() {
        let expected = sequence(pos + 43);
        if keep.contains(&pos) {
            assert_eq!(held[pos - keep.start], expected);
            assert_eq!(b, if mode == Mode::Copy { expected } else { 255 });
        } else {
            assert_eq!(b, expected);
        }
    }
    assert_eq!(meter.transferred, length);
    assert_eq!(meter.into_slot + meter.copied, keep.len());
    assert_eq!(
        meter.copied,
        if mode == Mode::Copy { keep.len() } else { 0 }
    );
    assert_eq!(io.offset, 43 + length as u64);
    meter
}

#[test]
fn every_cut_and_possible_partial_return() {
    for n in 1..=15 {
        for i in 0..=n {
            for j in i..=n {
                for mode in [Mode::Vector, Mode::Split, Mode::Copy] {
                    for pos in 1..=n {
                        reconstruct(n, i..j, mode, [Return::Limit(pos)].into());
                    }
                }
            }
        }
    }
}

#[test]
fn exact_frame_word_and_segment_splits() {
    let (index, _, _) = fixture();
    let widths = index.blocks[..4]
        .iter()
        .map(|b| b.length as usize)
        .collect::<Vec<_>>();
    let total = widths.iter().sum();
    let resident = widths[0]..total - widths[3];
    // Includes all four headers, bit-packed words, frame cuts and segment cuts.
    for stop in 1..=total {
        let stats = reconstruct(
            total,
            resident.clone(),
            Mode::Vector,
            [Return::Limit(stop)].into(),
        );
        assert_eq!(stats.shorts, usize::from(stop < total));
        assert_eq!(stats.vector + stats.scalar, 1 + usize::from(stop < total));
    }
}

#[test]
fn interrupted_partial_and_unsupported_resume_without_replaying() {
    use Return::{Error, Limit};
    let stats = reconstruct(
        98,
        13..55,
        Mode::Vector,
        [
            Error(ErrorKind::Interrupted),
            Limit(9),
            Error(ErrorKind::Interrupted),
            Limit(15),
            Error(ErrorKind::Unsupported),
            Limit(7),
            Error(ErrorKind::Interrupted),
        ]
        .into(),
    );
    assert_eq!((stats.interrupts, stats.fallback, stats.shorts), (3, 1, 3));
    assert_eq!((stats.scalar, stats.vector), (4, 5));
}

#[test]
fn no_progress_cancellation_and_malformed_lengths() {
    for (action, want) in [
        (Return::Limit(0), ErrorKind::UnexpectedEof),
        (Return::TooMany, ErrorKind::InvalidData),
        (
            Return::Error(ErrorKind::PermissionDenied),
            ErrorKind::PermissionDenied,
        ),
    ] {
        let mut io = Fake {
            offset: 0,
            script: [Return::Limit(2), action].into(),
        };
        let mut meter = Meter::default();
        let e = meter
            .group(
                &mut io,
                0,
                Mode::Vector,
                &mut [0; 11],
                3..8,
                &mut [0; 5],
                &mut || Ok(()),
            )
            .unwrap_err();
        assert_eq!(e.kind(), want);
        assert_eq!(meter.transferred, 2);
        assert_eq!(meter.fallback, 0);
    }
    for (at, span) in [
        (0, 0..3),
        (0, 1..7),
        (0, Range { start: 3, end: 1 }),
        (i64::MAX as u64 - 2, 1..3),
    ] {
        let mut io = Fake::default();
        let mut meter = Meter::default();
        let err = meter
            .group(
                &mut io,
                at,
                Mode::Split,
                &mut [0; 5],
                span,
                &mut [0; 2],
                &mut || Ok(()),
            )
            .unwrap_err();
        assert_eq!(err.kind(), ErrorKind::InvalidInput);
        assert_eq!(meter.scalar + meter.vector, 0);
    }
    let mut io = Fake {
        offset: 0,
        script: [Return::Limit(3)].into(),
    };
    let mut meter = Meter::default();
    let mut remaining = 1;
    let error = meter
        .group(
            &mut io,
            0,
            Mode::Vector,
            &mut [0; 11],
            3..8,
            &mut [0; 5],
            &mut || {
                if remaining == 0 {
                    return Err(ErrorKind::Interrupted.into());
                }
                remaining -= 1;
                Ok(())
            },
        )
        .unwrap_err();
    assert_eq!(error.kind(), ErrorKind::Interrupted);
    assert_eq!(meter.transferred, 3);
}

#[test]
fn true_byte_errors_or_cancellation_cannot_return_a_lease() {
    for mode in [Mode::Copy, Mode::Split, Mode::Vector] {
        let (idx, file, _) = fixture();
        let mut seen = 0;
        let failure = Lease::acquire(&idx, 8192, 0..10, Some(2..9), mode, || {
            seen += 1;
            if seen == 6 {
                Err(ErrorKind::Interrupted.into())
            } else {
                Ok(())
            }
        });
        assert_eq!(failure.err().unwrap().kind(), ErrorKind::Interrupted);
        let (mut valid, expected) =
            Lease::acquire(&idx, 8192, 0..10, Some(2..9), mode, || Ok(())).unwrap();
        let rows = valid.replay(0..10, || Ok(())).unwrap();
        assert_eq!(expected.digest(), rows.digest());
        assert_eq!(expected.matched, rows.matched);
        assert!(
            valid
                .replay(0..10, || Err(ErrorKind::Interrupted.into()))
                .is_err()
        );
        valid.corrupt();
        assert_eq!(
            valid.replay(0..10, || Ok(())).err().unwrap().kind(),
            ErrorKind::InvalidData
        );
        let mut one = [0];
        let offset = idx.blocks[4].offset + 17;
        file.read_exact_at(&mut one, offset).unwrap();
        one[0] ^= 1;
        file.write_all_at(&one, offset).unwrap();
        let bad = Lease::acquire(&idx, 8192, 0..10, Some(2..9), mode, || Ok(()));
        assert_eq!(bad.err().unwrap().kind(), ErrorKind::InvalidData);
        file.set_len(idx.blocks[2].offset + 3).unwrap();
        let short = Lease::acquire(&idx, 8192, 0..10, Some(2..9), mode, || Ok(()));
        assert_eq!(short.err().unwrap().kind(), ErrorKind::UnexpectedEof);
    }
}
