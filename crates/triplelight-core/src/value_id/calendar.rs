//! A mixed-radix ordinal with gaps for short months, followed by a
//! microsecond-of-day. Even 19,999 × 12 × 31 × DAY fits in 60 bits.
//! The supported years avoid year zero, whose meaning varies by XSD version.

pub(super) const DAY: u64 = 86_400_000_000;
const OFFSET: i32 = 9999;

fn digits(bytes: &[u8]) -> Option<u64> {
    bytes.iter().try_fold(0, |n, &b| {
        b.is_ascii_digit().then(|| n * 10 + u64::from(b - b'0'))
    })
}

fn exists(year: i32, month: u64, day: u64) -> bool {
    let last = match month {
        4 | 6 | 9 | 11 => 30,
        2 if year % 4 != 0 || year % 100 == 0 && year % 400 != 0 => 28,
        2 => 29,
        1..=12 => 31,
        _ => return false,
    };
    year != 0 && (1..=last).contains(&day)
}

pub(super) fn encode(text: &str, timed: bool) -> Option<u64> {
    let bytes = text.strip_prefix('-').unwrap_or(text).as_bytes();
    let date = bytes.get(..10)?;
    if date[4] != b'-' || date[7] != b'-' {
        return None;
    }
    let y = digits(&date[..4])? as i32;
    let year = if text.starts_with('-') { -y } else { y };
    let month = digits(&date[5..7])?;
    let day = digits(&date[8..])?;
    if !exists(year, month, day) {
        return None;
    }
    let ordinal = ((year + OFFSET) as u64 * 12 + month - 1) * 31 + day - 1;
    if !timed {
        return (bytes.len() == 10).then_some(ordinal);
    }

    let clock = bytes.get(10..19)?;
    if clock[0] != b'T' || clock[3] != b':' || clock[6] != b':' {
        return None;
    }
    let hour = digits(&clock[1..3])?;
    let minute = digits(&clock[4..6])?;
    let second = digits(&clock[7..9])?;
    if hour >= 24 || minute >= 60 || second >= 60 {
        return None;
    }
    let micros = match &bytes[19..] {
        [] => 0,
        [b'.', f @ ..] if (1..=6).contains(&f.len()) && !f.ends_with(b"0") => {
            digits(f)? * 10u64.pow(6 - f.len() as u32)
        }
        _ => return None,
    };
    Some(ordinal * DAY + ((hour * 60 + minute) * 60 + second) * 1_000_000 + micros)
}

pub(super) fn parts(ordinal: u64) -> Option<(i32, u64, u64)> {
    if ordinal >= 19_999 * 12 * 31 {
        return None;
    }
    let year = (ordinal / (12 * 31)) as i32 - OFFSET;
    let month = ordinal / 31 % 12 + 1;
    let day = ordinal % 31 + 1;
    exists(year, month, day).then_some((year, month, day))
}

pub(super) fn valid(ordinal: u64) -> bool {
    parts(ordinal).is_some()
}

pub(super) fn decode(payload: u64, timed: bool) -> Option<String> {
    use std::fmt::Write;
    let (year, month, day) = parts(if timed { payload / DAY } else { payload })?;
    let sign = if year < 0 { "-" } else { "" };
    let mut text = format!("{sign}{:04}-{month:02}-{day:02}", year.abs());
    if timed {
        let seconds = payload % DAY / 1_000_000;
        write!(
            text,
            "T{:02}:{:02}:{:02}",
            seconds / 3600,
            seconds / 60 % 60,
            seconds % 60
        )
        .unwrap();
        let micros = payload % 1_000_000;
        if micros > 0 {
            write!(text, ".{micros:06}").unwrap();
            while text.ends_with('0') {
                text.pop();
            }
        }
    }
    Some(text)
}
