//! Front-coded RDF term blocks. Block payloads are checksummed by the caller.
use crate::model::{id_tag, TermId};
use std::fmt::Write as _;
use std::io::{self, ErrorKind};
use triplelight_rdf::{BlankNodeRef, LiteralRef, NamedNodeRef, Term, TermRef};
use super::base_format::MAX_TERM;
const MAX_BLOCK: usize = MAX_TERM + 8192;
const XSD_STRING: &[u8] = b"http://www.w3.org/2001/XMLSchema#string";

/// Unique N-Triples spellings emitted by the builder. A supported value
/// contains no characters requiring escaping. All other terms take the
/// regular checked dictionary path, including alternate RDF spellings.
pub(super) fn canonical_value(text: &[u8]) -> Option<TermId> {
    let body = std::str::from_utf8(text.strip_prefix(b"\"")?.strip_suffix(b">")?).ok()?;
    let (lexical, datatype) = body.split_once("\"^^<")?;
    triplelight_core::value_id::try_encode_canonical(LiteralRef::new_typed_literal(
        lexical,
        NamedNodeRef::new_unchecked(datatype),
    ))
}

#[derive(Clone, Copy)]
enum EntryKind {
    /// `<iri>` directly in `nt_arena[nt_start + 1 .. nt_end - 1]`.
    IriInline,
    /// Unescaped IRI in `unescaped[a..b]`.
    IriUnescaped,
    /// `_:id` directly in `nt_arena[nt_start + 2 .. nt_end]`.
    BlankInline,
    /// Blank node ID in `unescaped[a..b]`.
    BlankUnescaped,
    /// Simple literal in `nt_arena[a..b]` (covers both `"v"` and normalized `"v"^^xsd:string`).
    SimpleInline,
    /// Simple literal in `unescaped[a..b]`.
    SimpleUnescaped,
    /// Language-tagged literal: value in `nt_arena[nt_start + 1 .. a]`, lang in `nt_arena[b..c]`.
    LangInline,
    /// Language-tagged literal: value in `unescaped[a..b]`, lang in `unescaped[b..c]`.
    LangUnescaped,
    /// Directional language-tagged literal (`rdf-12`): value in `nt_arena[nt_start + 1 .. a]`, lang in `nt_arena[b..c]`.
    #[cfg(feature = "rdf-12")]
    DirLangInline(triplelight_rdf::BaseDirection),
    /// Directional language-tagged literal (`rdf-12`): value in `unescaped[a..b]`, lang in `unescaped[b..c]`.
    #[cfg(feature = "rdf-12")]
    DirLangUnescaped(triplelight_rdf::BaseDirection),
    /// Typed literal: value in `nt_arena[nt_start + 1 .. a]`, datatype in `nt_arena[b..c]`.
    TypedInline,
    /// Typed literal: value in `unescaped[a..b]`, datatype in `unescaped[b..c]`.
    TypedUnescaped,
    /// RDF 1.2 triple term at `triples[a]`.
    #[cfg(feature = "rdf-12")]
    Triple,
}

#[derive(Clone, Copy)]
struct EntryMeta {
    nt_start: u32,
    nt_end: u32,
    a: u32,
    b: u32,
    c: u32,
    kind: EntryKind,
}

/// Flat-arena decoded dictionary block: contiguous IDs for L1-dense binary search/gallop, front-coded N-Triples text
/// expanded in place into `nt_arena`, and compact per-entry metadata for zero-allocation `TermRef` views.
pub(super) struct DecodedBlock {
    ids: Box<[TermId]>,
    nt_arena: Box<[u8]>,
    unescaped: Box<[u8]>,
    entries: Box<[EntryMeta]>,
    #[cfg(feature = "rdf-12")]
    triples: Box<[triplelight_rdf::Triple]>,
}

#[inline]
fn utf8_slice(buf: &[u8], start: u32, end: u32) -> &str {
    // SAFETY: `decode_block` validates every `nt_arena` entry with `str::from_utf8` and only slices on ASCII framing
    // byte boundaries; `unescaped` is only populated from valid `&str` bytes and sliced on those exact boundaries.
    unsafe { std::str::from_utf8_unchecked(&buf[start as usize..end as usize]) }
}

impl DecodedBlock {
    #[cfg(test)]
    pub(super) fn empty() -> Self {
        Self {
            ids: Box::new([]),
            nt_arena: Box::new([]),
            unescaped: Box::new([]),
            entries: Box::new([]),
            #[cfg(feature = "rdf-12")]
            triples: Box::new([]),
        }
    }

    #[inline]
    pub(super) fn len(&self) -> usize {
        self.ids.len()
    }

    #[inline]
    #[allow(dead_code)]
    pub(super) fn is_empty(&self) -> bool {
        self.ids.is_empty()
    }

    #[inline]
    pub(super) fn ids(&self) -> &[TermId] {
        &self.ids
    }

    #[inline]
    pub(super) fn nt_bytes(&self, i: usize) -> &[u8] {
        let e = &self.entries[i];
        &self.nt_arena[e.nt_start as usize..e.nt_end as usize]
    }

