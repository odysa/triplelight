# Strict comparison of all six logical orders on one full image

This is the admission packet. The [original run](../unified-orders/README.md)
covers cold SPO and POS. This [supplement](protocol.json) adds the other
four cold passes and repeats all six with warm inputs. Keep its results
separate from those for the 100M prefix. A complete cold set requires
both original scans as well as these four.

```mermaid
flowchart LR
  subgraph Original
    A[Four-index store] --> B[SPO and POS feeds]
    B --> C[One succinct image]
    B --> D[Cold two-order comparison]
    C --> D
  end
  subgraph Extension
    E[Same store] --> F[Four direct orders]
    E --> G[Reorder SPO and OSP within first-key groups]
    G --> H[SOP and OPS feeds]
    F & H --> I[Strict stream comparator]
    J[Reopen identical image] --> I
  end
```

Require 1,253,567,798 ordered records for each full pass, exact field
equality, strict increase and simultaneous end of stream. The same
succinct reader and output image are used throughout. Producer work for
the two synthesized reference orders is charged. These pipelines include
pipe waits, startup and a reference producer. They test correctness and
the end-to-end cost of checking an order, and cannot establish standalone
reader bandwidth.

The [frozen driver](https://github.com/odysa/triplelight/blob/0f5c7eb8c38f3a40aac53f9993bec6e01637103b/bench/vldb/unified/trial/order_extend.py)
requires a successful parent build. It binds the source files, image,
reader and [new producer](https://github.com/odysa/triplelight/tree/8077ba8e5d3a2ec508d2e46b695792d1d4b1b01a)
to the same Linux boot. Launch PSO, OSP, SOP, OPS cold, followed by SPO,
POS, OSP, PSO, OPS, SOP warm. Check starting kernel residency on the
relevant production file and image before every launch. Preserve
preparation time separately. Apply the 2 GiB pair grant, 24 GiB
address-space limit, 4 GiB disk reserve and 2,700 s phase deadline.
Report every verdict, even for invalid cache starts or partial workers.

`freeze` pins the transfer manifest, VM runner and protocol. Verify with
`sha256sum -c freeze`. The two SHA-256 manifests bind generated binaries
and the driver bundle, which are kept with the private run. The
[offline verifier](recheck-extend.py) authenticates and replays each
captured archive against the parent. This registration includes no
measurements.
