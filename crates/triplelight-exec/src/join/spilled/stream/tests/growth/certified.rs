//! The second run can exchange bytes between the build and probe,
//! preserving total bytes and counts while changing future headroom.
use super::{DEMANDS, LONG, Scratch, TermId, Triplet, attempt, id, probe};

const CORE: [&str; 3] = ["staged_packed", "terminal", "certified"];
const MODES: [&str; 8] = [
    "staged_packed",
    "terminal",
    "certified",
    "eager",
    "fits",
    "covers",
    "ring",
    "strict",
];

fn files(
    shifted: bool,
    count: usize,
    early: usize,
    late: usize,
) -> (Vec<Triplet>, Vec<Triplet>, Vec<Triplet>) {
    let mut left = probe(early, late, count);
    let mut right = vec![[id(1), id(4), id(5)]; 512];
    right.push([id(1), id(4), id(3)]);
    let mut expected = vec![[id(1), id(4), id(3)]; early];
    let value = if shifted {
        assert_eq!(count, 256);
        let lane = |bytes: u32| id(1_u64 << (8 * (bytes - 1) - 4));
        // Build 120 records at lane 3 and 136 at lane 4. Use the
        // probe misses to absorb the 4576 bytes saved over lane 8.
        right.extend([[id(6), lane(3), id(5)]; 120]);
        right.extend([[id(6), lane(4), id(5)]; 135]);
        for (i, row) in left[513 + late..].iter_mut().enumerate() {
            row[1] = if i < 120 + 4 * late { lane(7) } else { lane(6) };
        }
        lane(4)
    } else {
        right.extend(std::iter::repeat_n([id(6), LONG, id(5)], count - 1));
        LONG
    };
    right.push([id(6), value, id(3)]);
    expected.extend(std::iter::repeat_n([id(6), value, id(3)], late));
    (left, right, expected)
}

// Closed-form limits for the nominated transitions. The Python model
// independently enumerates every capacity and checks all byte counts.
fn threshold(mode: &str, shifted: bool, count: usize, early: usize) -> usize {
    let baseline = mode == "staged_packed";
    let terminal = mode == "terminal";
    let skips_reader = matches!(mode, "eager" | "covers");
    let skips_coverage = matches!(mode, "eager" | "fits");
    match count {
        412 if early <= 257 && !baseline => 545,
        412 if baseline || terminal => 514,
        412 => 528,
        185 => {
            if skips_coverage {
                528
            } else {
                535
            }
        }
        256 if shifted => {
            if skips_coverage {
                528
            } else {
                529
            }
        }
        256 => {
            if skips_coverage {
                528
            } else {
                514
            }
        }
        257 | 269 if matches!(mode, "ring" | "strict") => 514,
        270 | 354 if mode == "ring" => 514,
        257 | 269 | 270 | 354 | 355 => {
            if baseline || terminal {
                514
            } else {
                528
            }
        }
        445 | 468 if skips_reader => 0,
        445 if !baseline && !terminal => 526,
        445 | 468 => 514,
        469 => 0,
        _ => panic!("unregistered transition"),
    }
}

#[test]
fn final_reserve_and_future_certificates_are_independently_necessary() {
    let scratch = Scratch::new("certified-suffix");
    let mut failures = Vec::new();
    let mut run = |shifted, count, early, late, modes: &[&str]| {
        let (left, right, expected) = files(shifted, count, early, late);
        let profile = if shifted { "shifted" } else { "wide" };
        for &mode in modes {
            let (ok, valid, body) = attempt(&scratch, "narrow", mode, &left, &right, &expected);
            let line = format!("{profile} {count} {early} {late} {body}");
            eprintln!("certified-check {line}");
            if !valid || ok != (early + late <= threshold(mode, shifted, count, early)) {
                failures.push(line);
            }
        }
    };
    for (early, late) in DEMANDS {
        run(false, 412, early, late, &CORE);
    }
    for (count, early, late) in [
        (412, 257, 288),
        (412, 257, 289),
        (185, 513, 15),
        (185, 513, 16),
        (185, 513, 22),
        (185, 513, 23),
        (256, 513, 2),
        (256, 513, 16),
        (257, 513, 2),
        (269, 513, 2),
        (270, 513, 2),
        (354, 513, 2),
        (355, 513, 2),
        (445, 513, 13),
        (445, 513, 14),
        (468, 513, 1),
        (468, 513, 2),
        (469, 513, 1),
    ] {
        run(false, count, early, late, &MODES);
    }
    for late in [2, 16] {
        run(true, 256, 513, late, &MODES);
    }
    assert!(failures.is_empty(), "{failures:?}");
}

#[test]
fn indistinguishable_inputs_agree_on_both_observed_prefixes_and_lengths() {
    let (a, b, _) = files(false, 256, 513, 2);
    let (x, y, _) = files(true, 256, 513, 16);
    assert_eq!((&a[..513], &b[..513]), (&x[..513], &y[..513]));
    assert_eq!((a.len(), b.len()), (x.len(), y.len()));
    let sizes = |rows: &[Triplet]| {
        rows[513..]
            .iter()
            .map(|row| {
                let word = row.iter().map(|TermId(v)| v.rotate_left(4)).max().unwrap();
                4 * (64 - word.leading_zeros()).div_ceil(8).max(2)
            })
            .sum::<u32>()
    };
    assert_eq!((sizes(&a), sizes(&b)), (2048, 8192));
    assert_eq!((sizes(&x), sizes(&y)), (6624, 3616));
    assert_eq!(sizes(&a) + sizes(&b), sizes(&x) + sizes(&y));
}
