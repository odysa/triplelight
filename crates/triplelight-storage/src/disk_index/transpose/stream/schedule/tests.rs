use super::*;
use crate::disk_index::{
    DiskIndex,
    transpose::{
        stream::{BORROW, CONTINUES, Inputs, MIXED, Plan},
        tests::prepare,
    },
};
use std::{fs, path::Path};

#[test]
fn inverse_completion_and_max_offset_share_bits_without_losing_choices() {
    let max = u64::from(u32::MAX) * 6171;
    for first in [0, BORROW] {
        let mut slot = Slot {
            packed: CONTINUES | MIXED | first | 6171 | (1 << 30) | (u64::from(u32::MAX) << 32),
            arrival: u32::MAX - 1,
            crc: u32::MAX,
        };
        assert_eq!(slot.size(15), 22);
        assert_eq!(slot.size(14), 6171);
        let planned = slot.size(0);
        assert_eq!(planned, if first == 0 { 6171 } else { 22 });
        slot.place(max);
        assert_eq!(slot.size(0), planned);
        assert_eq!(slot.offset(), max);
        assert_eq!(slot.local(), 6171);
        assert_eq!(slot.arrival, u32::MAX - 1);
        assert_eq!(slot.crc, u32::MAX);
    }
}

fn generated(dir: &Path, mode: Mode, share: bool) -> Vec<u8> {
    let input = Inputs::open(dir, 8 << 20, false).unwrap().unwrap();
    let plan = Plan::collect(&input, share, [("trial", Price::new(None, 0))], false, mode)
        .unwrap()
        .unwrap();
    let id = plan.write(dir, input, false).unwrap();
    let p = dir.join("pos");
    let index = DiskIndex::<3>::open(&p).unwrap();
    assert_eq!(index.identity(), id);
    index.validate().unwrap();
    let bytes = fs::read(&p).unwrap();
    fs::remove_file(p).unwrap();
    bytes
}

#[test]
fn every_forecast_matches_emitted_bytes_and_physical_write_counts() {
    let dir = std::env::temp_dir().join(format!("tl-pos-schedule-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let rows = (0..85_127u64)
        .map(|i| {
            if i < 10_000 {
                [1, 1, i + 1]
            } else {
                [
                    2 + i % 37,
                    1 + i / 501,
                    (i + 1).wrapping_mul(0x7ee3_2c49_b06f_0531),
                ]
            }
        })
        .collect::<Vec<_>>();
    prepare(&dir, &rows);
    for share in [false, true] {
        let expected = generated(&dir, Mode::Off, share);
        for mode in TRACKS
            .map(Mode::Fixed)
            .into_iter()
            .chain([Mode::Auto, Mode::Pool, Mode::Mixed])
        {
            assert_eq!(generated(&dir, mode, share), expected);
        }
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn preserve_the_original_writer_on_ties() {
    let mut slots = [Slot {
        arrival: 0,
        packed: 27,
        crc: 0,
    }];
    let forecast = choose(
        &mut slots,
        Mode::Auto,
        &[("single", Price::new(None, 0))],
        false,
    )
    .unwrap();
    assert_eq!(forecast.tracks, 0);
    assert!(forecast.check(2).is_ok());
    assert!(forecast.check(4).is_err());
}

/// Used only by bench/vldb/packed_study/output_trial.py. Write a fresh
/// scratch POS without copying or modifying the read-only source graph.
#[test]
#[ignore = "requires a separate benchmark snapshot and fresh scratch directory"]
fn physical_control() -> io::Result<()> {
    let source = std::env::var_os("TL_POS_TEST_SOURCE").ok_or_else(|| invalid("input missing"))?;
    let output = std::env::var_os("TL_POS_TEST_OUTPUT").ok_or_else(|| invalid("output missing"))?;
    let source = fs::canonicalize(source)?;
    let output = Path::new(&output);
    let parent = output
        .parent()
        .ok_or_else(|| invalid("output parent missing"))?;
    if fs::canonicalize(parent)?.starts_with(&source) {
        return Err(invalid("benchmark output must be outside the snapshot"));
    }
    let share = match std::env::var("TL_SHARED_POS").as_deref() {
        Ok("share") => true,
        Ok("transpose") => false,
        _ => return Err(invalid("unknown control")),
    };
    fs::create_dir(output)?;
    let input = Inputs::open(&source, 256 << 20, true)?
        .ok_or_else(|| invalid("publication control was not admitted"))?;
    let arms = [("configured", Price::configured()?)];
    if let Some(plan) = Plan::collect(&input, share, arms, true, Mode::configured()?)? {
        plan.write(output, input, true)?;
    }
    Ok(())
}
