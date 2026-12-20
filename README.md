# Skill Primer :clubs::diamonds::hearts::spades:

I collect foundational concepts and practices for skilled engineers to deepen and/or refresh their understanding on essential topics. It covers practical coding (in Python), systems fundamentals, distributed system core, and even AI infra & inference.

***No AI** will be used in writing the material.*

## Practical Coding :mortar_board:

Practical problems, generally solvable within 60-90 minutes. No trick questions or LeetCode style puzzles. Meant to practice building real system components, using Python library and idioms, and advanced techniques such as async design and concurrency handling.

See details in [prac_code/](prac_code/README.md).

## System Design Patterns :boar:

Concise yet deep discussions on practical patterns, strategies, and technologies that aid your (classic/traditional) system design tasks. Centered around more advanced topics oriented towards veterans as refresher or exploration of new tools.

### Topics
* [P2P](design_patterns/p2p.md) - Peer-to-peer protocol internals and applications.
* [LB](design_patterns/lb.md) - Load balancing techniques and modern optimizations.
* [Sharding](design_patterns/shard.md) - Sharding/partitioning strategies in real systems and nuances.
* [Throttling](design_patterns/throttling.md) - Throttling (rate limiting) methods for non-trivial applications.
* [GraphQL](design_patterns/gql.md) - GraphQL basics and tradeoffs.
* [CRDT](design_patterns/crdt.md) - Idea behind CRDTs and tradeoffs.

## OS and System Internals :penguin:

Modern operating system (Linux centric) internals every capable programmers should know.

### Topics
* [SMP](systems/smp.md) - Symmetric multiprocessing, CPU scheduling behavior on modern system architectures.
* [RAID](systems/raid.md) - RAID (Redundant Array of Inexpensive Disks) basics and the modern application of this technique.
* [Page Cache](systems/page_cache.md) - Page cache in modern computers.

## AI/LLM Domain :lobster:

Specific domain knowledge on AI inference engineering and infrastructure.

### Topics
* [GPU](ai/gpu.md) - Introduction to GPU (Nvidia focused) architecture and its specialization.
* [Transformer](ai/transformer.md) - Introduction to LLM transform process in modern architecture and the computation required.
* [Quantization](ai/quantization.md) - Quantization strategies with their savings, methods, and requirements.
* [Speculative Decode](ai/spec_decode.md) - The speculative decoding technique in LLM inference.
* [Parallelism](ai/parallelism.md) - Model parallelism strategies for serving frontier models at scale.
