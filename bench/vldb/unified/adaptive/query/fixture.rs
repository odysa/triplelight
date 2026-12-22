//! Forced orientation of ordinary and occurrence parts in one image.
use crate::adaptive::{
    image::{Field, Sink},
    packed::{Endpoints, Layout},
    Part, Policy,
};

type Spec<'a> = (u64, &'a [[u64; 2]], Option<(usize, bool)>);

pub(super) fn leaf(parts: &[Spec]) -> Vec<u8> {
    assemble(parts, None)
}

/// Use rows in their supplied physical within-owner order. This also
/// allows checksummed, intentionally ill-formed ordered fixtures.
pub(super) fn prescribed(rows: &[[u64; 2]], major: usize, marked: bool, layout: Layout) -> Vec<u8> {
    assemble(&[(17, rows, Some((major, marked)))], Some((layout, false)))
}

pub(super) fn linked(rows: &[[u64; 2]], major: usize, marked: bool, layout: Layout) -> Vec<u8> {
    assemble(&[(17, rows, Some((major, marked)))], Some((layout, true)))
}

fn assemble(parts: &[Spec], layout: Option<(Layout, bool)>) -> Vec<u8> {
    let n = parts.iter().map(|part| part.1.len() as u64).sum::<u64>();
    let mut body = Vec::new();
    let mut sink = Sink::new(Some(&mut body)).unwrap();
    sink.u32(parts.len()).unwrap();
    sink.put(&n.to_le_bytes(), Field::Frame).unwrap();
    for &(p, rows, direction) in parts {
        if let Some((major, marked)) = direction {
            direct(&mut sink, p, rows, major, marked, layout);
        } else {
            Part::build(p, rows.to_vec(), Policy::default(), &|_, _, _| 1)
                .save(&mut sink)
                .unwrap();
        }
    }
    sink.finish().unwrap();
    body
}

fn direct(
    sink: &mut Sink,
    p: u64,
    rows: &[[u64; 2]],
    major: usize,
    marked: bool,
    layout: Option<(Layout, bool)>,
) {
    let minor = 1 - major;
    let mut edges = rows.to_vec();
    if layout.is_some() {
        edges.sort_by_key(|e| e[major]);
    } else {
        edges.sort_unstable_by_key(|e| (e[major], e[minor]));
    }
    let labels = [0, 1].map(|j| {
        let mut set: Vec<_> = rows.iter().map(|e| e[j]).collect();
        set.sort_unstable();
        set.dedup();
        set
    });
    let n = rows.len();
    let ranks: Vec<_> = edges
        .iter()
        .map(|e| labels[minor].binary_search(&e[minor]).unwrap() as u8)
        .collect();
    let (placement, coalesced) = layout.unwrap_or_default();
    let axes = Endpoints::new(&labels, Some((minor, &ranks, placement, coalesced)));
    sink.put(&p.to_le_bytes(), Field::Data).unwrap();
    sink.u32(n).unwrap();
    axes.save(sink).unwrap();
    sink.put(&[12 + major as u8 + 2 * u8::from(marked)], Field::Frame)
        .unwrap();
    if marked {
        let mut ends = vec![0u8; n.div_ceil(8)];
        for i in 0..n {
            if i + 1 == n || edges[i][major] != edges[i + 1][major] {
                ends[i / 8] |= 1 << (i % 8);
            }
        }
        sink.put(&ends, Field::Data).unwrap();
    }
}
