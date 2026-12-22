use super::*;
use std::io::Read;

fn request(command: &str) -> Request {
    Request::parse(&command.split(' ').map(str::to_string).collect::<Vec<_>>()).unwrap()
}

fn bytes(rows: &[Triple]) -> Vec<u8> {
    rows.iter()
        .flatten()
        .flat_map(|v| v.to_le_bytes())
        .collect()
}

struct Chunked<'a>(&'a [u8]);

impl Read for Chunked<'_> {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        let n = buf.len().min(3);
        self.0.read(&mut buf[..n])
    }
}

#[test]
fn rejects_hostile_declarations_before_allocating() {
    for cmd in [
        "ops x 3 123 * 1 full",
        "spo x 3 123 0 1 full",
        "spo x 3 123 * 0 full",
        "spo x 3 123 * 2,2 full",
        "spo x 3 123 * 2,1 full",
        "spo x 3 123 * 1, full",
        "spo x 3 123 * 1,4 page",
        "spo x 3 123 * 1048577 full",
        "spo x 3 123 * 1 full typo",
        "pso x 3 123 18446744073709551616 1 full",
        "spo x 4294967296 123 * 1 full",
    ] {
        let args = cmd.split(' ').map(str::to_string).collect::<Vec<_>>();
        assert!(Request::parse(&args).is_err(), "{cmd}");
    }
    let mut req = request("pso x 4294967295 1 18446744073709551615 1048576 page measure");
    assert!(req.measure);
    assert!(req.budget(1).is_err());
    req.grant = 35 << 20;
    assert!(req.budget(1).is_err());
    req.grant += 1;
    assert_eq!(req.budget(1).unwrap().scratch, 0);
    assert!(req.budget(usize::MAX).is_err());
}

#[test]
fn physical_pages_validate_scope_order_eof_and_complete_tail() {
    let rows = [
        [0, 0, 0],
        [1, 1, 0],
        [1, 1, u64::MAX],
        [1, 2, 0],
        [u64::MAX, 0, 0],
    ];
    let raw = bytes(&rows);
    let req = request("pso image 5 9999999 1 1,2 full");
    let oracle = Oracle::load(&req, &mut Chunked(&raw)).unwrap();
    assert_eq!(oracle.matches, 3);
    assert_eq!(oracle.page(2), &rows[1..3]);
    for n in 0..raw.len() {
        assert!(Oracle::load(&req, &mut &raw[..n]).is_err());
    }
    let mut corrupt = raw.clone();
    corrupt.push(0);
    assert!(Oracle::load(&req, &mut corrupt.as_slice()).is_err());
    let mut unsorted = rows;
    unsorted.swap(3, 4);
    assert!(Oracle::load(&req, &mut bytes(&unsorted).as_slice()).is_err());
    unsorted[4] = unsorted[3];
    assert!(Oracle::load(&req, &mut bytes(&unsorted).as_slice()).is_err());
    let req = request("pso image 5 9999999 1 1,2 page");
    assert!(Oracle::load(&req, &mut &raw[..48]).is_err());
    assert!(Oracle::load(&req, &mut &raw[24..72]).is_ok());
    assert!(Oracle::load(&req, &mut &raw[24..73]).is_err());
    let req = request("spo image 0 9999999 * 1 full");
    assert_eq!(Oracle::load(&req, &mut &[][..]).unwrap().matches, 0);
}

#[test]
fn independent_comparison_detects_incorrect_keys_and_all_guarded_ledgers() {
    let mut rows = Vec::new();
    for s in 0..1024 {
        rows.push([s, 0, s]);
        rows.push([s, 0, 1_000_000 + s]);
        if s % 2 == 0 {
            rows.push([s, u64::MAX, s]);
        }
    }
    let index = Relation::construct(&rows, 0);
    let req = request("pso image 2560 9999999 0 1,63,257,2048,2050 full proof");
    let mut keys = rows.iter().map(|&[s, p, o]| [p, s, o]).collect::<Vec<_>>();
    keys.sort_unstable();
    for mismatch in [false, true] {
        if mismatch {
            keys[5][2] += 1;
        }
        let oracle = Oracle::load(&req, &mut bytes(&keys).as_slice()).unwrap();
        let panel = Panel {
            index: &index,
            request: &req,
            oracle: &oracle,
            scratch: 1 << 20,
        };
        if !mismatch {
            for slot in 0..req.limits.len() {
                assert_eq!(panel.round(slot, 0).unwrap(), panel.round(slot, 1).unwrap());
            }
        }
        for &limit in &req.limits {
            if mismatch && limit > 5 {
                for arm in 0..ARMS.len() {
                    assert!(panel.run(limit, arm).is_err());
                }
                continue;
            }
            let mut entries = [Receipt::default(); ARMS.len()];
            for (arm, entry) in entries.iter_mut().enumerate() {
                let (r, timer) = panel.run(limit, arm).unwrap();
                assert_eq!(timer, [0, 0]);
                *entry = r;
            }
            assert!(panel.verify(limit, &entries).is_ok());
            entries[1].trace[13] = 0;
            entries[1].trace[15] = 1;
            assert!(panel.verify(limit, &entries).is_err());
        }
    }
}

#[test]
fn supports_process_cpu_clock_without_timing_a_workload() {
    let _ = Timer::start(true).unwrap().elapsed().unwrap();
    assert_eq!(Timer::start(false).unwrap().elapsed().unwrap(), [0, 0]);
}
