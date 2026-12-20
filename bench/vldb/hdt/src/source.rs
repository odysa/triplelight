//! One N-Triples row in the HDT dictionary's byte representation. Preserve
//! lexical spelling, including noncanonical IRIs, datatype and language case.
//! Only decode N-Triples escapes. Semantic RDF validation would change which
//! raw source terms can be compared against the original HDT dictionary.
use std::{io, ops::Range};
use triplelight_rdf::BlankNodeRef;

fn invalid(message: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, message)
}

// A later field may grow the scratch buffer. Resolve offsets only after
// all three fields have been read.
enum Field<'a> {
    Raw(&'a [u8]),
    Decoded(Range<usize>),
}

pub(super) fn parse<'a>(line: &'a [u8], scratch: &'a mut Vec<u8>) -> io::Result<[&'a [u8]; 3]> {
    scratch.clear();
    let line = line.strip_suffix(b"\n").unwrap_or(line);
    let line = line.strip_suffix(b"\r").unwrap_or(line);
    let mut rest = spaces(std::str::from_utf8(line).map_err(|_| invalid("invalid source UTF-8"))?);
    let s = resource(&mut rest, scratch)?;
    rest = separator(rest)?;
    let p = iri(&mut rest, scratch)?;
    rest = separator(rest)?;
    let o = if rest.starts_with('"') {
        literal(&mut rest, scratch)?
    } else {
        resource(&mut rest, scratch)?
    };
    let tail = spaces(rest)
        .strip_prefix('.')
        .ok_or_else(|| invalid("expected a terminating dot"))?;
    let tail = spaces(tail);
    if !tail.is_empty() {
        if !tail.starts_with('#') {
            return Err(invalid("trailing source fields"));
        }
        check_line(tail.as_bytes())?;
    }
    Ok([s, p, o].map(|field| match field {
        Field::Raw(bytes) => bytes,
        Field::Decoded(range) => &scratch[range],
    }))
}

fn spaces(mut input: &str) -> &str {
    while matches!(input.as_bytes().first(), Some(b' ' | b'\t')) {
        input = &input[1..];
    }
    input
}

// IRI and blank-node framing already reject these bytes. Only literals
// and trailing comments need an additional scan.
fn check_line(bytes: &[u8]) -> io::Result<()> {
    if bytes.contains(&b'\n') || bytes.contains(&b'\r') || bytes.contains(&0) {
        return Err(invalid("embedded row break or NUL"));
    }
    Ok(())
}

fn separator(input: &str) -> io::Result<&str> {
    let rest = spaces(input);
    if rest.len() == input.len() {
        return Err(invalid("missing source field separator"));
    }
    Ok(rest)
}

fn resource<'a>(input: &mut &'a str, scratch: &mut Vec<u8>) -> io::Result<Field<'a>> {
    if !input.starts_with("_:") {
        return iri(input, scratch);
    }
    let end = input.find([' ', '\t', '#']).unwrap_or(input.len());
    let token = &input[..end];
    let blank = token.strip_suffix('.').unwrap_or(token);
    BlankNodeRef::new(&blank[2..]).map_err(|_| invalid("invalid blank label"))?;
    *input = &input[blank.len()..];
    Ok(Field::Raw(blank.as_bytes()))
}

fn iri_body<'a>(input: &mut &'a str) -> io::Result<&'a [u8]> {
    let (body, rest) = input
        .strip_prefix('<')
        .and_then(|s| s.split_once('>'))
        .ok_or_else(|| invalid("expected a bracketed IRI"))?;
    let bytes = body.as_bytes();
    // A branchless reduction lets the compiler check many bytes at once.
    let malformed = bytes.iter().fold(false, |seen, &b| {
        seen | (b <= b' ') | (b == b'<') | (b == b'"')
    });
    if bytes.is_empty() || malformed {
        return Err(invalid("invalid IRI framing"));
    }
    *input = rest;
    Ok(bytes)
}

fn check_iri(bytes: &[u8]) -> io::Result<()> {
    if bytes.starts_with(b"_:") || bytes.starts_with(b"\"") {
        return Err(invalid("ambiguous HDT IRI prefix"));
    }
    Ok(())
}

fn iri<'a>(input: &mut &'a str, scratch: &mut Vec<u8>) -> io::Result<Field<'a>> {
    let raw = iri_body(input)?;
    if !raw.contains(&b'\\') {
        check_iri(raw)?;
        return Ok(Field::Raw(raw));
    }
    let start = scratch.len();
    decode(raw, false, scratch)?;
    check_iri(&scratch[start..])?;
    Ok(Field::Decoded(start..scratch.len()))
}

