use super::*;
use crate::{
    contract::Index,
    radical::{Cover, Relation, Routing, Shape, SpanIndex},
};

const CHECKS: [Validation; 3] = [Validation::Heads, Validation::Ready, Validation::Smaller];

fn bytes(db: &Relation) -> Vec<u8> {
    let mut out = Vec::new();
    db.write(&mut out).unwrap();
    out
}
fn consistent(image: &[u8], expected: bool) {
    assert_eq!(Relation::open(image).is_ok(), expected);
    for policy in CHECKS {
        let result = Relation::open_checked(image, policy);
        assert_eq!(result.is_ok(), expected);
        if let Ok((db, _)) = result {
            assert_eq!(bytes(&db), image);
        }
    }
}

#[test]
fn all_permutations_including_matching_counts_with_unordered_or_overlapping_heads() {
    let rows = [
        [0, 0, 1],
        [0, 0, 2],
        [0, 0, 4],
        [1, 0, 2],
        [1, 0, 3],
        [2, 0, 1],
        [2, 0, 3],
        [3, 0, 2],
    ];
    let mut db = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
    assert_eq!(db.incidence_dimensions(), [5, 4, 6]);
    fn walk(i: usize, db: &mut Relation, slots: &mut [u64; 6], valid: &mut usize) {
        if i < 6 {
            for j in i..6 {
                slots.swap(i, j);
                walk(i + 1, db, slots, valid);
                slots.swap(i, j);
            }
            return;
        }
        // Independent tiny relation. Only owner slots 1 and 2 share
        // a head. Only terminal groups 0 and 1 have repeated postings.
        let spans = [(0, 2), (0, 1), (0, 1), (1, 3), (2, 3), (3, 4)];
        let mut labels = [0; 6];
        for (&s, t) in slots.iter().zip([0, 0, 1, 1, 2, 3]) {
            labels[s as usize] = t;
        }
        let expected = labels[1] < labels[2]
            && [0, 2]
                .into_iter()
                .all(|a| spans[slots[a] as usize].1 <= spans[slots[a + 1] as usize].0);
        *valid += usize::from(expected);
        db.mapping = Map::reverse(Column::new(slots)).unwrap();
        consistent(&bytes(db), expected);
    }
    let mut n = 0;
    walk(0, &mut db, &mut [0, 1, 2, 3, 4, 5], &mut n);
    assert_eq!(n, 38);
}

#[test]
fn rank_directory_across_word_boundaries_and_all_short_subsets() {
    for n in [1, 63, 64, 65, 127, 128, 129, 511] {
        let mut rows = Vec::new();
        for s in 0..n {
            for t in 0..7 {
                rows.push([s, u64::MAX, s % (t + 1) + 10 * t]);
            }
        }
        for shape in [Shape::Runs, Shape::Local, Shape::Balanced, Shape::Flat] {
            let db = Relation::routed(&rows, shape, Routing::Reverse).fold_spans(SpanIndex::Rank);
            consistent(&bytes(&db), true);
        }
    }
    for mask in 0..512 {
        let mut rows = vec![];
        for bit in 0..9 {
            if mask & (1 << bit) != 0 {
                rows.extend([[(bit / 3) as u64, 0, (bit % 3) as u64]; 2]);
            }
        }
        consistent(
            &bytes(&Relation::routed(&rows, Shape::Runs, Routing::Reverse)),
            true,
        );
    }
}

#[test]
fn wrong_area_shortcut_corruption_and_all_truncations() {
    let rows = (0..97)
        .flat_map(|s| (0..8).map(move |i| [s, i, s % 5]))
        .collect::<Vec<_>>();
    let mut db = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
    let image = bytes(&db);
    for n in 0..image.len() {
        consistent(&image[..n], false);
    }
    db.total += 1;
    consistent(&bytes(&db), false);
    let mut corrupt = image;
    *corrupt.last_mut().unwrap() ^= 1;
    consistent(&corrupt, false);
}

#[test]
fn smaller_memory_switch_and_general_layout_fallback() {
    let rows = (0..8192).map(|o| [0, 0, o]).collect::<Vec<_>>();
    let image = bytes(&Relation::routed(&rows, Shape::Runs, Routing::Reverse));
    let (_, small) = Relation::open_checked(&image, Validation::Smaller).unwrap();
    let (_, bits) = Relation::open_checked(&image, Validation::Ready).unwrap();
    assert_eq!((small.method, small.workspace), (Validation::Heads, 4));
    assert_eq!(bits.workspace, 1024);
    for db in [
        Relation::routed(&rows, Shape::Runs, Routing::Forward),
        Relation::routed(&rows, Shape::Runs, Routing::Mirrored),
        Relation::routed(&rows, Shape::Runs, Routing::Grid),
        Relation::rectangles(&rows, Cover::Classes, Routing::Reverse),
    ] {
        assert_eq!(
            Relation::open_checked(&bytes(&db), Validation::Smaller)
                .unwrap()
                .1
                .method,
            Validation::Original
        );
    }
}

#[cfg(feature = "footprint")]
#[test]
fn identical_metadata_and_codec_work_for_all_routes() {
    let rows = (0..5000)
        .flat_map(|s| [(0, s), (1, s % 11), (2, s / 5)].map(|(p, o)| [s, p, o]))
        .collect::<Vec<_>>();
    let image = bytes(&Relation::routed(&rows, Shape::Runs, Routing::Reverse));
    let (_, base) = Relation::open_checked(&image, Validation::Original).unwrap();
    for method in CHECKS {
        let (_, checked) = Relation::open_checked(&image, method).unwrap();
        assert_eq!(base.decode_bytes, checked.decode_bytes);
        assert_eq!(
            base.check_bytes - base.incidence_bytes,
            checked.check_bytes - checked.incidence_bytes
        );
    }
}
