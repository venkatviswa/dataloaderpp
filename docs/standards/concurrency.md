# Concurrency and parallelism

Threads, asyncio, subinterpreters and free-threaded builds. Read this before adding any concurrency.

Choose based on workload and measured constraints:

| Workload | First approach | Cautions |
|---|---|---|
| Blocking I/O to many endpoints | `ThreadPoolExecutor` | Set bounds/timeouts; thread-safe clients and shared state |
| High-concurrency async I/O | `asyncio` / `TaskGroup` | Async all the way through; cancellation; limit fan-out |
| Pure-Python CPU-heavy independent tasks | Benchmark `InterpreterPoolExecutor` **and** `ProcessPoolExecutor` | Serialization, startup overhead, extension compatibility |
| CPU-heavy NumPy/native libraries | Benchmark library threading and process/interpreter options | GIL release, wheel compatibility, memory footprint |
| Stateful jobs that must survive crashes | Durable queue/worker infrastructure | Do not rely on in-memory futures for durable delivery |

## Subinterpreters (PEP 734)

`concurrent.interpreters` and `concurrent.futures.InterpreterPoolExecutor` are available in Python 3.14. Subinterpreters can run Python code in true multi-core parallelism while isolating interpreter state. **They are not a default replacement for multiprocessing**:

- Worker functions and transferred data must be compatible with the executor's serialization and isolation model.
- Workers do not share mutable Python objects as ordinary threads do; do not assume a shared cache, connection, or imported module singleton.
- Many third-party C extension packages may not yet be compatible with subinterpreters.
- Startup, data transfer, memory use, error propagation, and performance require benchmarks.
- Use top-level worker functions and simple transferable input/output payloads.

```python
from concurrent.futures import InterpreterPoolExecutor

def square_sum(limit: int) -> int:
    return sum(index * index for index in range(limit))

def parallel_square_sums(limits: list[int]) -> list[int]:
    with InterpreterPoolExecutor(max_workers=4) as executor:
        return list(executor.map(square_sum, limits))
```

This example demonstrates the API; it does **not** prove a speedup for small tasks. Benchmark real workloads and verify package compatibility in the target environment before adopting it.

## Free-threaded CPython awareness

Python 3.14 supports free-threaded builds, but the default CPython build still has different runtime characteristics. Never rely on the GIL as a synchronization guarantee for application invariants. For shared mutable objects use explicit locks, queues, immutable messages, atomics where genuinely supported, or process/interpreter isolation. Test concurrency-sensitive code on the **actual deployed interpreter**, and on a free-threaded build if the product claims to support one.

Dependencies with native extensions may re-enable the GIL or lack free-threaded compatibility; check official package compatibility rather than assuming support. Do not claim speedups without before/after measurements.

## asyncio rules

Use async only when the workload is I/O-bound with real concurrency. When it is:

- **Async all the way down.** An `async def` must not call blocking I/O, `time.sleep()` or a sync HTTP or database client. Use the async client, or move the call off the loop with `asyncio.to_thread`.
- **Structured concurrency.** Start related tasks in an `asyncio.TaskGroup`; do not leave bare `create_task` calls unawaited. Keep a reference to any task that must outlive its creator.
- **Deadlines, not hopes.** Wrap awaits on external systems in `asyncio.timeout(...)`. Per-operation client timeouts are not a total deadline.
- **Bound the fan-out.** Limit concurrent work with a semaphore or a bounded queue; an unbounded `gather` over user-sized input is a denial of service against yourself.
- **Let cancellation through.** Never swallow `asyncio.CancelledError`. Clean up in `finally` or an `async with`, then let it propagate.
- **One event loop owner.** Do not call `asyncio.run()` from inside a running loop, and do not mix it with a framework's own loop (Qt, a web server).
- **Do not mix sync and async clients** for the same resource in one code path. Pick one per layer.
- **Shared state still needs care.** A coroutine can be interrupted at every `await`; guard invariants that span one with a lock.
- **Tests.** Add one async test plugin (`pytest-asyncio` or `anyio`), configure its mode explicitly, and add it only when async tests exist. Drive time with fakes, not `sleep`.