    #[inline]
    pub(super) fn kind(&self, i: usize) -> u64 {
        match self.entries[i].kind {
            EntryKind::IriInline | EntryKind::IriUnescaped => id_tag::IRI,
            EntryKind::BlankInline | EntryKind::BlankUnescaped => id_tag::BLANK_NODE,
            EntryKind::SimpleInline
            | EntryKind::SimpleUnescaped
            | EntryKind::LangInline
            | EntryKind::LangUnescaped
            | EntryKind::TypedInline
            | EntryKind::TypedUnescaped => id_tag::LITERAL,
            #[cfg(feature = "rdf-12")]
            EntryKind::DirLangInline(_) | EntryKind::DirLangUnescaped(_) => id_tag::LITERAL,
            #[cfg(feature = "rdf-12")]
            EntryKind::Triple => id_tag::TRIPLE_TERM,
        }
    }

    #[inline]
    pub(super) fn term_ref(&self, i: usize) -> TermRef<'_> {
        let e = &self.entries[i];
        match e.kind {
            EntryKind::IriInline => TermRef::NamedNode(NamedNodeRef::new_unchecked(utf8_slice(
                &self.nt_arena,
                e.nt_start + 1,
                e.nt_end - 1,
            ))),
            EntryKind::IriUnescaped => TermRef::NamedNode(NamedNodeRef::new_unchecked(utf8_slice(
                &self.unescaped,
                e.a,
                e.b,
            ))),
            EntryKind::BlankInline => TermRef::BlankNode(BlankNodeRef::new_unchecked(utf8_slice(
                &self.nt_arena,
                e.nt_start + 2,
                e.nt_end,
            ))),
            EntryKind::BlankUnescaped => TermRef::BlankNode(BlankNodeRef::new_unchecked(utf8_slice(
                &self.unescaped,
                e.a,
                e.b,
            ))),
            EntryKind::SimpleInline => TermRef::Literal(LiteralRef::new_simple_literal(utf8_slice(
                &self.nt_arena,
                e.a,
                e.b,
            ))),
            EntryKind::SimpleUnescaped => TermRef::Literal(LiteralRef::new_simple_literal(utf8_slice(
                &self.unescaped,
                e.a,
                e.b,
            ))),
            EntryKind::LangInline => TermRef::Literal(LiteralRef::new_language_tagged_literal_unchecked(
                utf8_slice(&self.nt_arena, e.nt_start + 1, e.a),
                utf8_slice(&self.nt_arena, e.b, e.c),
            )),
            EntryKind::LangUnescaped => TermRef::Literal(LiteralRef::new_language_tagged_literal_unchecked(
                utf8_slice(&self.unescaped, e.a, e.b),
                utf8_slice(&self.unescaped, e.b, e.c),
            )),
            #[cfg(feature = "rdf-12")]
            EntryKind::DirLangInline(dir) => TermRef::Literal(
                LiteralRef::new_directional_language_tagged_literal_unchecked(
                    utf8_slice(&self.nt_arena, e.nt_start + 1, e.a),
                    utf8_slice(&self.nt_arena, e.b, e.c),
                    dir,
                ),
            ),
            #[cfg(feature = "rdf-12")]
            EntryKind::DirLangUnescaped(dir) => TermRef::Literal(
                LiteralRef::new_directional_language_tagged_literal_unchecked(
                    utf8_slice(&self.unescaped, e.a, e.b),
                    utf8_slice(&self.unescaped, e.b, e.c),
                    dir,
                ),
            ),
            EntryKind::TypedInline => TermRef::Literal(LiteralRef::new_typed_literal(
                utf8_slice(&self.nt_arena, e.nt_start + 1, e.a),
                NamedNodeRef::new_unchecked(utf8_slice(&self.nt_arena, e.b, e.c)),
            )),
            EntryKind::TypedUnescaped => TermRef::Literal(LiteralRef::new_typed_literal(
                utf8_slice(&self.unescaped, e.a, e.b),
                NamedNodeRef::new_unchecked(utf8_slice(&self.unescaped, e.b, e.c)),
            )),
            #[cfg(feature = "rdf-12")]
            EntryKind::Triple => TermRef::Triple(&self.triples[e.a as usize]),
        }
    }

    pub(super) fn heap_bytes(&self) -> usize {
        #[cfg(feature = "rdf-12")]
        let triple_bytes = std::mem::size_of_val(&*self.triples);
        #[cfg(not(feature = "rdf-12"))]
        let triple_bytes = 0;
        std::mem::size_of::<Self>()
            + std::mem::size_of_val(&*self.ids)
            + self.nt_arena.len()
            + self.unescaped.len()
            + std::mem::size_of_val(&*self.entries)
            + triple_bytes
    }
}

fn bad(s: &'static str) -> io::Error {
    io::Error::new(ErrorKind::InvalidData, s)
}
fn put_varint(out: &mut Vec<u8>, mut v: u64) {
    while v >= 0x80 { out.push(v as u8 | 0x80); v >>= 7 }
    out.push(v as u8);
}
fn get_varint(data: &[u8], pos: &mut usize) -> io::Result<u64> {
    let mut v = 0u64;
    for shift in (0..64).step_by(7) {
        let b = *data.get(*pos).ok_or_else(|| bad("truncated term header"))?;
        *pos += 1;
        if shift == 63 && b > 1 { return Err(bad("varint overflow")) }
        v |= u64::from(b & 0x7f) << shift;
        if b & 0x80 == 0 {
            // One canonical encoding per value: no trailing zero groups.
            if b == 0 && shift > 0 { return Err(bad("noncanonical varint")) }
            return Ok(v);
        }
    }
    Err(bad("varint overflow"))
}

