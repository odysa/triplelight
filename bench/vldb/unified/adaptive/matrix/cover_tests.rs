use super::{select, Cover, Prices, Runs, Sink};

/// Check feasibility directly from the two list readers. This oracle
/// never inspects the exceptional shape table or the cut graph.
fn probes(
    lists: &[Vec<Vec<u64>>; 2],
    plan: &[Vec<bool>; 2],
    visits: &[[u16; 6]; 2],
) -> Option<u64> {
    let mut count = 0;
    for side in 0..2 {
        for (i, list) in lists[side].iter().enumerate() {
            if plan[side][i / 2] {
                continue;
            }
            for group in list.chunk_by(|a, b| a / 2 == b / 2) {
                if let &[j] = group {
                    let pair = j as usize / 2;
                    let direct = plan[1 - side][pair];
                    let hit = lists[1 - side][2 * pair].iter().any(|&k| {
                        if direct {
                            k == i as u64
                        } else {
                            k / 2 == (i / 2) as u64
                        }
                    });
                    if hit != (j % 2 == 0) {
                        return None;
                    }
                    count += u64::from(visits[side][i]);
                }
            }
        }
    }
    Some(count)
}

#[test]
fn compare_cut_to_concrete_readers_and_serialized_lengths() {
    for trial in 0..4096u64 {
        let mut state = trial + 1;
        let mut random = || {
            state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
            state >> 32
        };
        let dims = [5 + (trial % 2) as usize, 5 + (trial / 2 % 2) as usize];
        let mut lists = dims.map(|n| vec![vec![]; n]);
        let mut edges = vec![];
        for i in 0..dims[0] {
            for j in 0..dims[1] {
                if i % dims[1] == j || j % dims[0] == i || random() % 17 < trial % 16 {
                    lists[0][i].push(j as u64);
                    lists[1][j].push(i as u64);
                    edges.push([i as u32, j as u32]);
                }
            }
        }
        let starts = lists.each_ref().map(|rows| {
            let mut offset = 0;
            rows.iter()
                .map(|list| {
                    let a = offset;
                    offset += list.len();
                    a
                })
                .collect::<Vec<_>>()
        });
        let labels = lists.each_ref().map(|rows| rows.concat());
        let visits =
            std::array::from_fn(|_| std::array::from_fn(|_| (random() % (trial % 7 + 1)) as u16));
        let prices = Prices {
            stored_byte: (1 + random() % 64) as u16,
            build_record: (random() % 19) as u16,
            read_byte: 3,
            decode_word: 5,
            cache_line: 17,
            page_io: 11,
        };
        let price = |plan: &[Vec<bool>; 2]| {
            let n = probes(&lists, plan, &visits)?;
            let cover = Cover(std::array::from_fn(|s| {
                Runs::build(&plan[s], &starts[s], &labels[s])
            }));
            let mut sink = Sink::new(None).unwrap();
            cover.save(&mut sink).unwrap();
            let size = sink.finish().unwrap();
            let bytes = size.replicas + size.navigation;
            let records = size.navigation / 12;
            Some(
                bytes * u64::from(prices.stored_byte)
                    + records * u64::from(prices.build_record)
                    + n * (7 * 3 + 5 + 17 + 11),
            )
        };
        let expected = (0..64usize)
            .filter_map(|code| {
                let plan =
                    std::array::from_fn(|s| (0..3).map(|j| code >> (3 * s + j) & 1 == 1).collect());
                price(&plan)
            })
            .min()
            .unwrap();
        let actual = select(&edges, &starts, prices, |s, i| visits[s][i]);
        assert_eq!(price(&actual), Some(expected), "trial {trial}");
    }
}
