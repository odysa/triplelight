//! The last two cases agree even on all individual file lengths.
mod checkpoint;
mod contraction;
mod observed;
mod repacking;
mod reprice;
mod tentative;
use super::{BOUNDARIES, DEMANDS, Scratch, Triplet, attempt, files, id, threshold};
use crate::UNBOUND;

fn initial(early: usize, late: usize) -> (Vec<Triplet>, Vec<Triplet>, Vec<Triplet>) {
    let (mut left, mut right, mut expected) = files(false, 185, 513, late);
    right[511] = [id(1), id(4), id(3)];
    right[512] = [id(1), id(4), id(7)];
    if early == 514 {
        left[512] = [id(1), id(4), UNBOUND];
        expected.insert(513, [id(1), id(4), id(7)]);
    }
    (left, right, expected)
}

fn exact(early: usize, late: usize) -> (Vec<Triplet>, Vec<Triplet>, Vec<Triplet>) {
    let (left, mut right, expected) = initial(early, late);
    for row in &mut right[..511] {
        row[1] = id(8);
    }
    (left, right, expected)
}

// Nested product, independent of key placement, packed widths,
// reservation policy or the planted number of compatible pairs.
fn product(left: &[Triplet], right: &[Triplet]) -> Vec<Triplet> {
    let rows = |input: &[Triplet]| input.iter().map(|row| row.to_vec()).collect::<Vec<_>>();
    super::super::super::product(&rows(left), &rows(right))
        .into_iter()
        .map(|row| row.try_into().unwrap())
        .collect()
}

#[test]
fn replay_the_initial_fixture_whose_distractors_all_matched_the_final_probe() {
    let scratch = Scratch::new("length-initial");
    for (early, late) in [(514, 0), (513, 23)] {
        let (left, right, _) = initial(early, late);
        let actual = product(&left, &right);
        assert_eq!(actual.len(), if early == 514 { 1025 } else { 536 });
        for mode in ["bits", "dense", "smaller"] {
            let (ok, valid, body) = attempt(&scratch, "narrow", mode, &left, &right, &actual);
            eprintln!("length-initial exact 185 {early} {late} {body}");
            assert!(valid);
            assert_eq!(ok, early == 513 && mode == "smaller");
        }
    }
}

#[test]
fn retained_lengths_select_the_right_side_of_the_count_only_boundary() {
    let scratch = Scratch::new("length-suffix");
    let mut failures = Vec::new();
    let mut run = |profile: &str, count, early, late| {
        let shifted = profile == "shifted";
        let (left, right, expected) = if profile == "exact" {
            exact(early, late)
        } else {
            files(shifted, count, early, late)
        };
        let modes: &[&str] = if profile == "exact" {
            &["bits", "dense", "smaller"]
        } else {
            &["bits", "dense"]
        };
        for &mode in modes {
            let (ok, valid, body) = attempt(&scratch, "narrow", mode, &left, &right, &expected);
            let line = format!("{profile} {count} {early} {late} {body}");
            eprintln!("length-check {line}");
            let fits = match profile {
                "exact" => (early == 514) != (mode == "smaller"),
                "wide" if count == 256 => early + late <= 528,
                _ => early + late <= threshold("certified", shifted, count, early),
            };
            if !valid || ok != fits {
                failures.push(line)
            }
        }
    };
    for (early, late) in DEMANDS {
        run("wide", 412, early, late);
    }
    for (count, early, late) in BOUNDARIES {
        run("wide", count, early, late);
    }
    for late in [2, 16] {
        run("shifted", 256, 513, late);
    }
    for (early, late) in [(514, 0), (513, 23)] {
        run("exact", 185, early, late);
    }
    assert!(failures.is_empty(), "{failures:?}");
}

#[test]
fn exact_lengths_still_hide_the_last_probe_mapping() {
    let (a, b, early) = exact(514, 0);
    let (x, y, late) = exact(513, 23);
    assert_eq!(product(&a, &b), early);
    assert_eq!(product(&x, &y), late);
    assert_eq!(b, y);
    assert_eq!(&a[..512], &x[..512]);
    assert_ne!(a[512], x[512]);
    for rows in [a, x] {
        assert_eq!(rows.len(), 698);
        // Every term in both probe inputs fits one folded byte. Width
        // depends only on the common input position.
        assert!(rows.iter().flatten().all(|v| v.0.rotate_left(4) < 256));
    }
}
