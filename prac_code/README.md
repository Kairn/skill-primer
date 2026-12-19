## Prerequisites

* `uv` - install via `curl -LsSf https://astral.sh/uv/install.sh | sh`.
* `just` - install via `uv tool install rust-just` (in this directory).

Check Python environment with:
```bash
./problems/env_test.py
```
It should print a random number.

## Modules

Each problem is a separately runnable script with it own dependencies and test cases. In principle we stick to standard library only.

Format and lint the code with:
```bash
just lint
```

## Problem List

- [Batch Process Client](./problems/batch_process_client.py) - API client with implicit request batching that is transparent to the user.
- [Health Checking LB](./problems/health_checking_lb.py) - Load balancer with non-blocking automatic health checks.
- [Rate Limiter](./problems/rate_limiter.py) - Multi-tenant weighted rate limiter for concurrent request throttling.
- [Stream Processor](./problems/stream_processor.py) - Asynchronous generator of events from chunked data stream.
- [Circuit Breaker](./problems/circuit_breaker.py) - Circuit breaker for an unreliable API.
- [Idempotent Handler](./problems/idempotent_handler.py) - An idempotent job processing handler that deduplicates requests.
- [LLM Orchestrator](./problems/llm_orchestrator.py) - Implementation of a simple agent loop orchestration pipeline.
- [CLI Parser](./problems/cli_parser.py) - CLI rule and argument parser.
- [Event Bus](./problems/event_bus.py) - An in-process pub-sub event bus.
