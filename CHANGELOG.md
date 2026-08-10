# Changelog

All notable changes to this project will be documented in this file. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Local upload, scanning, review, and safe-copy export for legacy Word DOC and Excel XLS files through LibreOffice conversion.
- Macro-free DOCX/XLSX output for legacy Office inputs.

### Planned

- Cross-platform OCR adapter interface.
- Organization-specific dictionaries and custom recognizers.
- A reproducible precision/recall benchmark using synthetic fixtures.

## [0.1.1] - 2026-08-08

### Fixed

- Register generated PDF safe copies before verification so they remain downloadable.
- Avoid blocking the download response on a second full-document OCR pass.
- Start the safe-copy download automatically after a successful PDF export and show the required manual-review state.
- Keep downloaded image extensions consistent with their real JPEG/PNG contents.
- Recognize receipt payer context, OCR variants of receipt numbers, project names, and property-unit values.
- Surface detached receipt signatures and split company-stamp fragments as enabled review items.
- Detect contract execution locations and fixed-line numbers even when OCR splits the field label.
- Add complete company-seal and representative-seal regions on confirmed contract signature pages.
- Discover Poppler in Homebrew and bundled Codex runtime locations when a detached terminal has a reduced PATH.
- Detect standalone 12-24 digit financial account numbers that are not valid Luhn bank cards.
- Preserve a safe document-type keyword in redacted download names while excluding identifying names.

## [0.1.0] - 2026-08-08

### Added

- Fully local review workbench bound to `127.0.0.1`.
- Chinese rule- and checksum-based PII detection.
- Apple Vision OCR for images and rendered PDF pages.
- TXT/CSV/XLSX/XLSM/DOCX/PDF/image scanning and safe-copy export.
- Spreadsheet-aware person, business-party, property-unit, repeated-project, worksheet-name, and file-name handling.
- Stable aliases, review controls, local SQLite audit records, and post-export re-scan.
- Apache-2.0 license, security documentation, synthetic tests, and GitHub CI.
