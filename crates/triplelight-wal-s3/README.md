# TripleLight S3 WAL

This optional crate stores TripleLight WAL bytes in an S3 bucket through Apache OpenDAL. It is selected explicitly with `StoreOptions { wal: Box::new(s3_wal) }`; the ordinary file WAL remains the default. The root `triplelight` crate exposes it behind `wal-s3`, while direct users may depend on this crate.

Give each TripleLight store a **dedicated prefix and a single writer**. The local store directory lock does not coordinate writers on different machines. Do not point two live stores at the same prefix. `S3Wal::new` takes an OpenDAL S3 builder and a prefix; the builder supplies bucket, region, endpoint and credentials through OpenDAL. Credentials are never stored or logged by this crate.

```rust
use triplelight::wal_s3::{S3Builder, S3Wal};
use triplelight::store::{NTriplesBase, Store, StoreOptions};

let builder = S3Builder::default().bucket("my-bucket").region("us-east-1");
let wal = S3Wal::new(builder, "stores/reporting-01")?;
let store = Store::open_with_options("/var/lib/reporting-01", None,
    Box::new(NTriplesBase { workers: 1 }), StoreOptions { wal: Box::new(wal) })?;
```

The example assumes OpenDAL obtains credentials from its normal environment or provider chain. Set a bucket, region and dedicated prefix for the deployment. Do not print credentials or use the same prefix for two writers.

One immutable segment is staged per `sync`, then a conditional, atomic head-object PUT records the committed segment count. A failed head PUT leaves the segment uncommitted and safe to overwrite on retry. This count lets replay detect a missing final committed segment. Head writes use `If-Not-Exists` for the first commit and `If-Match` on its previous ETag thereafter, so an earlier timed-out PUT cannot overwrite a later head. Reset and truncate stage a new random generation and switch the same head object after all staged bytes exist. Earlier generations remain in the bucket so a failed switch cannot destroy the previous durable WAL. No object garbage collection is performed. The backend buffers one pending sync batch in memory and reads the active generation on replay or truncate.
