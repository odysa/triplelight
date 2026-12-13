//! The HTTP path selects a declared, verified view and the off switch retains the ordinary plan.
use std::io::{Read, Write};
use std::net::TcpStream;
use std::time::Duration;

use super::server_spawn::spawn_server;

const QUERY: &str = "SELECT (COUNT(*) AS ?n) WHERE { ?s <urn:p> ?o }";
const DEFINITION: &str = "SELECT ?s (COUNT(*) AS ?w) WHERE { ?s <urn:p> ?o } GROUP BY ?s";

fn post_with_accept(port: u16, path: &str, content_type: &str, body: &str, token: Option<&str>, accept: Option<&str>) -> String {
    let mut stream = TcpStream::connect(("127.0.0.1", port)).unwrap();
    stream
        .set_read_timeout(Some(Duration::from_secs(10)))
        .unwrap();
    let auth = token
        .map(|token| format!("Authorization: Bearer {token}\r\n"))
        .unwrap_or_default();
    let accept = accept.map(|value| format!("Accept: {value}\r\n")).unwrap_or_default();
    write!(stream, "POST {path} HTTP/1.0\r\nHost: localhost\r\nContent-Type: {content_type}\r\n{auth}{accept}Content-Length: {}\r\nConnection: close\r\n\r\n{body}", body.len()).unwrap();
    let mut answer = String::new();
    stream.read_to_string(&mut answer).unwrap();
    answer
}

fn post(port: u16, path: &str, content_type: &str, body: &str, token: Option<&str>) -> String {
    post_with_accept(port, path, content_type, body, token, None)
}

fn stop(mut child: std::process::Child) {
    child.kill().unwrap();
    child.wait().unwrap();
}

#[test]
fn declared_view_http_on_off_and_write_fallback() {
    let dir = std::env::temp_dir().join(format!("tl-http-count-view-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let data = dir.join("data.nt");
    let definition = dir.join("view.rq");
    std::fs::write(
        &data,
        "<urn:a> <urn:p> <urn:b> .\n<urn:a> <urn:p> <urn:c> .\n",
    )
    .unwrap();
    std::fs::write(&definition, DEFINITION).unwrap();
    let declaration = format!("--count-view=v={}", definition.display());
    let (port, child) = spawn_server(
        &dir,
        &[
            "--disk",
            "--init",
            data.to_str().unwrap(),
            &declaration,
            "--build-views",
        ],
        &[("TRIPLELIGHT_VIEWS", "on")],
        Duration::from_secs(30),
    );
    let served = post(port, "/sparql", "application/sparql-query", QUERY, None);
    assert!(
        served.contains(" 200 ") && served.contains("\"value\":\"2\""),
        "{served}"
    );
    let explained = post(port, "/explain", "application/sparql-query", QUERY, None);
    assert!(
        explained.contains("count_view id=v path=view"),
        "{explained}"
    );
    let ordinary_query = "SELECT ?s WHERE { ?s <urn:p> <urn:b> }";
    let ordinary = post(
        port,
        "/sparql",
        "application/sparql-query",
        ordinary_query,
        None,
    );
    assert!(
        ordinary.contains(" 200 ") && ordinary.contains("urn:a"),
        "{ordinary}"
    );
    let served_csv = post_with_accept(port, "/sparql", "application/sparql-query", QUERY, None, Some("text/csv"));
    assert!(served_csv.contains(" 200 ") && served_csv.contains("text/csv"), "{served_csv}");
    let invalid = post(
        port,
        "/sparql",
        "application/sparql-query",
        "SELECT WHERE {",
        None,
    );
    assert!(invalid.contains(" 400 "), "{invalid}");
    stop(child);

    let (port, child) = spawn_server(
        &dir,
        &["--disk", "--read-only", &declaration],
        &[("TRIPLELIGHT_VIEWS", "off")],
        Duration::from_secs(30),
    );
    let plain = post(port, "/sparql", "application/sparql-query", QUERY, None);
    assert_eq!(
        plain.split("\r\n\r\n").last(),
        served.split("\r\n\r\n").last()
    );
    let ordinary_plain = post(
        port,
        "/sparql",
        "application/sparql-query",
        ordinary_query,
        None,
    );
    assert_eq!(
        ordinary_plain.split("\r\n\r\n").last(),
        ordinary.split("\r\n\r\n").last()
    );
    let plain_csv = post_with_accept(port, "/sparql", "application/sparql-query", QUERY, None, Some("text/csv"));
    assert_eq!(plain_csv.split("\r\n\r\n").last(), served_csv.split("\r\n\r\n").last());
    let explained = post(port, "/explain", "application/sparql-query", QUERY, None);
    assert!(
        explained.contains("count_view id=v path=base reason=disabled"),
        "{explained}"
    );
    stop(child);

    let (port, child) = spawn_server(
        &dir,
        &["--disk", &declaration],
        &[
            ("TRIPLELIGHT_VIEWS", "on"),
            ("TRIPLELIGHT_UPDATE_TOKEN", "test-token"),
        ],
        Duration::from_secs(30),
    );
    let update = post(
        port,
        "/update",
        "application/sparql-update",
        "INSERT DATA { <urn:d> <urn:p> <urn:e> }",
        Some("test-token"),
    );
    assert!(update.contains(" 200 "), "{update}");
    let explained = post(port, "/explain", "application/sparql-query", QUERY, None);
    assert!(
        explained.contains("count_view id=v path=base reason=overlay_write"),
        "{explained}"
    );
    let after = post(port, "/sparql", "application/sparql-query", QUERY, None);
    assert!(
        after.contains(" 200 ") && after.contains("\"value\":\"3\""),
        "{after}"
    );
    stop(child);
    std::fs::remove_dir_all(dir).unwrap();
}
