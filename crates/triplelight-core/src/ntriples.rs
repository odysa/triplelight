//! N-Triples and N-Quads parsing. The default implements RDF 1.1. The `rdf-12` feature adds triple terms,
//! directional literals and document version announcements.
//! Each statement occupies its own line (`\n`, `\r` or `\r\n`). Triples and quads end in a dot. A trailing
//! `#` comment is allowed. Comments are not checked for UTF-8; every token is.
//! Derived in part from oxttl (MIT); see THIRD_PARTY_NOTICES.md.
use crate::error::ReadError;
use crate::rdf::{BlankNode, GraphName, Literal, NamedNode, NamedOrBlankNode, Quad, Term, Triple};
use std::fmt::Write as _;
use std::io::{self, BufRead};
#[cfg(feature = "rdf-12")]
use triplelight_rdf::{BaseDirection, MAX_TRIPLE_TERM_DEPTH};

const RDF_LANG_STRING: &str = "http://www.w3.org/1999/02/22-rdf-syntax-ns#langString";
const XSD_STRING: &str = "http://www.w3.org/2001/XMLSchema#string";

/// Why a line was refused.
enum LineError { Syntax(String), TooLarge }
impl From<String> for LineError { fn from(m: String) -> Self { LineError::Syntax(m) } }
impl From<&str> for LineError { fn from(m: &str) -> Self { LineError::Syntax(m.to_owned()) } }
impl std::fmt::Display for LineError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self { LineError::Syntax(m) => f.write_str(m), LineError::TooLarge => write!(f, "token larger than {MAX_TOKEN} bytes") }
    }
}

/// One parsed line: a quad, or a line that emits no quad.
type LineResult = Result<Option<Quad>, LineError>;

/// Outcome of the zero-allocation N-Triples fast path for one line.
enum RawStatement<'a> {
    Triple(&'a str, &'a str, &'a str),
    Empty,
    Fallback,
}

/// `capped`: tokens over `MAX_TOKEN` are refused, as `oxttl`'s streaming readers did; its slice parsers had no cap.
struct Line<'a> { data: &'a [u8], pos: usize, with_graph: bool, capped: bool }

impl<'a> Line<'a> {
    fn peek(&self) -> u8 { self.data.get(self.pos).copied().unwrap_or(b'\n') }
    fn at(&self, i: usize) -> u8 { self.data.get(self.pos + i).copied().unwrap_or(b'\n') }
    fn skip_ws(&mut self) { while matches!(self.peek(), b' ' | b'\t') { self.pos += 1 } }
    /// End of the statement area: the line end or a comment.
    fn at_end(&self) -> bool { matches!(self.peek(), b'\n' | b'#') }

    fn subject_predicate(&mut self) -> Result<(NamedOrBlankNode, NamedNode), LineError> {
        let subject = match self.peek() {
            b'<' if self.at(1) != b'<' => NamedNode::new_unchecked(self.iri()?).into(),
            b'_' if self.at(1) == b':' => BlankNode::new_unchecked(self.blank_node()?).into(),
            _ => return Err("The subject of a triple must be an IRI or a blank node".into()),
        };
        self.skip_ws();
        let predicate = match self.peek() {
            b'<' if self.at(1) != b'<' => NamedNode::new_unchecked(self.iri()?),
            _ => return Err("The predicate of a triple must be an IRI".into()),
        };
        self.skip_ws();
        Ok((subject, predicate))
    }

    fn simple_object(&mut self) -> Result<Term, LineError> {
        let object = match self.peek() {
            b'<' if self.at(1) != b'<' => NamedNode::new_unchecked(self.iri()?).into(),
            b'_' if self.at(1) == b':' => BlankNode::new_unchecked(self.blank_node()?).into(),
            b'"' => {
                let value = self.string()?;
                self.skip_ws();
                match (self.peek(), self.at(1)) {
                    (b'@', _) => self.language_literal(value)?.into(),
                    (b'^', b'^') => {
                        self.pos += 2;
                        self.skip_ws();
                        if !(self.peek() == b'<' && self.at(1) != b'<') { return Err("A literal datatype must be an IRI".into()) }
                        let datatype = self.iri()?;
                        if datatype == RDF_LANG_STRING {
                            return Err("The datatype of a literal without a language tag must not be rdf:langString".into());
                        }
                        #[cfg(feature = "rdf-12")]
                        if datatype == triplelight_rdf::vocab::rdf::DIR_LANG_STRING.as_str() {
                            return Err("The datatype of a literal without a base direction must not be rdf:dirLangString".into());
                        }
                        Literal::new_typed_literal(value, NamedNode::new_unchecked(datatype)).into()
                    }
                    _ => Literal::new_simple_literal(value).into(),
                }
            }
            _ => return Err("The object of a triple must be an IRI, a blank node or a literal".into()),
        };
        Ok(object)
    }

    #[cfg(feature = "rdf-12")]
    fn starts_with(&self, bytes: &[u8]) -> bool {
        self.data[self.pos..].starts_with(bytes)
    }

    #[cfg(feature = "rdf-12")]
    fn triple_term(&mut self) -> Result<Term, LineError> {
        // Only the object can be a triple term. Read its left-hand terms iteratively and
        // validate all closing delimiters before constructing the nested value.
        let mut parts = Vec::new();
        while self.starts_with(b"<<(") {
            if parts.len() == MAX_TRIPLE_TERM_DEPTH {
                return Err(format!("Triple term depth exceeds {MAX_TRIPLE_TERM_DEPTH}").into());
            }
            self.pos += 3;
            self.skip_ws();
            parts.push(self.subject_predicate()?);
        }
        let object = self.simple_object()?;
        for _ in &parts {
            self.skip_ws();
            if !self.starts_with(b")>>") {
                return Err("A triple term must end with )>>".into());
            }
            self.pos += 3;
        }
        Ok(parts.into_iter().rev().fold(object, |object, (subject, predicate)| {
            Triple::new(subject, predicate, object).into()
        }))
    }

    fn statement(&mut self) -> LineResult {
        self.skip_ws();
        if self.at_end() { return Ok(None) }
        let (subject, predicate) = self.subject_predicate()?;
        #[cfg(feature = "rdf-12")]
        let object = if self.starts_with(b"<<(") { self.triple_term()? } else { self.simple_object()? };
        #[cfg(not(feature = "rdf-12"))]
        let object = self.simple_object()?;
        self.skip_ws();
        let graph_name = if !self.with_graph {
            GraphName::DefaultGraph
        } else {
            match self.peek() {
                b'<' if self.at(1) != b'<' => GraphName::NamedNode(NamedNode::new_unchecked(self.iri()?)),
                b'_' if self.at(1) == b':' => GraphName::BlankNode(BlankNode::new_unchecked(self.blank_node()?)),
                _ => GraphName::DefaultGraph,
            }
        };
        self.skip_ws();
        // A '.' directly followed by a digit starts a number token, not the end of the statement.
        if !(self.peek() == b'.' && !self.at(1).is_ascii_digit()) { return Err("Quads must be followed by a dot".into()) }
        self.pos += 1;
        self.skip_ws();
        if !self.at_end() { return Err("Only a single triple or quad can be written in a line".into()) }
        Ok(Some(Quad::new(subject, predicate, object, graph_name)))
    }

