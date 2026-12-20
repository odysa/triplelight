use super::*;

fn menu(seed: usize) -> Menu {
    let mut menu = Menu::default();
    let n = 100 + seed % 401;
    menu.offer(INLINE, n, 0, 0).unwrap();
    menu.offer(WHOLE, 22, 220 + seed % 233, 1).unwrap();
    menu.offer(PREFIX, 70, 90 + seed % 89, 1).unwrap();
    menu.offer(SUFFIX, 80, 80 + seed % 71, 1).unwrap();
    menu.offer(SLICE, 60, 72 + seed % 53, 2).unwrap();
    menu.offer(MERGED, 60, 120 + seed % 53, 1).unwrap();
    menu.offer(FIRST, 49 + seed % 91, 100 + seed % 127, 1)
        .unwrap();
    menu.offer(LAST, 38 + seed % 79, 90 + seed % 71, 1).unwrap();
    menu
}

#[test]
fn all_fields_fit_and_the_price_cache_is_lossless_at_extremes() {
    let mut menu = Menu::default();
    let m = shared::MAX_BYTES;
    menu.offer(INLINE, m, 0, 0).unwrap();
    menu.offer(WHOLE, 24, 2 * m, 1).unwrap();
    menu.offer(PREFIX, m, m, 1).unwrap();
    menu.offer(SUFFIX, m - 1, m - 1, 1).unwrap();
    menu.offer(SLICE, m, 4096, 2).unwrap();
    menu.offer(MERGED, m, 2 * m, 1).unwrap();
    menu.offer(FIRST, m, 2048, 1).unwrap();
    menu.offer(LAST, 36, 0, 0).unwrap();
    let mut entry = menu.pack(u32::MAX).unwrap();
    for price in [0, 1000, u32::MAX] {
        let menu = Menu::unpack(&entry);
        let expected = menu.profile(price, true);
        menu.profile(price, true).cache(&mut entry);
        let actual = Profile::load(&entry, price, true);
        assert_eq!(actual.gains, expected.gains);
        assert_eq!(actual.choices, expected.choices);
        assert_eq!(Menu::unpack(&entry), menu);
    }
    let mut menu = Menu::unpack(&entry);
    menu.offer(FIRST, m, 4096, 1).unwrap();
    assert!(menu.pack(0).is_err());
}

#[test]
fn protected_plans_obey_realized_budgets_across_all_caps() {
    let n = 23;
    let entries: Vec<_> = (0..n)
        .map(|i| menu(i * 951).pack(i as u32).unwrap())
        .collect();
    for rate in [0, 250, 1000, 6000, u32::MAX] {
        for k in 0..=2 * n as u64 {
            let base = solve(&mut entries.clone(), rate, k, false);
            for policy in [Policy::Local, Policy::Price, Policy::Best, Policy::Raw] {
                let mut selected = entries.clone();
                assign(&mut selected, rate, k, policy).unwrap();
                let mut result = Totals::default();
                for (id, entry) in selected.iter().enumerate() {
                    let tag = calls::choice(entry, id as u32).unwrap();
                    let winner = (0..8).find(|&i| Menu::tag(i) == tag).unwrap();
                    result.add(Menu::unpack(&entries[id]).cost(winner));
                }
                assert!(result.score(rate) <= base.score(rate) && result.calls <= k);
                if policy != Policy::Raw {
                    assert!(result.fits(base));
                }
            }
        }
    }
}

#[test]
fn a_scalar_price_can_skip_the_entire_feasible_interval() {
    let base = Totals {
        stored: 6,
        bytes: 12,
        calls: 1,
    };
    let opt = search(1000, base, |p| {
        if p < 500 {
            Totals {
                stored: 4,
                bytes: 13,
                calls: 1,
            }
        } else {
            Totals {
                stored: 7,
                bytes: 7,
                calls: 0,
            }
        }
    });
    assert!(opt.is_none());
}

