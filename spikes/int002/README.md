# INT-002 packaging spike

Throwaway proof, not product code. `probe_wheels.py` checks that PySide6, Polars, DuckDB and keyring install and work on Python 3.14; `dataloaderpp.spec` builds one PyInstaller folder holding the windowed `DataLoaderPP` and the console `dlpp`; `smoke_bundle.py` starts both. `.github/workflows/spike-packaging.yml` runs all three on Windows and macOS. Findings: `docs/intents/INT-002-spike-wheels-and-packaging/evidence/`.

Run locally:

```bash
uv sync --frozen --extra gui --group packaging
uv run --frozen python spikes/int002/probe_wheels.py
uv run --frozen pyinstaller --noconfirm --distpath build/spike/dist --workpath build/spike/work spikes/int002/dataloaderpp.spec
uv run --frozen python spikes/int002/smoke_bundle.py --dist build/spike/dist
```