    #[cfg(feature = "rdf-12")]
    fn parse_version(&mut self) -> Result<(), LineError> {
        self.pos += b"VERSION".len();
        self.skip_ws();
        if self.peek() != b'"' {
            return Err("VERSION must be followed by a string literal".into());
        }
        // The grammar treats VERSION as a hint and emits no statement.
        self.string()?;
        self.skip_ws();
        if !self.at_end() {
            return Err("Only a single statement can be written in a line".into());
        }
        Ok(())
    }

    fn statement_raw(&mut self) -> Result<RawStatement<'a>, LineError> {
        self.skip_ws();
        #[cfg(feature = "rdf-12")]
        if self.starts_with(b"VERSION") {
            return self.parse_version().map(|()| RawStatement::Empty);
        }
        if self.at_end() {
            return Ok(RawStatement::Empty);
        }
        let Some(subject) = self.subject_raw()? else {
            return Ok(RawStatement::Fallback);
        };
        self.skip_ws();
        let Some(predicate) = self.predicate_raw()? else {
            return Ok(RawStatement::Fallback);
        };
        self.skip_ws();
        let Some(object) = self.object_raw()? else {
            return Ok(RawStatement::Fallback);
        };
        self.skip_ws();
        // A '.' directly followed by a digit starts a number token, not the end of the statement.
        if !(self.peek() == b'.' && !self.at(1).is_ascii_digit()) {
            return Err("Quads must be followed by a dot".into());
        }
        self.pos += 1;
        self.skip_ws();
        if !self.at_end() {
            return Err("Only a single triple or quad can be written in a line".into());
        }
        Ok(RawStatement::Triple(subject, predicate, object))
    }

    fn subject_raw(&mut self) -> Result<Option<&'a str>, LineError> {
        match self.peek() {
            b'<' if self.at(1) != b'<' => self.iri_raw(),
            b'_' if self.at(1) == b':' => self.blank_node_raw().map(Some),
            _ => Err("The subject of a triple must be an IRI or a blank node".into()),
        }
    }

    fn predicate_raw(&mut self) -> Result<Option<&'a str>, LineError> {
        match self.peek() {
            b'<' if self.at(1) != b'<' => self.iri_raw(),
            _ => Err("The predicate of a triple must be an IRI".into()),
        }
    }

    fn object_raw(&mut self) -> Result<Option<&'a str>, LineError> {
        #[cfg(feature = "rdf-12")]
        if self.starts_with(b"<<(") {
            return Ok(None);
        }
        match self.peek() {
            b'<' if self.at(1) != b'<' => self.iri_raw(),
            b'_' if self.at(1) == b':' => self.blank_node_raw().map(Some),
            b'"' => self.literal_raw(),
            _ => Err("The object of a triple must be an IRI, a blank node or a literal".into()),
        }
    }

    fn iri_raw(&mut self) -> Result<Option<&'a str>, LineError> {
        let rest = &self.data[self.pos + 1..];
        let Some(end) = find_byte2(rest, b'>', b'\\') else { return Err("Unterminated IRI".into()) };
        if rest[end] == b'\\' {
            return Ok(None);
        }
        if self.capped && end + 2 > MAX_TOKEN { return Err(LineError::TooLarge) }
        let raw = std::str::from_utf8(&self.data[self.pos..self.pos + end + 2]).map_err(|e| format!("Invalid UTF-8: {e}"))?;
        let iri = &raw[1..raw.len() - 1];
        triplelight_iri::Iri::validate(iri).map_err(|e| format!("Invalid IRI <{iri}>: {e}"))?;
        self.pos += end + 2;
        Ok(Some(raw))
    }

    fn literal_raw(&mut self) -> Result<Option<&'a str>, LineError> {
        let start = self.pos;
        let rest = &self.data[start + 1..];
        let end = find_byte4(rest, b'"', b'\\', b'\n', b'\r').ok_or("Unterminated string literal")?;
        match rest[end] {
            b'"' => {}
            b'\\' => return Ok(None),
            _ => return Err("Line jumps are not allowed in string literals, use \\n".into()),
        }
        let str_end = start + end + 2;
        if self.capped && end + 2 > MAX_TOKEN {
            return Err(LineError::TooLarge);
        }
        let quoted = std::str::from_utf8(&self.data[start..str_end]).map_err(|e| format!("Invalid UTF-8: {e}"))?;
        let inner = &quoted[1..quoted.len() - 1];
        if !is_display_canonical(inner.as_bytes()) {
            return Ok(None);
        }
        self.pos = str_end;
        match (self.peek(), self.at(1)) {
            (b'@', _) => {
                let tag = self.lang_tag_raw()?;
                #[cfg(feature = "rdf-12")]
                if self.starts_with(b"--") {
                    return Ok(None);
                }
                if tag.bytes().any(|b| b.is_ascii_uppercase()) {
                    return Ok(None);
                }
                let raw = std::str::from_utf8(&self.data[start..self.pos]).map_err(|e| format!("Invalid UTF-8: {e}"))?;
                Ok(Some(raw))
            }
            (b'^', b'^') => {
                self.pos += 2;
                if !(self.peek() == b'<' && self.at(1) != b'<') {
                    return Ok(None);
                }
                let Some(dt_raw) = self.iri_raw()? else {
                    return Ok(None);
                };
                let dt = &dt_raw[1..dt_raw.len() - 1];
                if dt == RDF_LANG_STRING {
                    return Err("The datatype of a literal without a language tag must not be rdf:langString".into());
                }
                #[cfg(feature = "rdf-12")]
                if dt == triplelight_rdf::vocab::rdf::DIR_LANG_STRING.as_str() {
                    return Err("The datatype of a literal without a base direction must not be rdf:dirLangString".into());
                }
                if dt == XSD_STRING {
                    return Ok(None);
                }
                let raw = std::str::from_utf8(&self.data[start..self.pos]).map_err(|e| format!("Invalid UTF-8: {e}"))?;
                Ok(Some(raw))
            }
            (b' ' | b'\t', _) => {
                self.skip_ws();
                if matches!((self.peek(), self.at(1)), (b'@', _) | (b'^', b'^')) {
                    return Ok(None);
                }
                Ok(Some(quoted))
            }
            _ => Ok(Some(quoted)),
        }
    }

    /// `IRIREF`: `<`, then any bytes but `>` with `\u`/`\U` escapes, then `>`; the result must be an absolute IRI.
    fn iri(&mut self) -> Result<String, LineError> {
        let rest = &self.data[self.pos + 1..];
        let Some(end) = find_byte2(rest, b'>', b'\\') else { return Err("Unterminated IRI".into()) };
        if rest[end] == b'>' {
            if self.capped && end + 2 > MAX_TOKEN { return Err(LineError::TooLarge) }
            let iri = std::str::from_utf8(&rest[..end]).map_err(|e| format!("Invalid UTF-8: {e}"))?;
            triplelight_iri::Iri::validate(iri).map_err(|e| format!("Invalid IRI <{iri}>: {e}"))?;
            self.pos += end + 2;
            return Ok(iri.to_owned());
        }
        let mut bytes = Vec::with_capacity(end + 16);
        bytes.extend_from_slice(&rest[..end]);
        let mut i = self.pos + 1 + end;
        loop {
            let (c, len) = escape(&self.data[i..], false)?;
            let mut buf = [0; 4];
            bytes.extend_from_slice(c.encode_utf8(&mut buf).as_bytes());
            i += len;
            let rest = &self.data[i..];
            let Some(end) = find_byte2(rest, b'>', b'\\') else { return Err("Unterminated IRI".into()) };
            bytes.extend_from_slice(&rest[..end]);
            i += end;
            if self.data[i] == b'>' { break }
        }
        if self.capped && i + 1 - self.pos > MAX_TOKEN { return Err(LineError::TooLarge) }
        self.pos = i + 1;
        let iri = String::from_utf8(bytes).map_err(|e| format!("Invalid UTF-8: {e}"))?;
        triplelight_iri::Iri::validate(&iri).map_err(|e| format!("Invalid IRI <{iri}>: {e}"))?;
        Ok(iri)
    }

    /// `BLANK_NODE_LABEL`: `_:` (PN_CHARS_U | digit) ((PN_CHARS | '.')* PN_CHARS)?; trailing dots are not part of it.
    fn blank_node_raw(&mut self) -> Result<&'a str, LineError> {
        let start = self.pos + 2;
        let mut i = start;
        loop {
            let (c, len) = match utf8_char(&self.data[i..]) { Ok(Some(r)) => r, Ok(None) => break, Err(e) => return Err(e.into()) };
            let ok = if i == start { pn_chars_u(c) || c.is_ascii_digit() } else { pn_chars(c) || c == '.' };
            if !ok { break }
            i += len;
        }
        while i > start && self.data[i - 1] == b'.' { i -= 1 }
        if i == start { return Err("A blank node ID cannot be empty".into()) }
        if self.capped && i - self.pos > MAX_TOKEN { return Err(LineError::TooLarge) }
        let raw = std::str::from_utf8(&self.data[self.pos..i]).map_err(|e| format!("Invalid UTF-8: {e}"))?;
        self.pos = i;
        Ok(raw)
    }

    fn blank_node(&mut self) -> Result<String, LineError> {
        Ok(self.blank_node_raw()?[2..].to_owned())
    }

    /// `STRING_LITERAL_QUOTE`, with `ECHAR` and `UCHAR` escapes; raw line breaks are not allowed.
    fn string(&mut self) -> Result<String, LineError> {
        let rest = &self.data[self.pos + 1..];
        let end = find_byte4(rest, b'"', b'\\', b'\n', b'\r').ok_or("Unterminated string literal")?;
        let head = std::str::from_utf8(&rest[..end]).map_err(|e| format!("Invalid UTF-8: {e}"))?;
        match rest[end] {
            b'"' => {
                if self.capped && end + 2 > MAX_TOKEN { return Err(LineError::TooLarge) }
                self.pos += end + 2;
                return Ok(head.to_owned());
            }
            b'\\' => {}
            _ => return Err("Line jumps are not allowed in string literals, use \\n".into()),
        }
        let mut out = String::with_capacity(end + 16);
        out.push_str(head);
        let mut i = self.pos + 1 + end;
        loop {
            let (c, len) = escape(&self.data[i..], true)?;
            out.push(c);
            i += len;
            let rest = &self.data[i..];
            let end = find_byte4(rest, b'"', b'\\', b'\n', b'\r').ok_or("Unterminated string literal")?;
            out.push_str(std::str::from_utf8(&rest[..end]).map_err(|e| format!("Invalid UTF-8: {e}"))?);
            i += end;
            match self.data[i] {
                b'"' => { if self.capped && i + 1 - self.pos > MAX_TOKEN { return Err(LineError::TooLarge) } self.pos = i + 1; return Ok(out) }
                b'\\' => {}
                _ => return Err("Line jumps are not allowed in string literals, use \\n".into()),
            }
        }
    }

    fn language_literal(&mut self, value: String) -> Result<Literal, LineError> {
        let mut language = self.lang_tag()?;
        language.make_ascii_lowercase();
        #[cfg(feature = "rdf-12")]
        if self.starts_with(b"--") {
            let direction = match self.data.get(self.pos + 2..self.pos + 5) {
                Some(b"ltr") => BaseDirection::Ltr,
                Some(b"rtl") => BaseDirection::Rtl,
                _ => return Err("A literal base direction must be ltr or rtl".into()),
            };
            if self.at(5).is_ascii_alphanumeric() || self.at(5) == b'-' {
                return Err("A literal base direction must be ltr or rtl".into());
            }
            self.pos += 5;
            if self.capped && language.len() + 6 > MAX_TOKEN { return Err(LineError::TooLarge) }
            return Ok(Literal::new_directional_language_tagged_literal_unchecked(value, language, direction));
        }
        Ok(Literal::new_language_tagged_literal_unchecked(value, language))
    }

    /// Scan the BCP 47 tag, leaving an RDF 1.2 base-direction suffix for the caller.
    fn lang_tag_raw(&mut self) -> Result<&'a str, LineError> {
        let data = &self.data[self.pos..];
        let mut is_last_block_empty = true;
        let mut digits_allowed = false;
        for (i, &c) in data[1..].iter().enumerate() {
            if (digits_allowed && c.is_ascii_alphanumeric()) || (!digits_allowed && c.is_ascii_alphabetic()) {
                is_last_block_empty = false;
            } else if i == 0 {
                return Err("A language code should always start with a letter".into());
            } else if is_last_block_empty {
                if c != b'-' { return self.finish_lang_raw(&data[1..i], i) }
                #[cfg(feature = "rdf-12")]
                return self.finish_lang_raw(&data[1..i], i);
                #[cfg(not(feature = "rdf-12"))]
                return Err("Literal base direction are only allowed in RDF 1.2".into());
            } else if c == b'-' {
                is_last_block_empty = true;
                digits_allowed = true;
            } else {
                return self.finish_lang_raw(&data[1..=i], i + 1);
            }
        }
        // The end of the line acts as the terminator that follows it in the stream.
        let i = data.len() - 1;
        if i == 0 { return Err("A language code should always start with a letter".into()) }
        if is_last_block_empty { self.finish_lang_raw(&data[1..i], i) } else { self.finish_lang_raw(&data[1..=i], i + 1) }
    }

    fn finish_lang_raw(&mut self, tag: &'a [u8], consumed: usize) -> Result<&'a str, LineError> {
        let tag = std::str::from_utf8(tag).map_err(|e| format!("Invalid UTF-8: {e}"))?;
        if self.capped && consumed > MAX_TOKEN { return Err(LineError::TooLarge) }
        if !crate::langtag::is_well_formed(tag) { return Err(format!("Invalid language tag {tag:?}").into()) }
        self.pos += consumed;
        Ok(tag)
    }

    fn lang_tag(&mut self) -> Result<String, LineError> {
        Ok(self.lang_tag_raw()?.to_owned())
    }
}

