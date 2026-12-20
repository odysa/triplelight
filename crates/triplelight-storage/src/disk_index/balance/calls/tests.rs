use super::*;

fn check(gains: &[[u64; 2]]) {
    let mut dp = vec![0];
    let mut entries = Vec::new();
    for (id, &[a, b]) in gains.iter().enumerate() {
        entries.push(record(id as u32, [(a + b, 0), (b, 1), (0, 2)]));
        let mut next = vec![0; dp.len() + 2];
        for (k, &before) in dp.iter().enumerate() {
            for (j, score) in [0, a, a + b].into_iter().enumerate() {
                next[k + j] = next[k + j].max(before + score);
            }
        }
        dp = next;
    }
    for (k, &best) in dp.iter().enumerate() {
        assign(&mut entries, k as u64);
        let mut total = 0;
        let mut score = 0;
        for (id, (entry, &[a, b])) in entries.iter().zip(gains).enumerate() {
            let count = usize::from(choice(entry, id as u32).unwrap());
            total += count;
            score += [0, a, a + b][count];
        }
        assert_eq!((total, score), (k, best), "{gains:?}");
    }
}

#[test]
fn histogram_matches_dynamic_program() {
    for code in 0..9usize.pow(3) {
        let mut v = code;
        let sample = std::array::from_fn::<_, 3, _>(|_| {
            let x = (v % 9) as u64;
            v /= 9;
            [x / 3, x % 3]
        });
        check(&sample);
    }
    check(&[[4, 23], [6, 21], [5, 1], [13, 4], [29, 27], [9, 31]]);
    check(&[[1 << 44, 0], [1 << 39, 1 << 43], [0, 1 << 44], [30, 1]]);
    check(&[[1, 9], [5, 5], [4, 6], [7, 7], [1, 9]]);
    check(&[]);
    assert!(choice(&record(3, [(0, 0); 3]), 4).is_err());
}
