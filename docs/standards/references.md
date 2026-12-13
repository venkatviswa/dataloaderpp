# Approved source references

Where to check when an API, version or behaviour is uncertain.

Coding agents should consult the **official current documentation** when an API, version, or behavior is uncertain. Do not assume a language feature's API from its PEP alone when the released documentation differs.

- [Python 3.14 — What's New](https://docs.python.org/3.14/whatsnew/3.14.html)
- [Python 3.14 — annotationlib](https://docs.python.org/3.14/library/annotationlib.html)
- [Python 3.14 — t-strings / string.templatelib](https://docs.python.org/3.14/library/string.templatelib.html)
- [Python 3.14 — compression.zstd](https://docs.python.org/3.14/library/compression.zstd.html)
- [Python 3.14 — concurrent.futures](https://docs.python.org/3.14/library/concurrent.futures.html)
- [Python 3.14 — Free-threading HOWTO](https://docs.python.org/3.14/howto/free-threading-python.html)
- [uv — Creating Projects](https://docs.astral.sh/uv/concepts/projects/init/)
- [uv — Managing Dependencies](https://docs.astral.sh/uv/concepts/projects/dependencies/)
- [uv — Locking and Syncing](https://docs.astral.sh/uv/concepts/projects/sync/)
- [uv — Building Packages](https://docs.astral.sh/uv/guides/package/)
- [pytest — Good Integration Practices](https://docs.pytest.org/en/stable/explanation/goodpractices.html)
- [pytest — Built-in Fixtures](https://docs.pytest.org/en/stable/builtin.html)
- [pytest — Temporary Directories](https://docs.pytest.org/en/stable/how-to/tmp_path.html)
- [pytest — Monkeypatching](https://docs.pytest.org/en/stable/how-to/monkeypatch.html)
- [Pydantic — Models and validation](https://docs.pydantic.dev/latest/concepts/models/)
- [Pydantic — Settings management](https://docs.pydantic.dev/latest/concepts/pydantic_settings/)
- [Ruff — Configuration](https://docs.astral.sh/ruff/configuration/)
- [uv — Audit CLI](https://docs.astral.sh/uv/reference/cli/#uv-audit)
- [uv — Dependency groups and extras](https://docs.astral.sh/uv/concepts/projects/dependencies/)
- [uv — GitHub Actions integration](https://docs.astral.sh/uv/guides/integration/github/)
- [HTTPX — Timeouts](https://www.python-httpx.org/advanced/timeouts/)
- [HTTPX — MockTransport](https://www.python-httpx.org/advanced/transports/)
- [Typer — Tutorial](https://typer.tiangolo.com/tutorial/)
- [Rich — Documentation](https://rich.readthedocs.io/)
- [structlog — Context Variables](https://www.structlog.org/en/stable/contextvars.html)
- [OpenTelemetry — Python](https://opentelemetry.io/docs/languages/python/)
- [prek — Running Hooks](https://prek.j178.dev/running-hooks/)
- [Hypothesis — Documentation](https://hypothesis.readthedocs.io/)
- [MkDocs — Documentation](https://www.mkdocs.org/)
- [Qt for Python / PySide6](https://doc.qt.io/qtforpython-6/)
- [Qt — QThread](https://doc.qt.io/qtforpython-6/PySide6/QtCore/QThread.html)
- [Qt — QThreadPool](https://doc.qt.io/qtforpython-6/PySide6/QtCore/QThreadPool.html)
- [Qt — Safe file saving](https://doc.qt.io/qtforpython-6/PySide6/QtCore/QSaveFile.html)
- [Qt — QStandardPaths](https://doc.qt.io/qtforpython-6/PySide6/QtCore/QStandardPaths.html)
- [Qt — QSettings](https://doc.qt.io/qtforpython-6/PySide6/QtCore/QSettings.html)
- [Qt — pyside6-deploy](https://doc.qt.io/qtforpython-6/deployment/deployment-pyside6-deploy.html)
- [pytest-qt — Introduction](https://pytest-qt.readthedocs.io/en/stable/intro.html)

Added with the 2026-11-22 restructure:

- [Python 3.14 — asyncio](https://docs.python.org/3.14/library/asyncio.html)
- [FastAPI — Documentation](https://fastapi.tiangolo.com/)
- [Model Context Protocol — Documentation](https://modelcontextprotocol.io/)
- [import-linter — Documentation](https://import-linter.readthedocs.io/)
- [pytest-socket](https://pypi.org/project/pytest-socket/)
- [defusedxml](https://pypi.org/project/defusedxml/)
- [Ruff — Rules](https://docs.astral.sh/ruff/rules/)

Version numbers and the dates they were last checked are in [ci](ci.md#versions-checked).

**Maintenance note:** Revisit this guide when moving to another Python minor release, when `uv` or build backend behavior changes, or when typing/formatter/test-runner compatibility changes. Project-specific safety and regulatory requirements always take precedence over convenience.