/// Encode at most 256 ID/term pairs. The caller determines and validates order.
///
/// `lean` (`RDFDID03`, #105): each entry is `varint(ID - previous ID)` (the block's first entry: `varint(ID)`), then
/// `varint(prefix)`, `varint(suffix length)` and the suffix bytes. IDs ascend within a block, and 99.6% of entries are
/// the previous ID + 1, so the framing is usually 3 bytes instead of 16. Otherwise (`RDFDID01`/`RDFDID02`): an 8-byte
/// ID and two 4-byte lengths.
pub(super) fn encode(entries: &[(TermId, Term)], lean: bool) -> io::Result<Vec<u8>> {
    if entries.is_empty() || entries.len() > 256 {
        return Err(bad("invalid term block count"));
    }
    let mut result = Vec::new();
    result.extend_from_slice(&(entries.len() as u16).to_le_bytes());
    let mut previous = String::new();
    let mut current = String::new();
    let mut previous_id: Option<u64> = None;
    for (id, term) in entries {
        if id.0 == 0 {
            return Err(bad("zero term ID"));
        }
        current.clear();
        let _ = write!(&mut current, "{term}");
        let text = current.as_bytes();
        if text.len() > MAX_TERM {
            return Err(bad("term too large"));
        }
        let prefix = text
            .iter()
            .zip(previous.as_bytes())
            .take_while(|(a, b)| a == b)
            .count();
        let suffix = &text[prefix..];
        if lean {
            let delta = match previous_id {
                None => id.0,
                Some(p) => id.0.checked_sub(p).filter(|d| *d > 0).ok_or_else(|| bad("term IDs not ascending in a block"))?,
            };
            put_varint(&mut result, delta);
            put_varint(&mut result, prefix as u64);
            put_varint(&mut result, suffix.len() as u64);
        } else {
            result.extend_from_slice(&id.0.to_le_bytes());
            result.extend_from_slice(&(prefix as u32).to_le_bytes());
            result.extend_from_slice(&(suffix.len() as u32).to_le_bytes());
        }
        previous_id = Some(id.0);
        result.extend_from_slice(suffix);
        if result.len() > MAX_BLOCK {
            return Err(bad("term block too large"));
        }
        std::mem::swap(&mut previous, &mut current);
    }
    Ok(result)
}
fn push_parsed_term(
    term: Term,
    nt_start: u32,
    nt_end: u32,
    unescaped: &mut Vec<u8>,
    #[cfg(feature = "rdf-12")] triples: &mut Vec<triplelight_rdf::Triple>,
) -> io::Result<EntryMeta> {
    let push_bytes = |buf: &mut Vec<u8>, s: &str| -> io::Result<(u32, u32)> {
        let start = u32::try_from(buf.len()).map_err(|_| bad("term block too large"))?;
        buf.extend_from_slice(s.as_bytes());
        let end = u32::try_from(buf.len()).map_err(|_| bad("term block too large"))?;
        Ok((start, end))
    };
    match term {
        Term::NamedNode(node) => {
            let (a, b) = push_bytes(unescaped, node.as_str())?;
            Ok(EntryMeta { nt_start, nt_end, a, b, c: 0, kind: EntryKind::IriUnescaped })
        }
        Term::BlankNode(node) => {
            let (a, b) = push_bytes(unescaped, node.as_str())?;
            Ok(EntryMeta { nt_start, nt_end, a, b, c: 0, kind: EntryKind::BlankUnescaped })
        }
        Term::Literal(lit) => {
            let lr = lit.as_ref();
            let (a, b) = push_bytes(unescaped, lr.value())?;
            #[cfg(feature = "rdf-12")]
            if let (Some(lang), Some(dir)) = (lr.language(), lr.direction()) {
                let (_, c) = push_bytes(unescaped, lang)?;
                return Ok(EntryMeta { nt_start, nt_end, a, b, c, kind: EntryKind::DirLangUnescaped(dir) });
            }
            if let Some(lang) = lr.language() {
                let (_, c) = push_bytes(unescaped, lang)?;
                Ok(EntryMeta { nt_start, nt_end, a, b, c, kind: EntryKind::LangUnescaped })
            } else if lr.datatype() == triplelight_rdf::vocab::xsd::STRING {
                Ok(EntryMeta { nt_start, nt_end, a, b, c: 0, kind: EntryKind::SimpleUnescaped })
            } else {
                let (_, c) = push_bytes(unescaped, lr.datatype().as_str())?;
                Ok(EntryMeta { nt_start, nt_end, a, b, c, kind: EntryKind::TypedUnescaped })
            }
        }
        #[cfg(feature = "rdf-12")]
        Term::Triple(triple) => {
            let idx = u32::try_from(triples.len()).map_err(|_| bad("term block too large"))?;
            triples.push(*triple);
            Ok(EntryMeta { nt_start, nt_end, a: idx, b: 0, c: 0, kind: EntryKind::Triple })
        }
    }
}

fn parse_fallback(
    strval: &str,
    nt_start: u32,
    nt_end: u32,
    unescaped: &mut Vec<u8>,
    #[cfg(feature = "rdf-12")] triples: &mut Vec<triplelight_rdf::Triple>,
) -> io::Result<EntryMeta> {
    let term: Term = strval.parse().map_err(|_| bad("invalid RDF term"))?;
    push_parsed_term(
        term,
        nt_start,
        nt_end,
        unescaped,
        #[cfg(feature = "rdf-12")]
        triples,
    )
}

