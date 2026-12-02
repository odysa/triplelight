//! L1 stage 1: canonical timezone-free `xsd:date` as an inline typed ID (tag 5), frozen in #182.
//! See `deliverables/nextgen/L1-encoding.md`. Pure functions of the lexical form: no dictionary, no thread state.
//!
//! The canonical N-Triples byte classifier (Ion, #186) calls `date_id` on the lexical form once it has matched the
//! datatype IRI exactly; the dictionary output paths call `date_text` to decode before any block lookup.

/// Kind tag for canonical `xsd:date` IDs (top 4 bits of a `TermId`).
pub const TAG_DATE: u64 = triplelight_core::model::id_tag::DATE;
const TAG_SHIFT: u32 = 60;
const PAYLOAD_MASK: u64 = (1 << TAG_SHIFT) - 1;
/// Days from 0001-01-01 to 9999-12-31.
pub const MAX_DAYS: u64 = 3_652_058;
pub const XSD_DATE: &str = "http://www.w3.org/2001/XMLSchema#date";

/// Prefix written to CURRENT by stores whose dictionary uses typed IDs; older binaries refuse such stores.
pub const TYPED_ID_FENCE: &str = "typedid-1 ";

// Days since 1970-01-01 for a proleptic Gregorian date (H. Hinnant's algorithm), valid for all years used here.
fn days_from_civil(y: i64, m: u32, d: u32) -> i64 {
    let y = if m <= 2 { y - 1 } else { y };
    let era = y.div_euclid(400);
    let yoe = y - era * 400;
    let mp = (m as i64 + 9) % 12;
    let doy = (153 * mp + 2) / 5 + d as i64 - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146_097 + doe - 719_468
}

fn civil_from_days(z: i64) -> (i64, u32, u32) {
    let z = z + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = (doy - (153 * mp + 2) / 5 + 1) as u32;
    let m = if mp < 10 { mp + 3 } else { mp - 9 } as u32;
    (yoe + era * 400 + (m <= 2) as i64, m, d)
}

const EPOCH_0001: i64 = -719_162; // days_from_civil(1, 1, 1)

fn is_leap(y: i64) -> bool { y % 4 == 0 && (y % 100 != 0 || y % 400 == 0) }

fn month_days(y: i64, m: u32) -> u32 {
    match m {
        2 if is_leap(y) => 29,
        2 => 28,
        4 | 6 | 9 | 11 => 30,
        _ => 31,
    }
}

fn digits(b: &[u8]) -> Option<u32> {
    b.iter().try_fold(0u32, |acc, &c| c.is_ascii_digit().then(|| acc * 10 + (c - b'0') as u32))
}

/// The tag-5 ID for a lexical form, if it is a canonical `xsd:date` in 0001..=9999 (`^\d{4}-\d{2}-\d{2}$`, a real
/// calendar day). Anything else (sign, 5-digit year, timezone, `2007-1-1`, 1900-02-29) returns `None` and stays a
/// dictionary literal. The format is fixed-width, so a valid parse always re-encodes to the same bytes.
pub fn date_id(lex: &[u8]) -> Option<u64> {
    if lex.len() != 10 || lex[4] != b'-' || lex[7] != b'-' {
        return None;
    }
    let (y, m, d) = (digits(&lex[0..4])? as i64, digits(&lex[5..7])?, digits(&lex[8..10])?);
    if y == 0 || !(1..=12).contains(&m) || d == 0 || d > month_days(y, m) {
        return None;
    }
    let days = (days_from_civil(y, m, d) - EPOCH_0001) as u64;
    debug_assert!(days <= MAX_DAYS);
    Some((TAG_DATE << TAG_SHIFT) | days)
}

pub fn is_date_id(id: u64) -> bool { id >> TAG_SHIFT == TAG_DATE }

/// Decodes a tag-5 ID to `(year, month, day)`: the executor's fast accessor, no dictionary access.
pub fn date_parts(id: u64) -> Option<(u16, u8, u8)> {
    let days = id & PAYLOAD_MASK;
    if !is_date_id(id) || days > MAX_DAYS {
        return None;
    }
    let (y, m, d) = civil_from_days(days as i64 + EPOCH_0001);
    Some((y as u16, m as u8, d as u8))
}