/// Returns true when `bytes` (already known to be valid UTF-8 without `"`, `\`, `\n`, or `\r`)
/// renders identically under `triplelight_rdf::literal::print_quoted_str`.
#[inline]
fn is_display_canonical(bytes: &[u8]) -> bool {
    let mut i = 0;
    while i < bytes.len() {
        let b = bytes[i];
        if b < 0x20 || b == 0x7F {
            return false;
        }
        if b == 0xEF && i + 2 < bytes.len() && bytes[i + 1] == 0xBF && (bytes[i + 2] == 0xBE || bytes[i + 2] == 0xBF) {
            return false;
        }
        i += 1;
    }
    true
}

/// Fast SWAR scan for the first occurrence of `b1` or `b2`.
#[inline]
fn find_byte2(bytes: &[u8], b1: u8, b2: u8) -> Option<usize> {
    const LO: u64 = 0x0101_0101_0101_0101;
    const HI: u64 = 0x8080_8080_8080_8080;
    let m1 = LO * u64::from(b1);
    let m2 = LO * u64::from(b2);
    let mut i = 0;
    while i + 8 <= bytes.len() {
        let w = u64::from_le_bytes(bytes[i..i + 8].try_into().unwrap());
        let x1 = w ^ m1;
        let x2 = w ^ m2;
        let hit = (x1.wrapping_sub(LO) & !x1 | x2.wrapping_sub(LO) & !x2) & HI;
        if hit != 0 {
            return Some(i + (hit.trailing_zeros() >> 3) as usize);
        }
        i += 8;
    }
    while i < bytes.len() {
        let b = bytes[i];
        if b == b1 || b == b2 { return Some(i); }
        i += 1;
    }
    None
}