/// Fast structural N-Triples parser for SHA-256-verified blocks (`canonical == false`): skips RFC 3987 IRI, BCP 47
/// language-tag, and blank-node identifier validation while still rejecting malformed framing and falling back to
/// `Term::from_str` for escapes, uppercase language tags, and RDF 1.2 triple terms.
fn parse_entry_fast(
    strval: &str,
    checked_iri_prefix: usize,
    nt_start: u32,
    nt_end: u32,
    unescaped: &mut Vec<u8>,
    #[cfg(feature = "rdf-12")] triples: &mut Vec<triplelight_rdf::Triple>,
) -> io::Result<EntryMeta> {
    let bytes = strval.as_bytes();
    let Some(&first) = bytes.first() else {
        return Err(bad("invalid RDF term"));
    };
    #[cfg(feature = "rdf-12")]
    if bytes.starts_with(b"<<(") {
        return parse_fallback(strval, nt_start, nt_end, unescaped, triples);
    }
    match first {
        b'<' => {
            if bytes.len() < 2 || bytes[bytes.len() - 1] != b'>' {
                return Err(bad("invalid RDF term"));
            }
            // An inline IRI sharing its predecessor's prefix also shares
            // those structural checks. The prefix may end mid-character,
            // so UTF-8 is always checked on the complete reconstructed term.
            for &b in &bytes[checked_iri_prefix.max(1)..bytes.len() - 1] {
                if b == b'\\' {
                    return parse_fallback(
                        strval,
                        nt_start,
                        nt_end,
                        unescaped,
                        #[cfg(feature = "rdf-12")]
                        triples,
                    );
                }
                if b <= 0x20 || b == b'<' || b == b'>' {
                    return Err(bad("invalid RDF term"));
                }
            }
            Ok(EntryMeta { nt_start, nt_end, a: 0, b: 0, c: 0, kind: EntryKind::IriInline })
        }
        b'_' => {
            if !bytes.starts_with(b"_:") || bytes.len() < 3 {
                return Err(bad("invalid RDF term"));
            }
            if bytes[2..].iter().any(|&b| b <= 0x20) {
                return Err(bad("invalid RDF term"));
            }
            Ok(EntryMeta { nt_start, nt_end, a: 0, b: 0, c: 0, kind: EntryKind::BlankInline })
        }
        b'"' => {
            let mut close = 1usize;
            while close < bytes.len() {
                match bytes[close] {
                    b'"' => break,
                    b'\\' => {
                        return parse_fallback(
                            strval,
                            nt_start,
                            nt_end,
                            unescaped,
                            #[cfg(feature = "rdf-12")]
                            triples,
                        );
                    }
                    _ => close += 1,
                }
            }
            if close == bytes.len() {
                return Err(bad("invalid RDF term"));
            }
            let val_end = nt_start + close as u32;
            let rest = &bytes[close + 1..];
            if rest.is_empty() {
                return Ok(EntryMeta {
                    nt_start,
                    nt_end,
                    a: nt_start + 1,
                    b: val_end,
                    c: 0,
                    kind: EntryKind::SimpleInline,
                });
            }
            if let Some(lang_bytes) = rest.strip_prefix(b"@") {
                if lang_bytes.is_empty() {
                    return Err(bad("invalid RDF term"));
                }
                for &b in lang_bytes {
                    if b.is_ascii_uppercase() {
                        return parse_fallback(
                            strval,
                            nt_start,
                            nt_end,
                            unescaped,
                            #[cfg(feature = "rdf-12")]
                            triples,
                        );
                    }
                    if !(b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-') {
                        return Err(bad("invalid RDF term"));
                    }
                }
                let lang_start = val_end + 2;
                #[cfg(feature = "rdf-12")]
                if let Some(dash) = lang_bytes.windows(2).position(|w| w == b"--") {
                    if dash == 0 {
                        return Err(bad("invalid RDF term"));
                    }
                    let dir = match &lang_bytes[dash + 2..] {
                        b"ltr" => triplelight_rdf::BaseDirection::Ltr,
                        b"rtl" => triplelight_rdf::BaseDirection::Rtl,
                        _ => return Err(bad("invalid RDF term")),
                    };
                    return Ok(EntryMeta {
                        nt_start,
                        nt_end,
                        a: val_end,
                        b: lang_start,
                        c: lang_start + dash as u32,
                        kind: EntryKind::DirLangInline(dir),
                    });
                }
                return Ok(EntryMeta {
                    nt_start,
                    nt_end,
                    a: val_end,
                    b: lang_start,
                    c: nt_end,
                    kind: EntryKind::LangInline,
                });
            }
            if let Some(dt_framed) = rest.strip_prefix(b"^^<") {
                let Some(dt) = dt_framed.strip_suffix(b">") else {
                    return Err(bad("invalid RDF term"));
                };
                for &b in dt {
                    if b == b'\\' {
                        return parse_fallback(
                            strval,
                            nt_start,
                            nt_end,
                            unescaped,
                            #[cfg(feature = "rdf-12")]
                            triples,
                        );
                    }
                    if b <= 0x20 || b == b'<' || b == b'>' {
                        return Err(bad("invalid RDF term"));
                    }
                }
                if dt == XSD_STRING {
                    return Ok(EntryMeta {
                        nt_start,
                        nt_end,
                        a: nt_start + 1,
                        b: val_end,
                        c: 0,
                        kind: EntryKind::SimpleInline,
                    });
                }
                return Ok(EntryMeta {
                    nt_start,
                    nt_end,
                    a: val_end,
                    b: val_end + 4,
                    c: nt_end - 1,
                    kind: EntryKind::TypedInline,
                });
            }
            if rest[0].is_ascii_whitespace() {
                return parse_fallback(
                    strval,
                    nt_start,
                    nt_end,
                    unescaped,
                    #[cfg(feature = "rdf-12")]
                    triples,
                );
            }
            Err(bad("invalid RDF term"))
        }
        _ => parse_fallback(
            strval,
            nt_start,
            nt_end,
            unescaped,
            #[cfg(feature = "rdf-12")]
            triples,
        ),
    }
}

