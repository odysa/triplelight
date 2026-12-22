//! Reuse the first worker's deterministic return stream against compact destinations.
use super::super::io_path::direct::Scalar;
use super::{ErrorKind, Fake, IoSliceMut, Meter, Return, Source, fixture, io, sequence};

impl Scalar for Fake {
    fn single(&mut self, bytes: &mut [u8], at: u64) -> io::Result<usize> {
        self.submit(&mut [IoSliceMut::new(bytes)], at as i64)
    }
}

fn verify(
    length: usize,
    first: usize,
    after: usize,
    script: impl IntoIterator<Item = Return>,
) -> Meter {
    let mut input = Fake {
        offset: 43,
        script: script.into_iter().collect(),
    };
    let mut meter = Meter::default();
    let mut held = vec![0; after - first];
    let mut temporary = vec![0; length - held.len()];
    meter
        .compact(
            &mut input,
            43,
            &mut temporary,
            first,
            &mut held,
            &mut || Ok(()),
        )
        .unwrap();
    let ordered = temporary[..first]
        .iter()
        .chain(&held)
        .chain(&temporary[first..]);
    for (i, b) in ordered.enumerate() {
        assert_eq!(*b, sequence(43 + i));
    }
    assert_eq!(meter.transferred, length);
    assert_eq!(meter.into_slot, held.len());
    assert_eq!(input.offset, (43 + length) as u64);
    meter
}

#[test]
fn every_cut_and_partial_result() {
    for n in 1..=15 {
        for left in 0..=n {
            for end in left..=n {
                for limit in 1..=n {
                    verify(n, left, end, [Return::Limit(limit)]);
                }
            }
        }
    }
    let (index, _owner, _) = fixture();
    let frames = &index.blocks[..4];
    let n = frames.iter().map(|b| b.length as usize).sum();
    for limit in 1..=n {
        verify(
            n,
            frames[0].length as usize,
            n - frames[3].length as usize,
            [Return::Limit(limit)],
        );
    }
}

#[test]
fn cancellation_and_unsupported_vectors() {
    use Return::{Error, Limit};
    let meter = verify(
        98,
        13,
        55,
        [
            Error(ErrorKind::Interrupted),
            Limit(9),
            Error(ErrorKind::Interrupted),
            Limit(15),
            Error(ErrorKind::Unsupported),
            Limit(7),
            Error(ErrorKind::Interrupted),
        ],
    );
    assert_eq!((meter.interrupts, meter.fallback, meter.shorts), (3, 1, 3));
    for n in [0, 3, 5] {
        let mut input = Fake {
            offset: 0,
            script: [Limit(1)].into(),
        };
        let mut count = 0;
        let mut meter = Meter::default();
        let error = meter.compact(
            &mut input,
            0,
            &mut [0; 5][..n],
            0,
            &mut [0; 5][n..],
            &mut || {
                count += 1;
                if count == 2 {
                    Err(ErrorKind::Interrupted.into())
                } else {
                    Ok(())
                }
            },
        );
        assert_eq!(error.unwrap_err().kind(), ErrorKind::Interrupted);
        assert_eq!(meter.transferred, 1);
        for action in [
            Return::TooMany,
            Limit(0),
            Error(ErrorKind::PermissionDenied),
        ] {
            let mut source = Fake {
                offset: 0,
                script: [action].into(),
            };
            assert!(
                Meter::default()
                    .compact(
                        &mut source,
                        0,
                        &mut [0; 5][..n],
                        0,
                        &mut [0; 5][n..],
                        &mut || Ok(())
                    )
                    .is_err()
            );
        }
    }
}