fn literal<'a>(input: &mut &'a str, scratch: &mut Vec<u8>) -> io::Result<Field<'a>> {
    let original = *input;
    let mut end = 1;
    loop {
        let quote = original[end..]
            .find('"')
            .ok_or_else(|| invalid("unclosed source literal"))?;
        let before = &original.as_bytes()[end..end + quote];
        end += quote + 1;
        if before
            .iter()
            .rev()
            .take_while(|&&b| b == b'\\')
            .count()
            .is_multiple_of(2)
        {
            break;
        }
    }
    check_line(&original.as_bytes()[..end])?;
    *input = &original[end..];
    let mut datatype = None;
    if let Some(lang) = input.strip_prefix('@') {
        // Check token framing only. Do not validate BCP 47 or fold case.
        let len = lang
            .bytes()
            .take_while(|b| b.is_ascii_alphanumeric() || *b == b'-')
            .count();
        let mut parts = lang[..len].split('-');
        let first = parts.next().unwrap();
        if first.is_empty()
            || !first.bytes().all(|b| b.is_ascii_alphabetic())
            || parts.any(str::is_empty)
        {
            return Err(invalid("invalid language suffix"));
        }
        *input = &lang[len..];
    } else if let Some(typed) = input.strip_prefix("^^") {
        *input = typed;
        datatype = Some(iri_body(input)?);
    }
    let raw = &original.as_bytes()[..original.len() - input.len()];
    if !raw.contains(&b'\\') {
        if let Some(iri) = datatype {
            check_iri(iri)?;
        }
        return Ok(Field::Raw(raw));
    }
    let start = scratch.len();
    decode(&raw[..end], true, scratch)?;
    if let Some(iri) = datatype {
        scratch.extend_from_slice(b"^^<");
        let offset = scratch.len();
        decode(iri, false, scratch)?;
        let datatype = &scratch[offset..];
        check_iri(datatype)?;
        // The last quote in an HDT literal terminates its lexical value.
        // A Unicode escape must not introduce a second possible boundary.
        if datatype.contains(&b'"') {
            return Err(invalid("ambiguous HDT datatype delimiter"));
        }
        scratch.push(b'>');
    } else {
        scratch.extend_from_slice(&raw[end..]);
    }
    Ok(Field::Decoded(start..scratch.len()))
}