/// A raw IRI's canonical rendering is exactly '<', its validated bytes,
/// then '>'. Escapes and RDF 1.2 triple terms still require the full parser.
pub(super) fn canonical_iri(text: &str) -> Option<NamedNodeRef<'_>> {
    NamedNodeRef::new(text.strip_prefix('<')?.strip_suffix('>')?).ok()
}

/// Decode a complete bounded block into a flat-arena `DecodedBlock`. `lean` as for `encode`.
///
/// `canonical`: validate every term and require its stored text to equal its canonical rendering.
/// The read path (block-cache misses on SHA-256-verified blocks) skips it and uses structural framing; `verify`
/// (`check_text_order`) runs it on every block.
pub(super) fn decode_block(data: &[u8], lean: bool, canonical: bool) -> io::Result<DecodedBlock> {
    if data.len() > MAX_BLOCK {
        return Err(bad("term block too large"));
    }
    if data.len() < 2 {
        return Err(bad("truncated term block"));
    }
    let count = u16::from_le_bytes(data[..2].try_into().unwrap()) as usize;
    if count == 0 || count > 256 {
        return Err(bad("invalid term block count"));
    }
    let mut pos = 2usize;
    let mut ids = Vec::with_capacity(count);
    let mut nt_arena = Vec::with_capacity(data.len().saturating_mul(2));
    let mut unescaped = Vec::new();
    let mut entries = Vec::with_capacity(count);
    #[cfg(feature = "rdf-12")]
    let mut triples = Vec::new();
    let mut canonical_buf = String::new();
    let mut prev_start = 0usize;
    let mut prev_len = 0usize;
    let mut inline_iri_end = 0usize;
    let mut previous_id: Option<u64> = None;
    for _ in 0..count {
        let (id, prefix, suffix, header) = if lean {
            let mut p = pos;
            let delta = get_varint(data, &mut p)?;
            let id = match previous_id {
                None => delta,
                Some(prev) => prev
                    .checked_add(delta)
                    .filter(|_| delta > 0)
                    .ok_or_else(|| bad("invalid term block prefix or ID"))?,
            };
            let prefix = usize::try_from(get_varint(data, &mut p)?).map_err(|_| bad("term too large"))?;
            let suffix = usize::try_from(get_varint(data, &mut p)?).map_err(|_| bad("term too large"))?;
            (TermId(id), prefix, suffix, p)
        } else {
            let header = pos
                .checked_add(16)
                .filter(|v| *v <= data.len())
                .ok_or_else(|| bad("truncated term header"))?;
            let id = TermId(u64::from_le_bytes(data[pos..pos + 8].try_into().unwrap()));
            let prefix = u32::from_le_bytes(data[pos + 8..pos + 12].try_into().unwrap()) as usize;
            let suffix = u32::from_le_bytes(data[pos + 12..header].try_into().unwrap()) as usize;
            (id, prefix, suffix, header)
        };
        previous_id = Some(id.0);
        let end = header
            .checked_add(suffix)
            .filter(|v| *v <= data.len())
            .ok_or_else(|| bad("truncated term suffix"))?;
        let _length = prefix
            .checked_add(suffix)
            .filter(|v| *v <= MAX_TERM)
            .ok_or_else(|| bad("term too large"))?;
        if id.0 == 0 || prefix > prev_len {
            return Err(bad("invalid term block prefix or ID"));
        }
        let nt_start = nt_arena.len();
        if prefix > 0 {
            nt_arena.extend_from_within(prev_start..prev_start + prefix);
        }
        nt_arena.extend_from_slice(&data[header..end]);
        let nt_end = nt_arena.len();
        prev_start = nt_start;
        prev_len = nt_end - nt_start;
        let nt_start_u32 = u32::try_from(nt_start).map_err(|_| bad("term block too large"))?;
        let nt_end_u32 = u32::try_from(nt_end).map_err(|_| bad("term block too large"))?;
        let strval = std::str::from_utf8(&nt_arena[nt_start..nt_end]).map_err(|_| bad("invalid term UTF-8"))?;
        let meta = if canonical && canonical_iri(strval).is_some() {
            EntryMeta { nt_start: nt_start_u32, nt_end: nt_end_u32, a: 0, b: 0, c: 0, kind: EntryKind::IriInline }
        } else if canonical {
            let term: Term = strval.parse().map_err(|_| bad("invalid RDF term"))?;
            canonical_buf.clear();
            let _ = write!(&mut canonical_buf, "{term}");
            if canonical_buf != strval {
                return Err(bad("noncanonical RDF term"));
            }
            push_parsed_term(
                term,
                nt_start_u32,
                nt_end_u32,
                &mut unescaped,
                #[cfg(feature = "rdf-12")]
                &mut triples,
            )?
        } else {
            parse_entry_fast(
                strval,
                prefix.min(inline_iri_end),
                nt_start_u32,
                nt_end_u32,
                &mut unescaped,
                #[cfg(feature = "rdf-12")]
                &mut triples,
            )?
        };
        // A copied closing '>' must still be checked if the new term
        // continues past it. Escaped and non-IRI entries give no shortcut.
        inline_iri_end = if matches!(meta.kind, EntryKind::IriInline) { prev_len - 1 } else { 0 };
        ids.push(id);
        entries.push(meta);
        pos = end;
    }
    if pos != data.len() {
        return Err(bad("trailing term block bytes"));
    }
    Ok(DecodedBlock {
        ids: ids.into_boxed_slice(),
        nt_arena: nt_arena.into_boxed_slice(),
        unescaped: unescaped.into_boxed_slice(),
        entries: entries.into_boxed_slice(),
        #[cfg(feature = "rdf-12")]
        triples: triples.into_boxed_slice(),
    })
}