/// Fast SWAR scan for the first occurrence of any of `b1`, `b2`, `b3`, or `b4`.
#[inline]
fn find_byte4(bytes: &[u8], b1: u8, b2: u8, b3: u8, b4: u8) -> Option<usize> {
    const LO: u64 = 0x0101_0101_0101_0101;
    const HI: u64 = 0x8080_8080_8080_8080;
    let m1 = LO * u64::from(b1);
    let m2 = LO * u64::from(b2);
    let m3 = LO * u64::from(b3);
    let m4 = LO * u64::from(b4);
    let mut i = 0;
    while i + 8 <= bytes.len() {
        let w = u64::from_le_bytes(bytes[i..i + 8].try_into().unwrap());
        let x1 = w ^ m1;
        let x2 = w ^ m2;
        let x3 = w ^ m3;
        let x4 = w ^ m4;
        let hit = ((x1.wrapping_sub(LO) & !x1)
            | (x2.wrapping_sub(LO) & !x2)
            | (x3.wrapping_sub(LO) & !x3)
            | (x4.wrapping_sub(LO) & !x4))
            & HI;
        if hit != 0 {
            return Some(i + (hit.trailing_zeros() >> 3) as usize);
        }
        i += 8;
    }
    while i < bytes.len() {
        let b = bytes[i];
        if b == b1 || b == b2 || b == b3 || b == b4 { return Some(i); }
        i += 1;
    }
    None
}

/// `UCHAR` (`\uXXXX`, `\UXXXXXXXX`), and with `echar` also `\t \b \n \r \f \" \' \\`. Returns the character and the
/// escape's length in bytes.
fn escape(data: &[u8], echar: bool) -> Result<(char, usize), String> {
    let hex = |len: usize| -> Result<char, String> {
        let digits = data.get(2..2 + len).ok_or("Incomplete escape sequence")?;
        let mut v = 0u32;
        for &d in digits {
            v = v * 16 + match d { b'0'..=b'9' => d - b'0', b'a'..=b'f' => d - b'a' + 10, b'A'..=b'F' => d - b'A' + 10, _ => return Err("Invalid hexadecimal escape".into()) } as u32;
        }
        char::from_u32(v).ok_or_else(|| format!("The escape sequence encodes {v:X}, which is not a valid unicode character"))
    };
    match data.get(1).copied().unwrap_or(b'\n') {
        b'u' => Ok((hex(4)?, 6)),
        b'U' => Ok((hex(8)?, 10)),
        b't' if echar => Ok(('\t', 2)),
        b'b' if echar => Ok(('\x08', 2)),
        b'n' if echar => Ok(('\n', 2)),
        b'r' if echar => Ok(('\r', 2)),
        b'f' if echar => Ok(('\x0C', 2)),
        b'"' if echar => Ok(('"', 2)),
        b'\'' if echar => Ok(('\'', 2)),
        b'\\' if echar => Ok(('\\', 2)),
        c => Err(format!("Unexpected escape character '\\{}'", char::from(c))),
    }
}

/// One UTF-8 character at the start of `data`, or `None` at the end; invalid encodings are errors.
fn utf8_char(data: &[u8]) -> Result<Option<(char, usize)>, String> {
    let Some(&b) = data.first() else { return Ok(None) };
    if b.is_ascii() { return Ok(Some((char::from(b), 1))) }
    let len = match b { 0x00..=0x7F => 1, 0xC2..=0xDF => 2, 0xE0..=0xEF => 3, 0xF0..=0xF4 => 4, _ => return Err("Invalid UTF-8 character encoding".into()) };
    let bytes = data.get(..len).ok_or("Invalid UTF-8 character encoding")?;
    let s = std::str::from_utf8(bytes).map_err(|_| "Invalid UTF-8 character encoding")?;
    Ok(s.chars().next().map(|c| (c, len)))
}

/// The PN_CHARS_BASE, PN_CHARS_U and PN_CHARS productions shared by the N-Triples and Turtle grammars.
pub(crate) fn pn_chars_base(c: char) -> bool {
    matches!(c, 'A'..='Z' | 'a'..='z' | '\u{00C0}'..='\u{00D6}' | '\u{00D8}'..='\u{00F6}' | '\u{00F8}'..='\u{02FF}'
        | '\u{0370}'..='\u{037D}' | '\u{037F}'..='\u{1FFF}' | '\u{200C}'..='\u{200D}' | '\u{2070}'..='\u{218F}'
        | '\u{2C00}'..='\u{2FEF}' | '\u{3001}'..='\u{D7FF}' | '\u{F900}'..='\u{FDCF}' | '\u{FDF0}'..='\u{FFFD}'
        | '\u{10000}'..='\u{EFFFF}')
}
pub(crate) fn pn_chars_u(c: char) -> bool { pn_chars_base(c) || c == '_' }
pub(crate) fn pn_chars(c: char) -> bool {
    pn_chars_u(c) || matches!(c, '-' | '0'..='9' | '\u{00B7}' | '\u{0300}'..='\u{036F}' | '\u{203F}'..='\u{2040}')
}

