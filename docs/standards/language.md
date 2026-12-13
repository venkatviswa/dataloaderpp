# Python 3.14 language rules

Type hints, annotation semantics, syntax and standard-library choices. Read this before writing or reviewing Python source.

## Python 3.14 type hints and annotation semantics

### Native deferred annotations (PEP 649 / PEP 749)

Python 3.14 defers evaluation of annotations by default. For **new Python-3.14-only modules**:

- Do **not** add `from __future__ import annotations`; that import activates older stringified-annotation semantics and is not needed for ordinary forward references.
- Do **not** write string-literal forward references merely because a type is defined later or refers to itself.
- Use `T | None`, `A | B`, `list[T]`, `dict[K, V]`, `type[T]`, and `collections.abc` types naturally.
- Prefer `type CustomerId = str` or `type Result[T] = ...` for named aliases, and PEP 695-style generic functions/classes where supported by the chosen checker.
- Understand that deferred evaluation is **not** the same as non-evaluation: annotations may execute code when inspected. Forward references may still fail when an introspection consumer demands fully resolved values.

```python
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TreeNode:
    value: str
    children: tuple[TreeNode, ...] = ()


def first[T](items: list[T]) -> T:
    if not items:
        raise ValueError("items must not be empty")
    return items[0]
```

**Introspection:** Prefer `annotationlib.get_annotations()` with an explicit format. `Format.FORWARDREF` can tolerate unresolved names; `Format.VALUE` requests actual values and can raise `NameError`; `Format.STRING` is for approximate source-like representations.

```python
from annotationlib import Format, get_annotations

annotations = get_annotations(TreeNode, format=Format.FORWARDREF)
```

Do not treat `annotationlib` as a security sandbox. Annotation access/introspection can execute arbitrary code. Inspect annotations only from trusted code and never evaluate annotations supplied by untrusted users. Do not depend on undocumented internal annotation attributes.

**Compatibility note:** If you must maintain Python 3.13 or a framework whose typing behavior has not been updated, follow the repository compatibility matrix, document the deliberate exception, and run that matrix in CI.

### Public API typing policy

- Annotate every public function, method, callback, return, and non-obvious module constant. Annotate internal functions when it improves understanding or static checking.
- Use `collections.abc` (`Mapping`, `Sequence`, `Iterable`, `Iterator`, `Callable`) for API-facing abstractions. Use mutable concrete types only when mutation is required.
- Use `Protocol` for injected collaborators, `TypedDict` for known JSON-like mappings, and `dataclass(frozen=True, slots=True)` for immutable internal domain values.
- Use Pydantic by default for untrusted/serialized application boundaries; in an intentionally dependency-free library or trivial pure function, a documented stdlib-only exception is reasonable. Static hints alone do not validate inputs.
- Prefer `Literal`, enums, and discriminated models over undocumented strings and magic integers.
- Avoid a blanket `Any`. Prefer `object` with validation, a well-defined type parameter, or a protocol. Limit `cast()` and `type: ignore` to reviewed interoperability boundaries with explanatory comments.
- Avoid blanket third-party stub imports at runtime. Use `if TYPE_CHECKING:` when a runtime import would cause a cycle or heavyweight optional dependency; verify annotations used by runtime frameworks remain resolvable.

```python
from collections.abc import Mapping
from dataclasses import dataclass
from typing import NotRequired, Protocol, TypedDict


class CustomerPayload(TypedDict):
    customer_id: str
    email: str
    display_name: NotRequired[str]


@dataclass(frozen=True, slots=True)
class Customer:
    customer_id: str
    email: str


class CustomerGateway(Protocol):
    def fetch(self, customer_id: str) -> Mapping[str, object] | None: ...
```

**Boundary rule:** Parse/validate once at ingress; work with trusted typed domain objects internally; serialize/validate again at egress. Distinguish a missing field, a field set to `None`, an empty string, and an empty collection where business semantics differ.

## Language syntax and standard-library choices

### Modern exceptions (PEP 758)

Python 3.14 permits parentheses to be omitted for multiple exception types **only when there is no `as` clause**:

```python
try:
    perform_io()
except TimeoutError, ConnectionRefusedError:
    mark_temporary_failure()
```

When capturing the exception, **keep the tuple parentheses**:

```python
try:
    perform_io()
except (TimeoutError, ConnectionRefusedError) as err:
    raise ExternalServiceError("External request failed") from err
```

The second form is often preferable when preserving error context. Catch only exceptions that the code can meaningfully handle. Avoid catching `BaseException` because it includes shutdown/control-flow signals. Do not return/break/continue out of a `finally` block; Python 3.14 warns about such control flow and it can suppress important exceptions.

### t-strings (PEP 750) are structured templates, not sanitized strings

A `t"...{value}..."` expression returns `string.templatelib.Template`, **not** `str`. It retains literal segments and typed interpolations for a renderer to process safely. There is no automatic escaping, SQL parameterization, command protection, or prompt-injection defense.

```python
from html import escape
from string.templatelib import Interpolation, Template


def render_html_text(template: Template) -> str:
    """Escape interpolation values in HTML *text* context only."""
    return "".join(
        escape(str(part.value), quote=True)
        if isinstance(part, Interpolation)
        else part
        for part in template
    )


unsafe_input = '<script>alert("x")</script>'
rendered = render_html_text(t"<p>{unsafe_input}</p>")
```

This simplistic renderer is **not** a general-purpose sanitizer for HTML attributes, script, CSS, or URLs. For HTML, prefer framework-provided context-aware escaping. For SQL, use driver parameter binding, not interpolation. For shell commands, use argument arrays with `subprocess.run(..., shell=False)` and validate values. For LLM prompts, use trusted role separation, untrusted-content boundaries, tool authorization, and output validation; t-strings alone do not prevent prompt injection.

Use ordinary f-strings for safe, simple formatting where structured interpolation inspection adds no benefit.

### Standard-library-first, judiciously

- Prefer `pathlib`, `datetime` with timezone-aware values, `zoneinfo`, `decimal.Decimal` for money, `enum`, `dataclasses`, `itertools`, `functools`, `contextlib`, `logging`, `sqlite3`, and `tomllib` where they meet requirements.
- For Zstandard, consider the Python-3.14 `compression.zstd` module instead of adding a third-party package **when the required runtime distribution supports it** and no special features justify another dependency.

```python
from compression import zstd

payload = b"event=" + b"A" * 1000
encoded = zstd.compress(payload)
assert zstd.decompress(encoded) == payload
```

- For large/untrusted compressed data, stream with size/resource limits and guard against decompression bombs. Never assume untrusted archive members are safe paths.
- Do not rewrite proven integrations simply to use a newly added standard-library API; assess compatibility, performance, and maintainability first.

### Style and control flow

- Use descriptive names, small cohesive functions, explicit return paths, and guard clauses; avoid deeply nested conditionals.
- Prefer composition and injected dependencies over inheritance and global singletons.
- Prefer comprehension/generator expressions when clear; do not obscure logic in clever one-liners.
- Use `match` for genuine structured branching, not as a replacement for simple `if` statements.
- No business rules hidden in module import side effects, decorators, implicit metaclass behaviors, or UI callbacks.
- Keep imports ordered: stdlib, third party, local. Ruff enforces import grouping/sorting.
- Add docstrings to public interfaces and non-obvious algorithms; document **why**, invariants, units, validation, and failure semantics rather than narrating obvious syntax.
- Do not add logging, caching, async, or concurrency without a known requirement.