#[cfg(test)]
pub(super) fn decode(data: &[u8], lean: bool, canonical: bool) -> io::Result<Vec<(TermId, Term)>> {
    let block = decode_block(data, lean, canonical)?;
    Ok((0..block.len())
        .map(|i| (block.ids()[i], block.term_ref(i).into_owned()))
        .collect())
}
#[cfg(test)]
mod tests {
    use super::*;
    use triplelight_rdf::{BlankNode, Literal, NamedNode};
    #[test]
    fn terms_roundtrip_and_malformed_blocks_fail() {
        let terms = vec![
            (TermId(1), NamedNode::new("urn:é").unwrap().into()),
            (TermId(2), BlankNode::new("node1").unwrap().into()),
            (
                TermId(3),
                Literal::new_language_tagged_literal("hello", "en")
                    .unwrap()
                    .into(),
            ),
            (
                TermId(u64::MAX),
                Literal::new_simple_literal("hello world").into(),
            ),
        ];
        let bytes = encode(&terms, false).unwrap();
        assert_eq!(decode(&bytes, false, true).unwrap(), terms);
        for n in 0..bytes.len() {
            assert!(decode(&bytes[..n], false, true).is_err());
        }
        let mut badbytes = bytes.clone();
        badbytes[10..14].copy_from_slice(&u32::MAX.to_le_bytes());
        assert!(decode(&badbytes, false, true).is_err());
        let mut extra = bytes;
        extra.push(0);
        assert!(decode(&extra, false, true).is_err());
    }
    #[test]
    fn lean_blocks_roundtrip_shrink_and_reject_malformed_input() {
        let iri = |i: u64| -> Term { NamedNode::new(format!("http://example.org/resource/item{i:06}")).unwrap().into() };
        // Consecutive IDs, as in most blocks, plus a gap and a large final ID.
        let mut terms: Vec<(TermId, Term)> = (0..200u64).map(|i| (TermId((1 << 60) | (i + 1)), iri(i))).collect();
        terms.push((TermId((1 << 60) | 10_000), iri(10_000)));
        terms.push((TermId(u64::MAX), Literal::new_simple_literal("é and a long tail".repeat(20)).into()));
        let lean = encode(&terms, true).unwrap();
        let old = encode(&terms, false).unwrap();
        assert_eq!(decode(&lean, true, true).unwrap(), terms);
        assert_eq!(decode(&old, false, true).unwrap(), terms);
        assert!(old.len() - lean.len() >= 12 * 200, "framing shrinks by about 13 bytes per entry: {} against {}", lean.len(), old.len());
        for n in 0..lean.len() { assert!(decode(&lean[..n], true, true).is_err(), "truncated at {n}") }
        let mut extra = lean.clone();
        extra.push(0);
        assert!(decode(&extra, true, true).is_err());
        // A zero ID delta (a repeated ID) and a noncanonical varint are refused.
        let mut dup = vec![2, 0];
        for (id, _) in [(5u64, ()), (0, ())] { put_varint(&mut dup, id); put_varint(&mut dup, 0); put_varint(&mut dup, 3); dup.extend_from_slice(b"<a>") }
        assert!(decode(&dup, true, true).is_err());
        let mut pos = 0;
        assert!(get_varint(&[0x81, 0x00], &mut pos).is_err());
        assert!(encode(&[(TermId(5), iri(1)), (TermId(5), iri(2))], true).is_err(), "IDs must ascend in a lean block");
    }
    #[test]
    fn canonical_iris_match_full_parsing_and_rendering() {
        let check = |text: &str| {
            let expected = text.parse::<Term>().ok().filter(|term| term.to_string() == text);
            let mut block = vec![1, 0];
            for value in [1 << 60, 0, text.len() as u64] {
                put_varint(&mut block, value);
            }
            block.extend_from_slice(text.as_bytes());
            let actual = decode_block(&block, true, true).ok();
            assert_eq!(actual.as_ref().map(|b| b.term_ref(0).into_owned()), expected, "{text:?}");
            if let Some(b) = actual {
                assert!(b.unescaped.is_empty(), "{text:?}");
            }
        };
        for value in [
            "<>", "<relative>", "<urn:>", "<urn:é>", "<urn:a#b#c>", "<urn:a%2F>",
            "<http://[2001:db8::1]>", "<http://[invalid]>", "<urn:a><urn:b>",
            r"<urn:\u0041>", r"<urn:\U00000041>", "<urn:%>", " <urn:a>", "<urn:a> ",
        ] {
            check(value);
        }
        for byte in 0..=127u8 {
            for separator in ['/', ':', '?', '#', '%', '>', '\\'] {
                check(&format!("<http://x{separator}{}1>", char::from(byte)));
            }
        }
    }

