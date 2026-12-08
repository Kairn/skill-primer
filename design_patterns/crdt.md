## Concept

Conflict-free Replicated Data Types (CRDTs) are data structures designed to automatically resolve conflicts of concurrent updates without external coordination. In a distributed system, using CRDT will ensure independent writes coming from separate sources (e.g. cluster leaders) always (mathematically) lead to a deterministic state **eventually**, even when received out of order or more than once (idempotent). This is particularly suitable for applications that need to work offline/locally; it tolerates network partitions and guarantees a consistent outcome without centrally administered write locks.

## Example Walkthrough

This is an illustration of a step-by-step conflict resolution between Alice and Bob both editing a document at the same time; the document starts with text `AB` and is edited locally and then merged together.

![Alice Bob document merge](assets/crdt_doc_edits.svg)

Under this CRDT mechanism, each character has a unique ID (i.e. `<time>@<author>`) and a pointer to the ID preceding it. When writes are merged, each write is directly attached to the character it points to, and if multiple writes point to the same predecessor, they are ordered deterministically (e.g. by time then author) and then inserted. **A deletion does not immediately rips the character (i.e. `B`) off the chain**; it stays hidden to the UI and is kept so it doesn't become an invalid reference if future changes depend on it (also useful for history); the document can be compacted to remove tombstones once all replicas are caught up and safe backups are created.

## Cost

The most important catch with CRDTs is that **convergence does NOT mean semantically correct or intended**. In the document editing example above, we can see that even though the outcome is independent of the order of changes and how they are received, the resulting document might contain unreadable segments after applying them, similar to resolving a code merge conflict (e.g. Git) by blindly accepting both changes can leave the codebase in a bad state. Therefore, CRDTs are naturally non-starters for applications that enforce global invariants or cannot tolerate incorrect states (e.g. one's bank balance becoming negative, when all withdraws are processed before deposits).

Other drawbacks of CRDTs include extra metadata overhead (can be quite significant) in order to manage merge operations and history tracking, and the design complexity for custom data types if no existing library exists for a special use case.
