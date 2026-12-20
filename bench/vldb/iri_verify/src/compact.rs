//! Recognize an exact subset of SPARQL Results JSON. Anything outside this
//! grammar goes back to the general verifier, including every JSON escape.
use super::MAX_RECORD;

const WIDTH: usize = 16;

pub struct Layout {
    prefixes: Vec<Vec<u8>>,
    order: Vec<usize>,
    pub projection: Vec<u8>,
}

// Printable ASCII with no escapes has the same bytes in Python's canonical
// JSON. In particular, DEL must fall back even though it is legal in JSON.
fn quoted<'a>(input: &mut &'a [u8]) -> Option<&'a [u8]> {
    let tail = input.strip_prefix(b"\"")?;
    let end = tail
        .iter()
        .position(|&b| !(b' '..=b'~').contains(&b) || b == b'"' || b == b'\\')?;
    *input = tail[end..].strip_prefix(b"\"")?;
    Some(&tail[..end])
}

impl Layout {
    pub fn parse(data: &[u8]) -> Option<(Self, usize)> {
        let mut rest = data.strip_prefix(br#"{"head":{"vars":["#)?;
        let mut names = Vec::new();
        loop {
            let name = quoted(&mut rest)?;
            if name.is_empty() || names.len() == WIDTH {
                return None;
            }
            names.push(name);
            let Some(next) = rest.strip_prefix(b",") else {
                break;
            };
            rest = next;
        }
        rest = rest
            .strip_prefix(br#"]},"results":{"bindings":["#)
            .or_else(|| rest.strip_prefix(br#"],"version":"1.2"},"results":{"bindings":["#))?;
        let used = data.len() - rest.len();
        if used > MAX_RECORD {
            return None;
        }

        let mut order: Vec<_> = (0..names.len()).collect();
        order.sort_unstable_by_key(|&i| names[i]);
        if order
            .windows(2)
            .any(|pair| names[pair[0]] == names[pair[1]])
        {
            return None;
        }
        // run_queries.canonical uses the default space after each comma
        // for names and compact separators for the typed cells themselves.
        let mut projection = b"[".to_vec();
        for (n, &i) in order.iter().enumerate() {
            if n != 0 {
                projection.extend_from_slice(b", ");
            }
            projection.push(b'"');
            projection.extend_from_slice(names[i]);
            projection.push(b'"');
        }
        projection.push(b']');
        let prefixes = names
            .iter()
            .enumerate()
            .map(|(n, name)| {
                let mut prefix = vec![if n == 0 { b'{' } else { b',' }, b'"'];
                prefix.extend_from_slice(name);
                prefix.extend_from_slice(b"\":");
                prefix
            })
            .collect();
        Some((
            Self {
                prefixes,
                order,
                projection,
            },
            used,
        ))
    }

    pub fn binding(&self, data: &[u8], row: &mut Vec<u8>) -> Option<usize> {
        let mut cells = [&[][..]; WIDTH];
        let mut rest = data;
        for (cell, prefix) in cells.iter_mut().zip(&self.prefixes) {
            let start = rest.strip_prefix(prefix.as_slice())?;
            rest = start.strip_prefix(br#"{"type":"uri","value":"#)?;
            quoted(&mut rest)?;
            rest = rest.strip_prefix(b"}")?;
            *cell = &start[..start.len() - rest.len()];
        }
        rest = rest.strip_prefix(b"}")?;
        let used = data.len() - rest.len();
        if used > MAX_RECORD {
            return None;
        }
        row.clear();
        row.extend_from_slice(b"\n[");
        for (n, &i) in self.order.iter().enumerate() {
            if n != 0 {
                row.push(b',');
            }
            row.extend_from_slice(cells[i]);
        }
        row.push(b']');
        Some(used)
    }
}