    #[test]
    fn noncanonical_text_is_refused_only_when_canonical_is_checked() {
        // `"a"^^xsd:string` parses, but serializes as `"a"`: text an older or a buggy writer could have stored.
        let text = br#""a"^^<http://www.w3.org/2001/XMLSchema#string>"#;
        let mut block = vec![1, 0];
        put_varint(&mut block, (3 << 60) | 1);
        put_varint(&mut block, 0);
        put_varint(&mut block, text.len() as u64);
        block.extend_from_slice(text);
        assert!(decode(&block, true, true).is_err(), "verify refuses noncanonical text");
        let rows = decode(&block, true, false).unwrap();
        assert_eq!(rows[0].1.to_string(), "\"a\"", "the read path takes the parsed term");
        // Text that does not parse is refused either way.
        let mut bad = vec![1, 0];
        put_varint(&mut bad, 1);
        put_varint(&mut bad, 0);
        put_varint(&mut bad, 3);
        bad.extend_from_slice(b"<a ");
        assert!(decode(&bad, true, false).is_err());
    }
    #[test]
    fn shared_iri_prefix_preserves_utf8_escapes_and_framing_checks() {
        // The common byte prefix ends halfway through a two-byte character.
        let iri = |s| Term::from(NamedNode::new(s).unwrap());
        let rows = vec![
            (TermId(1), iri("urn:é0")),
            (TermId(2), iri("urn:è1")),
            (TermId(3), iri("urn:è1")),
            (TermId(4), iri("urn:é2")),
        ];
        for lean in [false, true] {
            let bytes = encode(&rows, lean).unwrap();
            assert_eq!(decode(&bytes, lean, false).unwrap(), rows);
            assert_eq!(decode(&bytes, lean, true).unwrap(), rows);
        }

        // A noncanonical escape must be parsed again even if the backslash
        // was copied from the previous term rather than read from the suffix.
        let pair = |first: &[u8], shared: usize, suffix: &[u8]| {
            let mut raw = vec![2, 0];
            for (prefix, bytes) in [(0, first), (shared, suffix)] {
                put_varint(&mut raw, 1);
                put_varint(&mut raw, prefix as u64);
                put_varint(&mut raw, bytes.len() as u64);
                raw.extend_from_slice(bytes);
            }
            decode(&raw, true, false)
        };
        let escaped = br"<urn:\u00E9>";
        let decoded = pair(escaped, escaped.len() - 2, b"8>").unwrap();
        assert_eq!(decoded, vec![(TermId(1), iri("urn:é")), (TermId(2), iri("urn:è"))]);
        let first = "<urn:é>".as_bytes();
        assert!(pair(first, 6, b"x>").is_err(), "invalid UTF-8 across the join");
        assert!(pair(first, first.len(), b"x>").is_err(), "copied closing delimiter");
        assert!(pair(first, 5, b" bad>").is_err(), "invalid suffix");
        assert!(pair(first, 5, br"\z>").is_err(), "invalid escape");
    }
    #[test]
    fn decoded_block_fast_path_matches_canonical_and_rejects_malformed_framing() {
        let terms = vec![
            (TermId((1 << 60) | 1), NamedNode::new("http://example.org/a").unwrap().into()),
            (TermId((1 << 60) | 2), NamedNode::new("urn:é/path").unwrap().into()),
            (TermId((2 << 60) | 1), BlankNode::new("b0").unwrap().into()),
            (TermId((3 << 60) | 1), Literal::new_simple_literal("plain").into()),
            (TermId((3 << 60) | 2), Literal::new_language_tagged_literal("bonjour", "fr-ca").unwrap().into()),
            (
                TermId((3 << 60) | 3),
                Literal::new_typed_literal("42", NamedNode::new("http://www.w3.org/2001/XMLSchema#integer").unwrap()).into(),
            ),
        ];
        let encoded = encode(&terms, true).unwrap();
        let fast = decode_block(&encoded, true, false).unwrap();
        let strict = decode_block(&encoded, true, true).unwrap();
        assert_eq!(fast.len(), terms.len());
        assert!(!fast.is_empty());
        assert!(fast.unescaped.is_empty(), "unescaped arena stays empty for blocks without escapes");
        assert!(fast.heap_bytes() > fast.nt_arena.len());
        for (i, (id, term)) in terms.iter().enumerate() {
            assert_eq!(fast.ids()[i], *id);
            assert_eq!(fast.term_ref(i), term.as_ref());
            assert_eq!(strict.term_ref(i), term.as_ref());
            assert_eq!(fast.nt_bytes(i), term.to_string().as_bytes());
            assert_eq!(fast.kind(i), id.0 >> 60);
        }
        // Escaped literal uses the fallback path and still produces identical TermRef.
        let escaped = vec![(TermId((3 << 60) | 9), Literal::new_simple_literal("line1\n\"line2\"\\").into())];
        let esc_bytes = encode(&escaped, true).unwrap();
        let esc_block = decode_block(&esc_bytes, true, false).unwrap();
        assert!(!esc_block.unescaped.is_empty());
        assert_eq!(esc_block.term_ref(0), escaped[0].1.as_ref());
        // Malformed framing is rejected on the fast path.
        for bad_text in [
            b"" as &[u8],
            b"<a ",
            b"<a><b>",
            b"<a b>",
            b"_:",
            b"_:a b",
            b"\"unclosed",
            b"\"a\"@",
            b"\"a\"@en!",
            b"\"a\"^^<http://example.org/dt",
            b"\"a\"^^<http://example.org/dt>x",
            b"\"bad\\z\"",
            b"not-a-term",
            &[b'"', 0xff, b'"'],
        ] {
            let mut raw = vec![1, 0];
            put_varint(&mut raw, 1);
            put_varint(&mut raw, 0);
            put_varint(&mut raw, bad_text.len() as u64);
            raw.extend_from_slice(bad_text);
            assert!(decode_block(&raw, true, false).is_err(), "expected error for {bad_text:?}");
        }
    }
}