// The independent Python decoder supplies physical byte charges. Export
// each per-frame choice so it can recompute all three totals separately.
#[test]
#[ignore]
fn replay_guard_menus() {
    use std::{env, fs, hint::black_box, io::Write, path::PathBuf, time::Instant};
    let folder = PathBuf::from(env::var_os("TL_GUARD_MENUS").expect("set TL_GUARD_MENUS"));
    let mut paths: Vec<_> = fs::read_dir(folder)
        .unwrap()
        .map(|f| f.unwrap().path())
        .collect();
    paths.sort();
    let stress = env::var("TL_GUARD_STRESS").ok();
    let mut out = io::BufWriter::new(
        fs::File::create_new(env::var_os("TL_GUARD_RESULTS").expect("set TL_GUARD_RESULTS"))
            .unwrap(),
    );
    writeln!(out, "panel,rate,cap,policy,choices").unwrap();
    for path in paths {
        let panel = path.file_stem().unwrap().to_str().unwrap();
        if stress.is_some() && panel != "wd-all-both" {
            continue;
        }
        let data = fs::read(&path).unwrap();
        assert_eq!(data.len(), 1024 * 40);
        let mut templates = Vec::new();
        for (id, bytes) in data.as_chunks::<40>().0.iter().enumerate() {
            let mut menu = Menu::default();
            for (slot, row) in bytes.as_chunks::<5>().0.iter().enumerate() {
                let stored = u16::from_le_bytes([row[0], row[1]]) as usize;
                let source = u16::from_le_bytes([row[2], row[3]]) as usize;
                if stored != 0 {
                    menu.offer(Menu::tag(slot), stored, source, row[4] as usize)
                        .unwrap();
                }
            }
            templates.push(menu.pack(id as u32).unwrap());
        }
        let n = templates.len();
        if let Some(mode) = &stress {
            let count: usize = env::var("TL_GUARD_FRAMES").unwrap().parse().unwrap();
            assert!((1..=u32::MAX as usize).contains(&count));
            let mut entries = Vec::with_capacity(count);
            for i in 0..count {
                let mut e = templates[i % n];
                e[..4].copy_from_slice(&(i as u32).to_le_bytes());
                entries.push(e);
            }
            let per_k: u64 = env::var("TL_GUARD_CALLS").unwrap().parse().unwrap();
            assert!(per_k <= 2000);
            let cap = count as u64 * per_k / 1000;
            black_box(&entries);
            let start = Instant::now();
            match mode.as_str() {
                "base" => {
                    solve(&mut entries, 1000, cap, false);
                }
                "best" => assign(&mut entries, 1000, cap, Policy::Best).unwrap(),
                "directory" => (),
                _ => panic!("invalid stress mode"),
            }
            black_box(&entries);
            eprintln!(
                "guard_stress,{mode},{count},{cap},{}",
                start.elapsed().as_nanos()
            );
            return;
        }
        for rate in [0, 250, 500, 1000, 2000, 6000] {
            for cap in [n / 2, n, 2 * n].map(|v| v as u64) {
                let mut base = templates.clone();
                solve(&mut base, rate, cap, false);
                let codes: String = base
                    .iter()
                    .map(|e| char::from(b'0' + (e[22] & 7)))
                    .collect();
                writeln!(out, "{panel},{rate},{cap},base,{codes}").unwrap();
                for policy in [Policy::Local, Policy::Price, Policy::Best, Policy::Raw] {
                    let mut entries = templates.clone();
                    assign(&mut entries, rate, cap, policy).unwrap();
                    let codes: String = entries
                        .iter()
                        .enumerate()
                        .map(|(id, e)| {
                            let tag = calls::choice(e, id as u32).unwrap();
                            let i = (0..8).find(|&i| Menu::tag(i) == tag).unwrap();
                            char::from(b'0' + i as u8)
                        })
                        .collect();
                    writeln!(out, "{panel},{rate},{cap},{policy:?},{codes}").unwrap();
                }
            }
        }
    }
    out.flush().unwrap();
}