/// Parses one line (without its terminator) of N-Quads (`with_graph`) or N-Triples. Reading past the end of the
/// line sees a line terminator, as in the original stream.
fn parse_line(line: &[u8], with_graph: bool, capped: bool) -> LineResult { Line { data: line, pos: 0, with_graph, capped }.statement() }

fn parse_document_line(line: &[u8], with_graph: bool, capped: bool) -> LineResult {
    #[cfg(feature = "rdf-12")]
    {
        let mut parser = Line { data: line, pos: 0, with_graph, capped };
        parser.skip_ws();
        if parser.starts_with(b"VERSION") {
            return parser.parse_version().map(|()| None);
        }
        parser.statement()
    }
    #[cfg(not(feature = "rdf-12"))]
    parse_line(line, with_graph, capped)
}

/// Parses one N-Quads statement line, as the WAL stores them (task #36): `None` if it is not exactly one valid quad.
pub fn parse_nquads_line(line: &str) -> Option<Quad> {
    // `\r` and `\n` break lines as in a document: the text must hold exactly one statement and nothing invalid.
    let mut found = None;
    for piece in line.as_bytes().split(|&b| matches!(b, b'\n' | b'\r')) {
        // Uncapped, as `oxttl`'s `for_slice` was: the WAL may hold large records the old binary accepted.
        match parse_line(piece, true, false) {
            Ok(Some(q)) if found.is_none() => found = Some(q),
            Ok(None) => {}
            _ => return None,
        }
    }
    found
}

/// The largest token `oxttl` 0.2 buffers (16 MiB); a longer one is an I/O error (`OutOfMemory`) there and here.
pub const MAX_TOKEN: usize = 4096 * 4096;
/// The longest line read into memory. Bounded so input that never breaks a line cannot exhaust memory; four tokens of
/// the maximum size fit. (Unlike `oxttl`, a longer line made only of whitespace or a comment is refused too.)
const MAX_LINE: usize = 5 * MAX_TOKEN;

fn too_large(what: &str) -> ReadError {
    ReadError::Io(std::io::Error::new(std::io::ErrorKind::OutOfMemory, format!("{what} larger than {MAX_TOKEN} bytes")))
}

fn consume_trailing_lf<R: BufRead>(input: &mut R) -> Result<(), ReadError> {
    loop {
        match input.fill_buf() {
            Ok(b) => {
                if b.first() == Some(&b'\n') { input.consume(1); }
                return Ok(());
            }
            Err(e) if e.kind() == std::io::ErrorKind::Interrupted => continue,
            Err(e) => return Err(ReadError::Io(e)),
        }
    }
}

/// Reads the next line (without its terminator), borrowing directly from `input`'s buffer when a
/// complete line is already buffered and falling back to `buf` only across buffer boundaries or at
/// EOF without a trailing line break. Returns `Ok(None)` at EOF.
fn with_next_line<R: BufRead, T>(
    input: &mut R,
    buf: &mut Vec<u8>,
    capped: bool,
    on_line: impl FnOnce(&[u8]) -> T,
) -> Result<Option<T>, ReadError> {
    let available = loop {
        match input.fill_buf() {
            Ok(b) => break b,
            Err(e) if e.kind() == std::io::ErrorKind::Interrupted => continue,
            Err(e) => return Err(ReadError::Io(e)),
        }
    };
    if available.is_empty() { return Ok(None); }
    if let Some(i) = find_byte2(available, b'\n', b'\r') {
        if capped && i > MAX_LINE { return Err(too_large("line")); }
        let cr = available[i] == b'\r';
        let crlf_in_buf = cr && available.get(i + 1) == Some(&b'\n');
        let cr_at_end = cr && i + 1 == available.len();
        let out = on_line(&available[..i]);
        input.consume(if crlf_in_buf { i + 2 } else { i + 1 });
        if cr_at_end { consume_trailing_lf(input)?; }
        return Ok(Some(out));
    }
    buf.clear();
    let n = available.len();
    if capped && n > MAX_LINE { return Err(too_large("line")); }
    buf.extend_from_slice(available);
    input.consume(n);
    loop {
        let available = loop {
            match input.fill_buf() {
                Ok(b) => break b,
                Err(e) if e.kind() == std::io::ErrorKind::Interrupted => continue,
                Err(e) => return Err(ReadError::Io(e)),
            }
        };
        if available.is_empty() { break; }
        if let Some(i) = find_byte2(available, b'\n', b'\r') {
            let cr = available[i] == b'\r';
            if capped && buf.len() + i > MAX_LINE { return Err(too_large("line")); }
            buf.extend_from_slice(&available[..i]);
            let crlf_in_buf = cr && available.get(i + 1) == Some(&b'\n');
            let cr_at_end = cr && i + 1 == available.len();
            input.consume(if crlf_in_buf { i + 2 } else { i + 1 });
            if cr_at_end { consume_trailing_lf(input)?; }
            break;
        }
        let n = available.len();
        if capped && buf.len() + n > MAX_LINE { return Err(too_large("line")); }
        buf.extend_from_slice(available);
        input.consume(n);
    }
    Ok(Some(on_line(buf)))
}

/// Streams the statements of an N-Triples (`with_graph = false`) or N-Quads document, line by line, with lines broken
/// at `\n`, `\r` or `\r\n` as they are read. A syntax error is reported with its line number and ends the stream.
pub struct StatementReader<R> { input: R, with_graph: bool, capped: bool, line: u64, buf: Vec<u8>, done: bool }

impl<R: BufRead> StatementReader<R> {
    /// A streaming reader, with `oxttl`'s 16 MiB token limit and a line limit that bounds memory.
    pub fn new(input: R, with_graph: bool) -> Self { Self { input, with_graph, capped: true, line: 0, buf: Vec::new(), done: false } }
    /// A reader over input already in memory: no token or line limit, as `oxttl`'s slice parsers.
    fn uncapped(input: R, with_graph: bool) -> Self { Self { input, with_graph, capped: false, line: 0, buf: Vec::new(), done: false } }

    fn read_and_parse_line(&mut self) -> Result<Option<LineResult>, ReadError> {
        let (with_graph, capped) = (self.with_graph, self.capped);
        with_next_line(&mut self.input, &mut self.buf, capped, |line| parse_document_line(line, with_graph, capped))
    }
}

impl<R: BufRead> Iterator for StatementReader<R> {
    type Item = Result<Quad, ReadError>;
    fn next(&mut self) -> Option<Self::Item> {
        while !self.done {
            match self.read_and_parse_line() {
                Ok(None) => self.done = true,
                Ok(Some(result)) => {
                    self.line += 1;
                    match result {
                        Ok(Some(q)) => return Some(Ok(q)),
                        Ok(None) => {}
                        Err(LineError::Syntax(e)) => { self.done = true; return Some(Err(ReadError::Syntax(format!("line {}: {e}", self.line)))) }
                        Err(LineError::TooLarge) => { self.done = true; return Some(Err(too_large("token"))) }
                    }
                }
                Err(e) => { self.done = true; return Some(Err(e)) }
            }
        }
        None
    }
}