/// `RDFDID04` (#105): a one-byte codec tag, then the lean block (`encode(_, true)`): stored as is (`RAW`), or as one
/// zstd frame (`ZSTD`). The dictionary writer compresses literal blocks, whose text front coding barely shrinks
/// (`docs/literal-compression-v1/`), and only when that is smaller; IRI blocks stay raw.
pub(super) const RAW: u8 = 0;
pub(super) const ZSTD: u8 = 1;
const ZSTD_LEVEL: i32 = 3;

pub(super) fn encode_tagged(entries: &[(TermId, Term)], compress: bool) -> io::Result<Vec<u8>> {
    let lean = encode(entries, true)?;
    if compress {
        let packed = zstd::bulk::compress(&lean, ZSTD_LEVEL)?;
        if packed.len() < lean.len() {
            let mut out = Vec::with_capacity(packed.len() + 1);
            out.push(ZSTD);
            out.extend_from_slice(&packed);
            return Ok(out);
        }
    }
    let mut out = Vec::with_capacity(lean.len() + 1);
    out.push(RAW);
    out.extend_from_slice(&lean);
    Ok(out)
}

/// Decodes an `RDFDID04` block into a `DecodedBlock`; `canonical` as for `decode_block`. A zstd frame may not expand
/// past the largest lean block.
pub(super) fn decode_tagged_block(data: &[u8], canonical: bool) -> io::Result<DecodedBlock> {
    match data.split_first() {
        Some((&RAW, rest)) => decode_block(rest, true, canonical),
        Some((&ZSTD, rest)) => {
            let lean = zstd::bulk::decompress(rest, MAX_BLOCK).map_err(|_| bad("invalid compressed term block"))?;
            decode_block(&lean, true, canonical)
        }
        _ => Err(bad("invalid term block codec")),
    }
}

#[cfg(test)]
pub(super) fn decode_tagged(data: &[u8], canonical: bool) -> io::Result<Vec<(TermId, Term)>> {
    let block = decode_tagged_block(data, canonical)?;
    Ok((0..block.len())
        .map(|i| (block.ids()[i], block.term_ref(i).into_owned()))
        .collect())
}

#[cfg(test)]
mod tagged_tests {
    use super::*;
    use triplelight_rdf::{Literal, NamedNode};
    #[test]
    fn literal_blocks_compress_round_trip_and_reject_bad_frames() {
        let words = ["alpha", "beta", "gamma", "delta", "epsilon", "zeta"];
        let lits: Vec<(TermId, Term)> = (0..200u64)
            .map(|i| (TermId((3 << 60) | (i + 1)), Literal::new_language_tagged_literal(
                (0..40).map(|k| words[((i * 7 + k * 3) % 6) as usize]).collect::<Vec<_>>().join(" "), "en").unwrap().into()))
            .collect();
        let packed = encode_tagged(&lits, true).unwrap();
        let raw = encode_tagged(&lits, false).unwrap();
        assert_eq!(packed[0], ZSTD);
        assert_eq!(raw[0], RAW);
        assert!(packed.len() * 2 < raw.len(), "generated text compresses: {} against {}", packed.len(), raw.len());
        assert_eq!(decode_tagged(&packed, true).unwrap(), lits);
        assert_eq!(decode_tagged(&raw, true).unwrap(), lits);
        // An incompressible block is kept raw even when compression is asked for.
        let iri: Vec<(TermId, Term)> = vec![(TermId((1 << 60) | 1), NamedNode::new("urn:x").unwrap().into())];
        assert_eq!(encode_tagged(&iri, true).unwrap()[0], RAW);
        for bad in [vec![], vec![7, 1, 2], vec![ZSTD, 1, 2, 3], packed[..packed.len() - 1].to_vec()] {
            assert!(decode_tagged(&bad, true).is_err());
        }
    }
}