fn decode(mut raw: &[u8], literal: bool, out: &mut Vec<u8>) -> io::Result<()> {
    while let Some(i) = raw.iter().position(|&b| b == b'\\') {
        out.extend_from_slice(&raw[..i]);
        let kind = *raw.get(i + 1).ok_or_else(|| invalid("truncated escape"))?;
        raw = &raw[i + 2..];
        if matches!(kind, b'u' | b'U') {
            let n = if kind == b'u' { 4 } else { 8 };
            let digits = raw
                .get(..n)
                .ok_or_else(|| invalid("truncated Unicode escape"))?;
            let mut value = 0;
            for &b in digits {
                let digit = char::from(b)
                    .to_digit(16)
                    .ok_or_else(|| invalid("invalid hex digit"))?;
                value = (value << 4) | digit;
            }
            let c = char::from_u32(value).ok_or_else(|| invalid("invalid Unicode scalar"))?;
            out.extend_from_slice(c.encode_utf8(&mut [0; 4]).as_bytes());
            raw = &raw[n..];
        } else if literal {
            out.push(match kind {
                b't' => b'\t',
                b'b' => 8,
                b'n' => b'\n',
                b'r' => b'\r',
                b'f' => 12,
                b'"' | b'\'' | b'\\' => kind,
                _ => return Err(invalid("invalid literal escape")),
            });
        } else {
            return Err(invalid("invalid IRI escape"));
        }
    }
    out.extend_from_slice(raw);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ordinary_rows_borrow_the_original_spelling() {
        let mut scratch = Vec::new();
        for (line, expected) in [
            (
                " \t<urn:a> <urn:p> <http://:invalid/%XX> .\r\n",
                ["urn:a", "urn:p", "http://:invalid/%XX"],
            ),
            (
                "_:α.1\t<urn:p>\t_:00ef.# tail",
                ["_:α.1", "urn:p", "_:00ef"],
            ),
            (
                "<urn:x> <urn:p> \"é\"@EN-LongSubtag .",
                ["urn:x", "urn:p", "\"é\"@EN-LongSubtag"],
            ),
            (
                "<urn:x> <urn:p> \"\"^^<urn:T>.",
                ["urn:x", "urn:p", "\"\"^^<urn:T>"],
            ),
        ] {
            let fields = parse(line.as_bytes(), &mut scratch).unwrap();
            assert_eq!(fields, expected.map(str::as_bytes));
            assert!(
                fields
                    .iter()
                    .all(|f| line.as_bytes().as_ptr_range().contains(&f.as_ptr()))
            );
            assert_eq!(scratch.capacity(), 0);
        }
    }

    #[test]
    fn escapes_use_one_pass_and_preserve_literal_framing() {
        let mut scratch = Vec::new();
        let line = br#"<urn:\u0041> <urn:\U0001F642> "a\t\b\n\r\f\"\'\\\u03b1\U0001F642"@x-MiX ."#;
        assert_eq!(
            parse(line, &mut scratch).unwrap(),
            ["urn:A", "urn:🙂", "\"a\t\x08\n\r\x0c\"'\\α🙂\"@x-MiX"].map(str::as_bytes)
        );
        let line = br#"<urn:s> <urn:p> "\\u0041\\"^^<urn:\u0054> ."#;
        let fields = parse(line, &mut scratch).unwrap();
        assert_eq!(fields[2], br#""\u0041\"^^<urn:T>"#);
        assert_eq!(fields[0].as_ptr(), line[1..].as_ptr());
        assert_eq!(
            parse(br#"<urn:s> <urn:p> "a\\\"b"."#, &mut scratch).unwrap()[2],
            br#""a\"b""#
        );
    }

    #[test]
    fn a_datatype_escape_cannot_move_the_last_quote_into_the_suffix() {
        let mut scratch = Vec::new();
        // Both would otherwise produce the same raw HDT field.
        let ambiguous = br#"<s> <p> "x"^^<urn:a\u0022^^\u003Curn:b> ."#;
        let lexical = br#"<s> <p> "x\"^^<urn:a"^^<urn:b> ."#;
        assert!(parse(ambiguous, &mut scratch).is_err());
        assert_eq!(
            parse(lexical, &mut scratch).unwrap()[2],
            br#""x"^^<urn:a"^^<urn:b>"#
        );
    }

    #[test]
    fn growth_in_a_later_field_cannot_invalidate_earlier_decoding() {
        let line = format!(r#"<urn:\u0041> <urn:\u0042> "{}\n" ."#, "β".repeat(8192));
        let mut scratch = Vec::with_capacity(16);
        let fields = parse(line.as_bytes(), &mut scratch).unwrap();
        assert_eq!(fields[0], b"urn:A");
        assert_eq!(fields[1], b"urn:B");
        assert_eq!(fields[2], format!("\"{}\n\"", "β".repeat(8192)).as_bytes());
        parse(b"<urn:a> <urn:p> <urn:b> .", &mut scratch).unwrap();
        assert!(scratch.is_empty());
    }

    #[test]
    fn rejects_unknown_syntax_ambiguous_prefixes_and_malformed_escapes() {
        let mut scratch = Vec::new();
        for line in [
            "",
            "# comment",
            "_: <p> <o> .",
            "<a> _:p <o> .",
            "\"s\" <p> <o> .",
            "<s><p> <o> .",
            "<s> <p> <o>",
            "<s> <p> <o> <g> .",
            "<s> <p> <o> . extra",
            "<s> <p> <o> . # tail\n<s> <p> <o> .",
            "<s> <p> <o> . # \0",
            "<s> <p> <bad\niri> .",
            "_:a\r <p> <o> .",
            "<s> <p> \"a\0b\" .",
            "<s> <p> << <a> <b> <c> >> .",
            "<s> <p> \"a\nb\" .",
            "<s> <p> \"a\"@ .",
            "<s> <p> \"a\"@a- .",
            "<s> <p> \"a\"^^x .",
            "<s> <p> \"unclosed .",
            r#"<s> <p> "a\u000" ."#,
            r#"<s> <p> "a\q" ."#,
            r#"<s> <p> <x\> ."#,
            r#"<s> <p> "a\uD800" ."#,
            r#"<s> <p> "a\U00110000" ."#,
            r#"<s> <p> <x\uZ000> ."#,
            r#"<s> <p> "a"^^<x\n> ."#,
            r#"<s> <p> <x\n> ."#,
            "<_:a> <p> <o> .",
            r#"<s> <\u005F:p> <o> ."#,
            r#"<s> <p> <\U00000022x> ."#,
            r#"<s> <p> <_\u003Ax> ."#,
        ] {
            assert_eq!(
                parse(line.as_bytes(), &mut scratch).unwrap_err().kind(),
                io::ErrorKind::InvalidData,
                "{line:?}"
            );
        }
        assert!(parse(b"<s> <p> \"\xff\" .", &mut scratch).is_err());
    }
}
