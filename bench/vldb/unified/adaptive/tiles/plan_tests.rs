use super::{Demand, Masks, Plan, Prices};

fn masks(edges: &[(usize, usize)]) -> Masks {
    let mut all = [[0u64; 64]; 2];
    for &(i, j) in edges {
        all[0][i] |= 1 << j;
        all[1][j] |= 1 << i;
    }
    all
}

// Independent direct bill. Derive reads, occupied bytes and two kinds
// of crossing penalties by inspecting concrete edge assignments.
fn oracle(edges: &[(usize, usize)], probes: &Demand, p: Prices, copies: bool) -> u64 {
    let stored = u64::from(p.stored_byte);
    let build = u64::from(p.build_record);
    let read = u64::from(p.read_byte);
    let decode = u64::from(p.decode_word);
    let miss = u64::from(p.cache_line) + u64::from(p.page_io);
    let mut best = u64::MAX;
    for assignment in 0..1usize << edges.len() {
        let mut own = [[false; 64]; 2];
        let mut groups = [[0u8; 64]; 2];
        for (k, &(i, j)) in edges.iter().enumerate() {
            if (assignment >> k) & 1 == 1 {
                own[0][i] = true;
                groups[1][j] |= 1 << (i / 8);
            } else {
                own[1][j] = true;
                groups[0][i] |= 1 << (j / 8);
            }
        }
        let mut price = 0;
        for side in 0..2 {
            for i in 0..64 {
                let n = u64::from(probes[side][i]);
                let word = build + 8 * stored + n * (8 * read + decode + miss);
                if own[side][i] {
                    price += word;
                }
                let k = u64::from(groups[side][i].count_ones());
                if k > 0 {
                    let scanned = build
                        + stored
                        + n * ((1 + 64 * k) * read + 8 * k * decode + (1 + 2 * k) * miss);
                    price += if copies { scanned.min(word) } else { scanned };
                }
            }
        }
        best = best.min(price);
    }
    best
}

#[test]
fn every_spaced_three_by_three_graph_matches_all_ownership_choices() {
    let coords: Vec<_> = [0, 1, 63]
        .into_iter()
        .flat_map(|i| [1, 9, 63].into_iter().map(move |j| (i, j)))
        .collect();
    for mask in 0..512 {
        let edges: Vec<_> = coords
            .iter()
            .copied()
            .enumerate()
            .filter_map(|(i, v)| ((mask >> i) & 1 == 1).then_some(v))
            .collect();
        let all = masks(&edges);
        for (prices, probes) in [
            (Prices::default(), [[0; 64]; 2]),
            (Prices::default(), [[1; 64]; 2]),
            (
                Prices {
                    page_io: 17,
                    ..Prices::default()
                },
                std::array::from_fn(|s| std::array::from_fn(|i| ((s * 19 + i * 7) % 5) as u16)),
            ),
        ] {
            for copies in [false, true] {
                let choice = Plan::solve(&all, &probes, prices, copies);
                assert_eq!(
                    choice.price,
                    oracle(&edges, &probes, prices, copies),
                    "{mask} {copies}"
                );
                if !copies {
                    assert_eq!(choice.copied, [0, 0]);
                }
                for &(i, j) in &edges {
                    assert_eq!(
                        (choice.owned[0][i] >> j & 1) + (choice.owned[1][j] >> i & 1),
                        1
                    );
                }
            }
        }
    }
}

#[test]
fn dense_extreme_prices_keep_hard_constraints_and_copy_only_hot_residuals() {
    let all = [[u64::MAX; 64]; 2];
    let prices = Prices {
        stored_byte: u16::MAX,
        build_record: u16::MAX,
        read_byte: u16::MAX,
        decode_word: u16::MAX,
        cache_line: u16::MAX,
        page_io: u16::MAX,
    };
    let probes = [[u16::MAX; 64]; 2];
    let choice = Plan::solve(&all, &probes, prices, true);
    assert_eq!(
        choice.copied[0].count_ones() + choice.copied[1].count_ones(),
        64
    );
    assert_eq!(choice.price, choice.cost(&all, &probes, prices));
    let mut probes = [[0; 64]; 2];
    probes[0][1] = u16::MAX;
    probes[1][63] = u16::MAX;
    let choice = Plan::solve(&all, &probes, prices, true);
    assert_eq!(choice.copied[0] & !(1 << 1), 0);
    assert_eq!(choice.copied[1] & !(1 << 63), 0);
}