/// Streams the triples of an N-Triples document, passing canonical N-Triples term slices `(s, p, o)`
/// matching `Term::to_string()` byte-for-byte. Canonical unescaped terms are borrowed directly from
/// the reader's buffer with zero heap allocation; escaped or non-canonical terms fall back to full
/// parsing and reusable formatting buffers.
pub fn for_each_ntriples_raw<R: BufRead, F>(mut input: R, mut f: F) -> io::Result<()>
where
    F: FnMut(&str, &str, &str) -> io::Result<()>,
{
    let mut buf = Vec::new();
    let mut line_no = 0u64;
    let mut s_buf = String::new();
    let mut p_buf = String::new();
    let mut o_buf = String::new();
    loop {
        let step = with_next_line(&mut input, &mut buf, true, |line| {
            line_no += 1;
            let mut parser = Line { data: line, pos: 0, with_graph: false, capped: true };
            match parser.statement_raw() {
                Ok(RawStatement::Triple(s, p, o)) => f(s, p, o),
                Ok(RawStatement::Empty) => Ok(()),
                Ok(RawStatement::Fallback) => match parse_document_line(line, false, true) {
                    Ok(Some(q)) => {
                        s_buf.clear();
                        p_buf.clear();
                        o_buf.clear();
                        let _ = write!(&mut s_buf, "{}", q.subject);
                        let _ = write!(&mut p_buf, "{}", q.predicate);
                        let _ = write!(&mut o_buf, "{}", q.object);
                        f(&s_buf, &p_buf, &o_buf)
                    }
                    Ok(None) => Ok(()),
                    Err(LineError::Syntax(e)) => Err(ReadError::Syntax(format!("line {line_no}: {e}")).into()),
                    Err(LineError::TooLarge) => Err(too_large("token").into()),
                },
                Err(LineError::Syntax(e)) => Err(ReadError::Syntax(format!("line {line_no}: {e}")).into()),
                Err(LineError::TooLarge) => Err(too_large("token").into()),
            }
        });
        match step {
            Ok(None) => return Ok(()),
            Ok(Some(res)) => res?,
            Err(e) => return Err(e.into()),
        }
    }
}

/// The triples of an N-Triples document.
pub fn read_ntriples<R: BufRead>(input: R) -> impl Iterator<Item = Result<Triple, ReadError>> {
    StatementReader::new(input, false).map(|q| q.map(|q| Triple::new(q.subject, q.predicate, q.object)))
}

/// The triples of an N-Triples document held in memory, without the streaming limits (as `oxttl`'s `for_slice`).
pub fn read_ntriples_slice(data: &[u8]) -> impl Iterator<Item = Result<Triple, ReadError>> + '_ {
    StatementReader::uncapped(data, false).map(|q| q.map(|q| Triple::new(q.subject, q.predicate, q.object)))
}

/// The quads of an N-Quads document.
pub fn read_nquads<R: BufRead>(input: R) -> impl Iterator<Item = Result<Quad, ReadError>> { StatementReader::new(input, true) }

/// The offset just after the first line break (`\n`, `\r` or `\r\n`) at or after `from`, or the file size. Scans with
/// a fixed 4 KiB buffer, so a file without breaks is not read into memory.
fn next_line_start(file: &mut std::fs::File, from: u64, size: u64) -> std::io::Result<u64> {
    use std::io::{Read, Seek, SeekFrom};
    file.seek(SeekFrom::Start(from))?;
    let mut buf = [0u8; 4096];
    let mut pos = from;
    let mut after_cr = false;
    loop {
        let n = file.read(&mut buf)?;
        if n == 0 { return Ok(size) }
        for (i, &b) in buf[..n].iter().enumerate() {
            if after_cr { return Ok(if b == b'\n' { pos + i as u64 + 1 } else { pos + i as u64 }) }
            match b { b'\n' => return Ok(pos + i as u64 + 1), b'\r' => after_cr = true, _ => {} }
        }
        pos += n as u64;
    }
}

