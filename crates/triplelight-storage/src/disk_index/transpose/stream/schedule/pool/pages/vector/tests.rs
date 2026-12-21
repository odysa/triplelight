use super::*;
use std::{cell::RefCell, fs};

fn buffers() -> [IoSlice<'static>; 4] {
    [
        IoSlice::new(b"ab"),
        IoSlice::new(b"cde"),
        IoSlice::new(b"fghi"),
        IoSlice::new(b"jklmn"),
    ]
}

#[test]
fn interrupted_then_short_then_unsupported_never_repeats_bytes() {
    for cut in 0..=14 {
        let received = RefCell::new(Vec::<u8>::new());
        let mut stats = Stats::default();
        let mut interrupted = false;
        let last = stats
            .commit(
                77,
                &mut buffers(),
                |slices, offset| {
                    assert_eq!(offset as usize, 77 + received.borrow().len());
                    if !interrupted {
                        interrupted = true;
                        return Err(io::ErrorKind::Interrupted.into());
                    }
                    if cut != 0 && received.borrow().is_empty() {
                        received
                            .borrow_mut()
                            .extend(slices.iter().flat_map(|s| s.iter().copied()).take(cut));
                        Ok(cut)
                    } else {
                        Err(io::Error::from_raw_os_error(Errno::ENOSYS as i32))
                    }
                },
                |s, offset| {
                    assert_eq!(offset as usize, 77 + received.borrow().len());
                    received.borrow_mut().extend_from_slice(s);
                    Ok(())
                },
            )
            .unwrap();
        assert_eq!(last, 91);
        assert_eq!(stats.interrupted, 1);
        assert_eq!(stats.partial, usize::from((1..14).contains(&cut)));
        assert_eq!(stats.fallback > 0, cut < 14);
        assert_eq!(received.into_inner(), b"abcdefghijklmn");
    }
}

#[test]
fn every_short_boundary_advances_and_all_hard_errors_propagate() {
    let mut stats = Stats::default();
    let mut data = Vec::new();
    let end = stats
        .commit(
            500,
            &mut buffers(),
            |iov, pos| {
                assert_eq!(pos as usize, 500 + data.len());
                data.push(iov[0][0]);
                Ok(1)
            },
            |_, _| panic!("unexpected fallback"),
        )
        .unwrap();
    assert_eq!(data, b"abcdefghijklmn");
    assert_eq!(end, 514);
    assert_eq!((stats.partial, stats.submissions), (13, 14));
    for (n, expected) in [
        (0, io::ErrorKind::WriteZero),
        (15, io::ErrorKind::InvalidData),
    ] {
        let err = stats
            .commit(0, &mut buffers(), |_, _| Ok(n), |_, _| unreachable!())
            .unwrap_err();
        assert_eq!(err.kind(), expected);
    }
    let err = stats
        .commit(
            i64::MAX as u64,
            &mut buffers(),
            |_, _| unreachable!(),
            |_, _| unreachable!(),
        )
        .unwrap_err();
    assert_eq!(err.kind(), io::ErrorKind::InvalidInput);
    let err = stats
        .commit(
            0,
            &mut buffers(),
            |_, _| Err(io::ErrorKind::StorageFull.into()),
            |_, _| unreachable!(),
        )
        .unwrap_err();
    assert_eq!(err.kind(), io::ErrorKind::StorageFull);
    let err = stats
        .commit(
            0,
            &mut buffers(),
            |_, _| Err(io::Error::from_raw_os_error(Errno::EINVAL as i32)),
            |_, _| Err(io::ErrorKind::PermissionDenied.into()),
        )
        .unwrap_err();
    assert_eq!(err.kind(), io::ErrorKind::PermissionDenied);
}

#[test]
fn multiple_batches_and_contiguous_coalescing_preserve_offsets() {
    let path = std::env::temp_dir().join(format!("tl-vectors-{}", std::process::id()));
    let file = File::create_new(&path).unwrap();
    let n = 2 * WIDTH + 1;
    let data = (0..n).map(|i| i as u8).collect::<Vec<_>>();
    let mut expected = vec![0; 43];
    for mode in [Mode::Pages, Mode::Adjacent, Mode::Preserve] {
        let mut writer = Emitter {
            mode,
            stats: Stats::default(),
        };
        writer
            .write(
                &file,
                &data,
                expected.len() as u64,
                (0..n).map(|i| Ok(i..i + 1)),
            )
            .unwrap();
        expected.extend_from_slice(&data);
        assert_eq!(writer.stats.pages, n);
        assert_eq!(
            writer.stats.segments,
            if mode == Mode::Pages { n } else { 1 }
        );
        assert!(writer.stats.submissions >= writer.stats.segments.div_ceil(WIDTH));
        assert_eq!(writer.stats.bytes, n);
        assert_eq!(fs::read(&path).unwrap(), expected);
    }
    fs::remove_file(path).unwrap();
}
