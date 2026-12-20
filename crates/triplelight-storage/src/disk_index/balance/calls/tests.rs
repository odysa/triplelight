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

/// Python supplies verified marginal gains and the optimal value of
/// every budget, derived separately from the original action menus.
#[test]
#[ignore]
fn replay_call_allocations() {
    use std::{env, fs, hint::black_box, time::Instant};

    let bytes = fs::read(env::var_os("TL_CALL_SAMPLE").expect("set TL_CALL_SAMPLE")).unwrap();
    let (words, tail) = bytes.as_chunks::<8>();
    assert!(tail.is_empty());
    let n = u64::from_le_bytes(words[0]) as usize;
    assert_eq!(words.len(), 4 * n + 2);
    assert!((1..=1024).contains(&n));
    let mode = env::var("TL_CALL_CONTROL").unwrap();
    let size: usize = env::var("TL_CALL_FRAMES").unwrap().parse().unwrap();
    assert!((1..=u32::MAX as usize).contains(&size));
    let mut directory = Vec::with_capacity(size);
    for i in 0..size {
        let at = 1 + 2 * (i % n);
        let a = u64::from_le_bytes(words[at]);
        let b = u64::from_le_bytes(words[at + 1]);
        directory.push(record(i as u32, [(a + b, 0), (b, 1), (0, 2)]));
    }
    black_box(&directory);
    let start = Instant::now();
    let mut verified = 0;
    match mode.as_str() {
        "verify" => {
            assert_eq!(size, n);
            for (k, expected) in words[1 + 2 * n..].iter().enumerate() {
                assign(&mut directory, k as u64);
                let mut units = 0;
                let mut score = 0;
                for (id, entry) in directory.iter().enumerate() {
                    let used = usize::from(choice(entry, id as u32).unwrap());
                    units += used;
                    score += gains(entry)[..used].iter().sum::<u64>();
                }
                assert_eq!((units, score), (k, u64::from_le_bytes(*expected)));
                verified += 1;
            }
        }
        "assign" => assign(&mut directory, size as u64),
        "directory" => {}
        _ => panic!("expected verify, assign or directory"),
    }
    black_box(&directory);
    let elapsed = start.elapsed().as_nanos();
    let units = directory
        .iter()
        .map(|entry| usize::from(entry[23]))
        .sum::<usize>();
    if mode != "verify" {
        assert_eq!(units, if mode == "assign" { size } else { 0 });
    }
    eprintln!("TL_CALL_RESULT {size} {verified} {units} {elapsed}");
}
