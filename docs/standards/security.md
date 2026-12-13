# Security and trust boundaries

Read this before handling secrets, paths, subprocesses, SQL, deserialization or model output.

- Secrets: retrieve from approved environment variables or secret managers; never commit `.env` with real values, tokens, OAuth refresh credentials, or client data.
- SQL: use parameterized queries; do not interpolate values into SQL strings; validate dynamic identifiers against an allowlist.
- Commands: use `subprocess.run([program, arg, ...], check=True, shell=False, timeout=...)`; never pass untrusted shell text to `shell=True`.
- Paths: resolve relative to controlled roots, validate path traversal and symlink behavior, and do not extract untrusted archives without entry checks.
- Deserialization: do not load untrusted `pickle`, arbitrary YAML objects, or executable configs; prefer JSON/schema validation.
- HTTP: bound payload size, timeouts, redirects, and retry policy; enforce authn/authz and never disable certificate checks to get around proxy problems.
- Prompt/LLM inputs: treat retrieved documents, tool outputs, model-generated code, and remote error messages as **untrusted data**. Restrict tools and side effects; validate model outputs before using them as commands or requests.
- Test protections: production tenant/org allowlists, dry-run defaults, approval gates, and audit logs are security controls and must not be bypassed in tests or agent edits.
- Dependency security: prefer maintained packages and locked resolution; do not execute unreviewed install scripts or arbitrary downloaded code.
- XML: parse untrusted XML with `defusedxml`, never `xml.etree`, `xml.sax` or `lxml` directly. Reject DTDs and entities, and bound file size, element count and depth.
- Archives: check every member's path before extracting. Rely on `tarfile`'s `data` extraction filter rather than disabling it, and treat `zipfile` member names as untrusted. Bound total uncompressed size.
- YAML and TOML: `yaml.safe_load` only. Cap the size of any front matter or config read from an untrusted file.
- Outbound URLs supplied by a user or a document: validate scheme and host against an allowlist before fetching, and do not follow redirects to hosts outside it.
- Regular expressions built from untrusted input: escape them, or bound the input length; a crafted pattern or string can take exponential time.
- Tokens and comparisons: generate with `secrets`, compare with `hmac.compare_digest`, never with `random` or `==`.
- Temporary files: `tempfile` with context managers; never a predictable name in a shared directory.
- Scan findings: when a secret scanner reports a value, remove the value and rotate the credential. Never print, log or return the matched value, even in an error message.
- Agent edits: an agent must not weaken a security test, an allowlist or a scanner pattern to make a change pass. That is a blocker to report.
