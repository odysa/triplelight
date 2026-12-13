use super::*;
/// A directory written by `build-disk` (a MANIFEST, no CURRENT) is refused, and left untouched, instead of being
/// opened as a new empty store.
#[test]
fn opening_a_bare_base_as_a_store_is_refused() {
    let dir = std::env::temp_dir().join(format!("rdf-bare-base-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    std::fs::write(dir.join("MANIFEST"), "RDFSNAP6\n").unwrap();
    let err = Store::open(&dir, None, 1).err().expect("a bare base is not a store");
    assert_eq!(err.kind(), std::io::ErrorKind::InvalidInput);
    assert!(err.to_string().contains("build-disk"), "{err}");
    let mut names: Vec<_> = std::fs::read_dir(&dir).unwrap().map(|e| e.unwrap().file_name()).collect();
    names.sort();
    assert_eq!(names, ["MANIFEST"], "nothing was written into the base directory");
    std::fs::remove_dir_all(dir).unwrap();
}
