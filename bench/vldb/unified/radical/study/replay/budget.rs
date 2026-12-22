//! A preflight for known, protected ordinary reverse images. The header
//! probe plans resources only. Full decoding remains mandatory.
use super::invalid;
use std::fs::File;
use std::io::{self, Read, Seek, SeekFrom};

#[derive(Debug)]
pub(super) struct Plan {
    bytes: u64,
    headers: usize,
    n: usize,
    opens: usize,
    scan: usize,
    available: u64,
    scan_limit: usize,
}

fn growth(n: usize) -> usize {
    if n == 0 {
        0
    } else {
        n.max(4).next_power_of_two()
    }
}

fn u64_at(data: &[u8]) -> u64 {
    u64::from_le_bytes(data[..8].try_into().unwrap())
}

// Extent of the strictly ordered subject interval index, in addition
// to the file columns. Each active interval has a distinct length,
// so a depth d requires at least d(d+1)/2 rows in a valid image.
fn interval_space(s: usize, h: usize, n: usize) -> usize {
    if h == 0 {
        return 0;
    }
    let mut d = 0usize;
    while d < h.min(s) && (d + 1) * (d + 2) / 2 <= n {
        d += 1;
    }
    let width = (usize::BITS - (s.max(h) - 1).leading_zeros()) as usize;
    let packed = 8 * (h * width).div_ceil(64);
    8 * h + packed.max(24 * growth(d))
}

fn sweep(n: usize, s: usize, c: usize, d: usize, cap: usize, limit: usize) -> usize {
    let k = d.min(n - c);
    let route = (4 * c).min(8 * d + 4 * (c.div_ceil(4096) + c.min(4096)));
    if 4 * s < 16 * k && 4 * s <= limit {
        (4 * s).max(route + 16 * k.min(cap))
    } else {
        route + 16 * k
    }
}

impl Plan {
    pub fn inspect(
        file: &mut File,
        available: u64,
        scan_limit: usize,
        cap: usize,
    ) -> io::Result<Self> {
        if usize::BITS != 64 || !(1..=1 << 20).contains(&cap) {
            return Err(invalid("unsupported target or star cap"));
        }
        let bytes = file.metadata()?.len();
        file.rewind()?;
        let mut header = [0u8; 16];
        file.read_exact(&mut header)?;
        if &header[..3] != b"TLR" || !matches!(&header[4..8], b"D003" | b"D006") {
            return Err(invalid("expected ordinary reverse image"));
        }
        let extra = match header[3] {
            b'A' => 0,
            b'B' => 1,
            b'C' => 2,
            _ => return Err(invalid("unknown predicate layout")),
        };
        let n = u64_at(&header[8..]) as usize;
        if n > u32::MAX as usize {
            return Err(invalid("excess rows"));
        }
        let mut columns = [0usize; 15];
        let mut at = 16u64;
        for count in &mut columns[..13 + extra] {
            file.seek(SeekFrom::Start(at))?;
            let mut field = [0u8; 17];
            file.read_exact(&mut field)?;
            let len = u64_at(&field);
            let width = field[16] as u64;
            if len > n as u64 + 1 || width > 64 {
                return Err(invalid("invalid packed extent"));
            }
            *count = len as usize;
            at += 17 + 8 * (len * width).div_ceil(64);
            if at > bytes {
                return Err(invalid("truncated payload"));
            }
        }
        let d = columns[4 + extra];
        let p = columns[3];
        if (extra == 0 && p != d)
            || (extra > 0 && (p > d || (p == 0) != (d == 0) || columns[4] != p + 1))
            || (extra == 2 && columns[5] != d.div_ceil(512))
        {
            return Err(invalid("invalid predicate counts"));
        }
        let [s, starts, lengths] = [columns[0], columns[1], columns[2]];
        let [label_end, c, links, op, head_end, words, prefix, previous]: [usize; 8] =
            columns[5 + extra..13 + extra].try_into().unwrap();
        let h = head_end
            .checked_sub(1)
            .ok_or_else(|| invalid("no head sentinel"))?;
        if at != bytes
            || s > n
            || c > n
            || d > c
            || h > c
            || (n > 0 && (s == 0 || d == 0 || h == 0))
            || d != op
            || label_end != d + 1
            || starts != lengths
            || starts != links
            || (if starts == 0 { h != s } else { starts != h })
            || words != c.div_ceil(64)
            || prefix != words
            || previous > 2 * c / 17
        {
            return Err(invalid("inconsistent column counts"));
        }
        let ready = if h == c {
            0
        } else if d < c {
            20 * words
        } else {
            8 * words
        };
        let opens = interval_space(s, starts, n).max(8 * words).max(ready);
        let scan = sweep(n, s, c, d, cap, scan_limit);
        file.rewind()?;
        Ok(Self {
            bytes,
            headers: 16 + 17 * (13 + extra),
            n,
            opens,
            scan,
            available,
            scan_limit,
        })
    }
    fn descriptor(&self) -> u64 {
        if self.headers > 237 {
            4096
        } else {
            0
        }
    }
    fn permitted(&self, spo: bool) -> bool {
        let need = self.opens.max(if spo { self.scan } else { 0 });
        (!spo || self.scan <= self.scan_limit)
            && self.bytes + need as u64 + self.descriptor() <= self.available
    }
    pub fn announce(&self) {
        if self.descriptor() != 0 {
            println!("catalog_extra={}", self.descriptor());
        }
        println!("headers={} image={} rows={} open_extra={} sweep_extra={} allow_spo={} allow_pos={} allow_ops={}",self.headers,self.bytes,self.n,self.opens,self.scan,usize::from(self.permitted(true)),usize::from(self.permitted(false)),usize::from(self.permitted(false)));
    }
    pub fn admit(&self, spo: bool) -> io::Result<(u64, usize, usize)> {
        if self.permitted(spo) {
            Ok((self.bytes, self.n, self.scan))
        } else {
            Err(io::Error::new(
                io::ErrorKind::Unsupported,
                "verification exceeds inventory",
            ))
        }
    }
}
