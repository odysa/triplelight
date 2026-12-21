//! Read the same trace independently or as a single endpoint batch.
use super::{finish, Archive, Digest, Meter, Traffic};
use crate::paged::{batch, endpoint_counts, Batch, Join, Sharing, Witnesses};
use std::{
    fs::{self, File},
    io,
    time::Instant,
};

fn singles(
    archive: &mut Archive<&mut Meter>,
    queries: &[[u64; 4]],
    t: &mut Traffic,
    emit: &mut dyn FnMut(usize, u64, u64) -> bool,
) -> io::Result<Batch> {
    let mut combined = Batch::default();
    for (i, &[s, p, q, r]) in queries.iter().enumerate() {
        let one = endpoint_counts(
            archive,
            s,
            [p, q, r],
            Witnesses::SeparateAnchor,
            t,
            &mut |y, n| emit(i, y, n),
        )?;
        let total = &mut combined.join;
        total.anchor_leaves += one.anchor_leaves;
        total.saved_leaves += one.saved_leaves;
        total.saved_bytes += one.saved_bytes;
        total.deferred += one.deferred;
        total.reused += one.reused;
        total.projected += one.projected;
        total.axis_checks += one.axis_checks;
        total.self_hits += one.self_hits;
        combined.unique_stars += 1 + usize::from(p != r);
    }
    Ok(combined)
}

pub(crate) fn probe(image: &str, method: &str, trace: &str) -> io::Result<()> {
    let bytes = fs::read(trace)?;
    let (groups, tail) = bytes.as_chunks::<32>();
    assert!(tail.is_empty() && !groups.is_empty() && groups.len() <= 64);
    let queries: Vec<_> = groups
        .iter()
        .map(|raw| {
            std::array::from_fn(|i| u64::from_le_bytes(raw[8 * i..8 * i + 8].try_into().unwrap()))
        })
        .collect();
    let mut records: Vec<_> = queries.iter().map(|_| (Digest::default(), 0u128)).collect();
    let mut last = None;
    let mut emit = |i: usize, y: u64, n: u64| {
        assert!(n > 0 && last.is_none_or(|v| v < (i, y)));
        last = Some((i, y));
        let (digest, total) = &mut records[i];
        *total += u128::from(n);
        digest.word(y);
        digest.id(n)
    };
    let mut meter = Meter {
        file: File::open(image)?,
        bytes: 0,
        reads: 0,
        seeks: 0,
    };
    let mut t = Traffic::default();
    let clock = Instant::now();
    let mut archive = Archive::open(&mut meter, &mut t)?;
    let stats = match method {
        "many_single" => singles(&mut archive, &queries, &mut t, &mut emit)?,
        "many_pages" => batch(&mut archive, &queries, Sharing::Pages, &mut t, &mut emit)?,
        "many_stars" => batch(&mut archive, &queries, Sharing::Stars, &mut t, &mut emit)?,
        "many_classes" => batch(&mut archive, &queries, Sharing::Classes, &mut t, &mut emit)?,
        "many_cut" => batch(&mut archive, &queries, Sharing::Cut, &mut t, &mut emit)?,
        "many_ranks" => batch(&mut archive, &queries, Sharing::Ranks, &mut t, &mut emit)?,
        "many_planes" => batch(&mut archive, &queries, Sharing::Planes, &mut t, &mut emit)?,
        "many_sweep" => batch(&mut archive, &queries, Sharing::Sweep, &mut t, &mut emit)?,
        "many_proof" => batch(&mut archive, &queries, Sharing::Proof, &mut t, &mut emit)?,
        "many_admit" => batch(&mut archive, &queries, Sharing::Admit, &mut t, &mut emit)?,
        "many_coalesce" => batch(&mut archive, &queries, Sharing::Coalesce, &mut t, &mut emit)?,
        "many_hybrid" => batch(&mut archive, &queries, Sharing::Hybrid, &mut t, &mut emit)?,
        _ => unreachable!(),
    };
    let ns = clock.elapsed().as_nanos();
    let Meter {
        bytes,
        reads,
        seeks,
        ..
    } = meter;
    let Traffic {
        directory,
        images,
        leaves,
        local: w,
        schedule: a,
        ..
    } = t;
    assert_eq!(bytes, directory + images);
    assert_eq!(seeks, leaves + a.directory_calls);
    let Batch {
        join,
        unique_stars,
        known_rows,
        cross_hits,
        row_labels,
        column_labels,
        baseline,
        shared_classes,
        route_writes,
        vertices,
        arcs,
        terminals,
        planes,
        budget,
        considered,
        qualified,
        floor,
        cap,
        measured,
        merged,
        axis_floor,
        axis_charge,
        leaf_charge,
        replacements,
        swept_axes,
    } = stats;
    let Join {
        anchor_leaves,
        saved_leaves,
        saved_bytes,
        deferred,
        reused,
        projected,
        axis_checks,
        self_hits,
    } = join;
    println!(
        r#"{{"ns":{ns},"bytes":{bytes},"reads":{reads},"seeks":{seeks},"images":{images},"directory":{directory},"leaves":{leaves},"anchor_leaves":{anchor_leaves},"saved_leaves":{saved_leaves},"saved_bytes":{saved_bytes},"deferred":{deferred},"reused":{reused},"projected":{projected},"axis_checks":{axis_checks},"self_hits":{self_hits},"unique_stars":{unique_stars},"known_rows":{known_rows},"cross_hits":{cross_hits},"row_labels":{row_labels},"column_labels":{column_labels},"baseline":{baseline},"shared_classes":{shared_classes},"route_writes":{route_writes},"vertices":{vertices},"arcs":{arcs},"terminals":{terminals},"planes":{planes},"budget":{budget},"considered":{considered},"qualified":{qualified},"floor":{floor},"cap":{cap},"measured":{measured},"merged":{merged},"axis_floor":{axis_floor},"axis_charge":{axis_charge},"leaf_charge":{leaf_charge},"replacements":{replacements},"swept_axes":{swept_axes},"decoded":{},"sorted":{},"buffered":{},"local_read_bytes":{}}}"#,
        w.decoded, w.sorted, w.buffered, w.read_bytes
    );
    for (i, (d, witnesses)) in records.into_iter().enumerate() {
        let rows = d.count;
        let hash = finish(d);
        println!(r#"{{"sample":{i},"rows":{rows},"witnesses":{witnesses},"hash":{hash}}}"#);
    }
    Ok(())
}