/// Appends the canonical lexical form (`YYYY-MM-DD`) of a tag-5 ID; the datatype is always `XSD_DATE`.
pub fn write_date(id: u64, out: &mut Vec<u8>) -> bool {
    let Some((y, m, d)) = date_parts(id) else { return false };
    fn put(out: &mut Vec<u8>, mut v: u32, w: usize) {
        let s = out.len();
        out.resize(s + w, b'0');
        for c in out[s..].iter_mut().rev() {
            *c = b'0' + (v % 10) as u8;
            v /= 10;
        }
    }
    put(out, y as u32, 4);
    out.push(b'-');
    put(out, m as u32, 2);
    out.push(b'-');
    put(out, d as u32, 2);
    true
}

/// The term of a tag-5 ID, decoded without the dictionary: calls `f` with the canonical `YYYY-MM-DD` typed
/// `xsd:date` and returns true, or returns false if `id` is not a valid tag-5 ID. No allocation (the output paths call
/// this per row).
pub fn with_date_term(id: u64, f: &mut dyn FnMut(triplelight_rdf::TermRef<'_>)) -> bool {
    let Some((y, m, d)) = date_parts(id) else { return false };
    let mut lex = *b"0000-00-00";
    for (range, mut v) in [(0..4, y as u32), (5..7, m as u32), (8..10, d as u32)] {
        for c in lex[range].iter_mut().rev() {
            *c = b'0' + (v % 10) as u8;
            v /= 10;
        }
    }
    let lex = std::str::from_utf8(&lex).expect("ASCII digits");
    f(triplelight_rdf::LiteralRef::new_typed_literal(lex, triplelight_rdf::vocab::xsd::DATE).into());
    true
}

/// Splits CURRENT's contents into (uses typed IDs, rest without the fence). Without the fence the classifier stays
/// off for this store, so a `.v4` store keeps its dictionary IDs and no term gets two IDs.
pub fn strip_fence(current: &str) -> (bool, &str) {
    match current.strip_prefix(TYPED_ID_FENCE) {
        Some(rest) => (true, rest),
        None => (false, current),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn text(id: u64) -> String {
        let mut v = Vec::new();
        assert!(write_date(id, &mut v));
        String::from_utf8(v).unwrap()
    }

    #[test]
    fn boundaries_and_leap_days() {
        assert_eq!(date_id(b"0001-01-01"), Some(TAG_DATE << 60));
        assert_eq!(date_id(b"9999-12-31"), Some((TAG_DATE << 60) | MAX_DAYS));
        for s in ["0001-01-01", "9999-12-31", "2000-02-29", "2007-01-01", "1970-01-01", "0400-02-29"] {
            assert_eq!(text(date_id(s.as_bytes()).unwrap()), s);
        }
        assert_eq!(date_id(b"1900-02-29"), None);
        assert_eq!(date_id(b"2001-04-31"), None);
    }

    #[test]
    fn non_canonical_forms_stay_in_the_dictionary() {
        for s in ["2007-1-1", "+2007-01-01", "-0001-01-01", "10000-01-01", "2007-01-01Z", "0000-01-01", "2007-13-01",
                  "2007-00-10", "2007-01-00", "2007/01/01", " 2007-01-01"] {
            assert_eq!(date_id(s.as_bytes()), None, "{s}");
        }
    }

    #[test]
    fn id_order_is_date_order_and_round_trips_every_day() {
        let mut prev = None;
        let mut buf = Vec::new();
        for days in 0..=MAX_DAYS {
            let id = (TAG_DATE << 60) | days;
            buf.clear();
            assert!(write_date(id, &mut buf));
            assert_eq!(date_id(&buf), Some(id));
            if let Some(p) = prev { assert!(p < buf, "lexical order equals ID order"); }
            prev = Some(buf.clone());
        }
    }

    #[test]
    fn other_tags_and_out_of_range_payloads_do_not_decode() {
        assert_eq!(date_parts(3 << 60), None);
        assert_eq!(date_parts((TAG_DATE << 60) | (MAX_DAYS + 1)), None);
    }

    #[test]
    fn terms_decode_without_the_dictionary() {
        let id = date_id(b"2007-01-31").unwrap();
        let mut seen = None;
        assert!(with_date_term(id, &mut |t| seen = Some(t.to_string())));
        assert_eq!(seen.as_deref(), Some("\"2007-01-31\"^^<http://www.w3.org/2001/XMLSchema#date>"));
        assert!(!with_date_term(3 << 60, &mut |_| panic!("not a date")));
    }

    #[test]
    fn fence() {
        assert_eq!(strip_fence("typedid-1 SNAP-000042"), (true, "SNAP-000042"));
        assert_eq!(strip_fence("SNAP-000042"), (false, "SNAP-000042"));
    }
}
