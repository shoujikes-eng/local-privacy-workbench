# Local Privacy Workbench (Privacy Gate)

[![Tests](https://github.com/shoujikes-eng/local-privacy-workbench/actions/workflows/tests.yml/badge.svg)](https://github.com/shoujikes-eng/local-privacy-workbench/actions/workflows/tests.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-macOS%2013%2B-black.svg)](#requirements)

**English | [简体中文](README.md)**

Local Privacy Workbench is a Chinese-first, auditable document-redaction workbench that runs entirely on your Mac. It is designed as a local privacy gate before documents are sent to cloud AI, office tools, or other third parties.

> Automated redaction cannot guarantee zero misses. This project is not a one-click compliance product. Always review the generated copy before sharing it.

![Workbench with synthetic demo data](docs/assets/workbench.png)

## Highlights

- Local processing for TXT, Markdown, CSV, JSON, XML, HTML, LOG, XLS, XLSX, XLSM, DOC, DOCX, PDF, and common image formats.
- Chinese identifiers and contextual entities: ID cards, phone numbers, email addresses, bank cards, accounts, unified social credit codes, passports, license plates, people, organizations, addresses, projects, document numbers, property units, secrets, and more.
- Spreadsheet-aware detection: non-first-row headers, customer/tenant columns, dense suspected-entity columns, repeated project names, worksheet names, and exported file names.
- Stable aliases inside each task, such as `[Person A]`-style Chinese placeholders.
- Human review of every finding and replacement.
- Pixel-burned image/PDF redaction, rebuilt DOCX visible content, and sanitized XLSX copies.
- Generated PDF safe copies download immediately; visually review every page before sharing.
- Post-export local re-scan.
- No telemetry, CDN, cloud model, or external API at runtime; the server only binds to `127.0.0.1`.

## Requirements

- macOS 13+
- Python 3.10+
- Xcode Command Line Tools
- Poppler for PDF processing (`brew install poppler`)
- LibreOffice for legacy DOC/XLS conversion (`brew install --cask libreoffice`)

The current OCR adapter uses Apple Vision. Windows and Linux OCR are not supported in v0.1.

## Quick start

```bash
git clone https://github.com/shoujikes-eng/local-privacy-workbench.git
cd local-privacy-workbench
./setup.command
./run.command
```

Open [http://127.0.0.1:4180](http://127.0.0.1:4180).

## Security model

Original files, review findings, aliases, and generated copies remain in the local data directory. The application does not add application-level encryption; enable FileVault and keep `LPW_DATA_DIR` outside cloud-synced folders. See [SECURITY.md](SECURITY.md) and [docs/PRIVACY.md](docs/PRIVACY.md).

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Detection and export behavior](docs/DETECTION.md)
- [Privacy boundary](docs/PRIVACY.md)
- [Roadmap](docs/ROADMAP.md)
- [Contributing](CONTRIBUTING.md)

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```

All committed fixtures are synthetic. Never upload real sensitive data to issues or pull requests.

## License

[Apache License 2.0](LICENSE). This is an independent implementation and does not copy AGPL-licensed source code.