/// Splits an N-Triples file into at most `parts` readers at line breaks, for parallel parsing. Their triples,
/// concatenated in order, are the file's. A pipe is consumed once by
/// a single reader because it cannot be reopened at byte boundaries.
pub fn split_ntriples_file(path: &std::path::Path, parts: usize) -> std::io::Result<Vec<impl Iterator<Item = Result<Triple, ReadError>> + use<>>> {
    use std::io::{Read, Seek, SeekFrom};
    let mut file = std::fs::File::open(path)?;
    let metadata = file.metadata()?;
    let reader = |file: std::fs::File, len| {
        read_ntriples(std::io::BufReader::with_capacity(256 * 1024, file.take(len)))
    };
    if !metadata.is_file() { return Ok(vec![reader(file, u64::MAX)]); }
    let size = metadata.len();
    let mut bounds = vec![0u64];
    for i in 1..parts.max(1) as u64 {
        let at = next_line_start(&mut file, size * i / parts as u64, size)?;
        if at > *bounds.last().unwrap() && at < size { bounds.push(at) }
    }
    bounds.push(size);
    bounds.dedup();
    bounds.windows(2).map(|w| {
        let mut file = std::fs::File::open(path)?;
        file.seek(SeekFrom::Start(w[0]))?;
        Ok(reader(file, w[1] - w[0]))
    }).collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    /// Line breaks across buffer edges: every small buffer size, for `\n`, `\r` and `\r\n` documents, gives the
    /// same statements and the same line number for a trailing error.
    #[test]
    fn line_breaks_across_buffer_edges() {
        let line = "<http://a> <http://b> \"x\" .";
        for brk in ["\n", "\r", "\r\n"] {
            let doc = format!("{line}{brk}{line}{brk}# c{brk}{brk}<bad>{brk}");
            for cap in 1..40 {
                let r = std::io::BufReader::with_capacity(cap, doc.as_bytes());
                let got: Vec<_> = StatementReader::new(r, false).collect();
                assert_eq!(got.len(), 3, "{brk:?} cap {cap}");
                assert!(got[..2].iter().all(Result::is_ok));
                match &got[2] { Err(ReadError::Syntax(m)) => assert!(m.starts_with("line 5:"), "{brk:?} cap {cap}: {m}"), e => panic!("{e:?}") }
            }
        }
    }
    /// The shard planner cuts only at line breaks, including `\r` and `\r\n`, and the shards together are the file.
    #[test]
    fn shards_cut_at_line_breaks() {
        let dir = std::env::temp_dir().join(format!("tl-nt-shards-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        for brk in ["\n", "\r", "\r\n"] {
            let doc: String = (0..500).map(|i| format!("<http://a/{i}> <http://b> \"{i}\" .{brk}")).collect();
            let path = dir.join("doc.nt");
            std::fs::write(&path, &doc).unwrap();
            let whole: Vec<Triple> = read_ntriples(doc.as_bytes()).map(Result::unwrap).collect();
            for parts in [1, 2, 3, 7, 64] {
                let shards: Vec<Triple> = split_ntriples_file(&path, parts).unwrap().into_iter().flatten().map(Result::unwrap).collect();
                assert_eq!(shards, whole, "{brk:?} parts {parts}");
            }
        }
        std::fs::remove_dir_all(dir).unwrap();
    }
    /// Streaming readers refuse tokens over 16 MiB as `oxttl`'s did; slice parsing and WAL lines accept them, as
    /// `oxttl`'s `for_slice` did, so a WAL written by an older binary still replays.
    #[test]
    fn oversized_tokens_follow_oxttl_by_path() {
        let big = "a".repeat(MAX_TOKEN);
        let doc = format!("<http://a> <http://b> \"{big}\" .\n");
        assert!(matches!(read_ntriples(doc.as_bytes()).next(), Some(Err(ReadError::Io(e))) if e.kind() == std::io::ErrorKind::OutOfMemory));
        assert!(matches!(read_ntriples_slice(doc.as_bytes()).next(), Some(Ok(_))));
        assert!(parse_nquads_line(doc.trim_end()).is_some());
        assert!(matches!(oxttl::NTriplesParser::new().for_slice(doc.as_bytes()).next(), Some(Ok(_))));
    }
    #[cfg(feature = "rdf-12")]
    #[test]
    fn rdf12_wal_line_round_trip() {
        for line in [
            r#"<urn:s> <urn:p> "text"@EN-us--ltr ."#,
            r#"<urn:s> <urn:p> <<( _:b <urn:p> <<( <urn:s> <urn:p> "نص"@ar--rtl )>> )>> <urn:g> ."#,
        ] {
            let quad = parse_nquads_line(line).unwrap();
            assert_eq!(parse_nquads_line(&format!("{quad} .")), Some(quad));
        }
        let quad = parse_nquads_line(r#"<urn:s> <urn:p> <<(<urn:a> <urn:p> "text"@EN-us--ltr)>>."#).unwrap();
        let Term::Triple(triple) = quad.object else { panic!("expected a triple term") };
        let Term::Literal(literal) = triple.object else { panic!("expected a directional literal") };
        assert_eq!(literal.language(), Some("en-us"));
        assert_eq!(literal.direction(), Some(BaseDirection::Ltr));

        for bad in [
            r#"<urn:s> <urn:p> <<( <urn:a> <urn:p> <urn:b> >> ."#,
            r#"<<( <urn:a> <urn:p> <urn:b> )>> <urn:p> <urn:b> ."#,
            r#"<urn:s> <urn:p> "text"@ar--RTL ."#,
            r#"<urn:s> <urn:p> "text"@ar---rtl ."#,
            r#"<urn:s> <urn:p> "text"@ar--rtl0 ."#,
            r#"<urn:s> <urn:p> "text"^^<http://www.w3.org/1999/02/22-rdf-syntax-ns#dirLangString> ."#,
            "VERSION \"1.2\"\n<urn:s> <urn:p> <urn:o> .",
        ] {
            assert!(parse_nquads_line(bad).is_none(), "{bad}");
        }
    }

    #[cfg(feature = "rdf-12")]
    #[test]
    fn rdf12_line_depth_matches_dictionary() {
        for depth in [MAX_TRIPLE_TERM_DEPTH, MAX_TRIPLE_TERM_DEPTH + 1] {
            let object = format!("{}<urn:o>{}", "<<( <urn:s> <urn:p> ".repeat(depth), " )>>".repeat(depth));
            let document = format!("<urn:s> <urn:p> {object} .");
            let line = parse_nquads_line(&document);
            let triple = read_ntriples(document.as_bytes()).next().unwrap();
            let dictionary = object.parse::<Term>();
            if depth == MAX_TRIPLE_TERM_DEPTH {
                let object = dictionary.unwrap();
                assert_eq!(line.unwrap().object, object);
                assert_eq!(triple.unwrap().object, object);
            } else {
                assert!(dictionary.is_err());
                assert!(line.is_none());
                assert!(matches!(triple, Err(ReadError::Syntax(message)) if message.contains("Triple term depth")));
            }
        }
    }

    #[test]
    fn rdf12_features_follow_the_build_configuration() {
        let line = r#"<urn:s> <urn:p> <<( <urn:a> <urn:p> "text"@en--ltr )>> ."#;
        let doc = format!("VERSION \"1.2\" # hint\r\n{line}\r");
        for quads in [false, true] {
            let rows = StatementReader::new(doc.as_bytes(), quads).collect::<Result<Vec<_>, _>>();
            if cfg!(feature = "rdf-12") {
                assert_eq!(rows.unwrap(), vec![parse_nquads_line(line).unwrap()]);
            } else {
                assert!(rows.is_err());
                assert!(parse_nquads_line(line).is_none());
                assert!(parse_nquads_line(r#"<urn:s> <urn:p> "text"@en--ltr ."#).is_none());
            }
        }
        for bad in [
            r#"version "1.2""#,
            r#"VERSION 1.2"#,
            r#"VERSION <urn:version>"#,
            r#"VERSION "1.2" ."#,
            r#"VERSION "1.2" <urn:s> <urn:p> <urn:o> ."#,
        ] {
            assert!(read_ntriples(bad.as_bytes()).next().unwrap().is_err(), "{bad}");
            assert!(read_nquads(bad.as_bytes()).next().unwrap().is_err(), "{bad}");
        }
    }

    #[test]
    fn statements_and_errors() {
        let ok = |s: &str, g| parse_line(s.as_bytes(), g, true).unwrap_or_else(|e| panic!("{s:?}: {e}"));
        assert!(ok("", false).is_none());
        assert!(ok("  # just a comment \u{ff}", false).is_none());
        assert_eq!(ok("<http://a> <http://b> \"x\"@EN-us . # c", false).unwrap().object.to_string(), "\"x\"@en-us");
        assert_eq!(ok("_:b1 <http://b> \"\\u00e9\\t\" <http://g> .", true).unwrap().graph_name.to_string(), "<http://g>");
        for bad in ["<a> <http://b> <http://c> .", "<http://a> <http://b> <http://c>", "<http://a> <http://b> <http://c> . <http://a> <http://b> <http://c> .",
            "<http://a> <http://b> \"x\"^^<http://www.w3.org/1999/02/22-rdf-syntax-ns#langString> .",
            #[cfg(not(feature = "rdf-12"))]
            "<http://a> <http://b> \"x\"@en--ltr .",
            "<http://a> <http://b> \"x\"@1 .", "_: <http://b> <http://c> .", "<http://a> <http://b> \"x\n\" ."] {
            assert!(parse_line(bad.as_bytes(), false, true).is_err(), "{bad:?}");
        }
    }

    #[test]
    fn for_each_ntriples_raw_matches_read_ntriples() {
        let doc = concat!(
            "# leading comment\n",
            "   \n",
            "<http://example.org/s1> <http://example.org/p1> <http://example.org/o1> .\n",
            "_:b1 <http://example.org/p1> _:b2. # trailing comment\r\n",
            "_:123abc <http://example.org/p1> \"simple literal\" .\r",
            "<http://example.org/s2> <http://example.org/p2> \"café 日本語\" .\n",
            "<http://example.org/s2> <http://example.org/p2> \"typed\"^^<http://www.w3.org/2001/XMLSchema#integer> .\n",
            "<http://example.org/s2> <http://example.org/p2> \"norm\"^^<http://www.w3.org/2001/XMLSchema#string> .\n",
            "<http://example.org/s2> <http://example.org/p2> \"lower\"@en-us .\n",
            "<http://example.org/s2> <http://example.org/p2> \"upper\"@EN-US .\n",
            "<http://example.org/s2> <http://example.org/p2> \"ws\" @FR .\n",
            "<http://example.org/s2> <http://example.org/p2> \"ws-dt\" ^^ <http://www.w3.org/2001/XMLSchema#boolean> .\n",
            "<http://example.org/s2> <http://example.org/p2> \"esc \\\"quote\\\" \\\\ \\n \\t \\r \\u00e9 \\U0001F600\" .\n",
            "<http://example.org/s2> <http://example.org/p2> \"raw\ttab\" .\n",
            "<http://example.org/s2> <http://example.org/p2> \"ctrl\x7Fnonchar\u{FFFE}\u{FFFF}\" .\n",
            "<http://example.org/s\\u0033> <http://example.org/p\\u0033> <http://example.org/o\\u0033> .\n",
            "<http://example.org/s4> <http://example.org/p4> \"no-final-newline\" .",
        );
        let expected: Vec<[String; 3]> = read_ntriples(doc.as_bytes())
            .map(|r| {
                let t = r.unwrap();
                [t.subject.to_string(), t.predicate.to_string(), t.object.to_string()]
            })
            .collect();
        let mut got = Vec::new();
        for_each_ntriples_raw(doc.as_bytes(), |s, p, o| {
            got.push([s.to_owned(), p.to_owned(), o.to_owned()]);
            Ok(())
        }).unwrap();
        assert_eq!(got, expected);

        // Buffer boundaries smaller than every line still produce identical output.
        for cap in [1, 7, 17, 64] {
            let mut buffered = Vec::new();
            let r = std::io::BufReader::with_capacity(cap, doc.as_bytes());
            for_each_ntriples_raw(r, |s, p, o| {
                buffered.push([s.to_owned(), p.to_owned(), o.to_owned()]);
                Ok(())
            }).unwrap();
            assert_eq!(buffered, expected, "cap {cap}");
        }

        // Malformed inputs are rejected identically to read_ntriples.
        let bad_cases = [
            "<a> <http://b> <http://c> .\n",
            "<http://a> <http://b> <http://c>\n",
            "<http://a> <http://b> <http://c> . <http://a> <http://b> <http://c> .\n",
            "<http://a> <http://b> \"x\"^^<http://www.w3.org/1999/02/22-rdf-syntax-ns#langString> .\n",
            "<http://a> <http://b> \"x\"@1 .\n",
            "<http://a> <http://b> \"x\"@en- .\n",
            "<http://a> <http://b> \"x\"^^\"bad\" .\n",
            "<http://a> <http://b> \"x\\q\" .\n",
            "<http://a\\u0020> <http://b> <http://c> .\n",
            "_: <http://b> <http://c> .\n",
            "<http://a> <http://b> \"unterminated\n",
            "\"lit\" <http://b> <http://c> .\n",
            "<http://a> _:b <http://c> .\n",
            "<http://a> <http://b> <http://c> .\n# ok\n<bad>\n",
        ];
        for bad in bad_cases {
            let read_err = read_ntriples(bad.as_bytes()).find_map(Result::err).expect("read_ntriples must fail");
            let raw_err = for_each_ntriples_raw(bad.as_bytes(), |_, _, _| Ok(())).expect_err("for_each_ntriples_raw must fail");
            assert_eq!(raw_err.to_string(), io::Error::from(read_err).to_string(), "{bad:?}");
        }

        // Invalid UTF-8 bytes inside a term are rejected identically.
        let bad_utf8: &[u8] = b"<http://a> <http://b> \"\xff\" .\n";
        assert!(read_ntriples(bad_utf8).next().unwrap().is_err());
        assert!(for_each_ntriples_raw(bad_utf8, |_, _, _| Ok(())).is_err());
        let bad_iri_utf8: &[u8] = b"<http://a/\xff> <http://b> <http://c> .\n";
        assert!(read_ntriples(bad_iri_utf8).next().unwrap().is_err());
        assert!(for_each_ntriples_raw(bad_iri_utf8, |_, _, _| Ok(())).is_err());

        // Oversized token limit matches read_ntriples.
        let big = "a".repeat(MAX_TOKEN);
        let oversized = format!("<http://a> <http://b> \"{big}\" .\n");
        let err = for_each_ntriples_raw(oversized.as_bytes(), |_, _, _| Ok(())).unwrap_err();
        assert_eq!(err.kind(), io::ErrorKind::OutOfMemory);
    }

    #[cfg(feature = "rdf-12")]
    #[test]
    fn for_each_ntriples_raw_matches_read_ntriples_rdf12() {
        let doc = concat!(
            "VERSION \"1.2\"\n",
            "<urn:s> <urn:p> \"text\"@EN-us--ltr .\n",
            "<urn:s> <urn:p> \"text\"@ar--rtl .\n",
            "<urn:s> <urn:p> <<( _:b <urn:p> <<( <urn:s> <urn:p> \"hi\"@en--ltr )>> )>> .\n",
        );
        let expected: Vec<[String; 3]> = read_ntriples(doc.as_bytes())
            .map(|r| {
                let t = r.unwrap();
                [t.subject.to_string(), t.predicate.to_string(), t.object.to_string()]
            })
            .collect();
        let mut got = Vec::new();
        for_each_ntriples_raw(doc.as_bytes(), |s, p, o| {
            got.push([s.to_owned(), p.to_owned(), o.to_owned()]);
            Ok(())
        }).unwrap();
        assert_eq!(got, expected);

        let bad_dir = "<urn:s> <urn:p> \"text\"@ar--RTL .\n";
        assert!(for_each_ntriples_raw(bad_dir.as_bytes(), |_, _, _| Ok(())).is_err());
        let bad_dt = "<urn:s> <urn:p> \"text\"^^<http://www.w3.org/1999/02/22-rdf-syntax-ns#dirLangString> .\n";
        assert!(for_each_ntriples_raw(bad_dt.as_bytes(), |_, _, _| Ok(())).is_err());
    }
}
