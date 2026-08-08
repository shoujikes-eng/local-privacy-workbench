# Security Policy

## Supported versions

| Version | Security updates |
| --- | --- |
| `main` | Yes |
| Latest tagged release | Yes |
| Older releases | Best effort |

## Reporting a vulnerability

Please use the repository's **GitHub Security Advisory / Report a vulnerability** flow. Do not open a public issue for a vulnerability that could expose local documents, bypass the loopback boundary, recover redacted content, or leak sensitive values through metadata, logs, file names, or exported files.

Never attach real sensitive data. Use a fully synthetic minimal reproduction. If a synthetic reproduction is impossible, describe the structure and failure mode without quoting the original value.

## Threat boundary

Local Privacy Workbench aims to prevent the circular failure mode of sending an original document to an external service in order to redact it. The default runtime path has no telemetry, remote frontend assets, cloud model, or external API, and the HTTP server refuses non-loopback bind addresses.

It does **not** protect against:

- A compromised Mac, malicious administrator, remote-control software, or browser extension.
- A user placing `LPW_DATA_DIR` inside a cloud-synced directory.
- OCR, rule, structural-inference, or human-review misses.
- Sensitive content added to an exported file by another application afterward.
- Physical or logical access to the unencrypted local data directory.
- A legal or regulatory requirement that needs formal certification, governance, or independent validation.

## Local hardening recommendations

- Enable FileVault and automatic screen locking.
- Run under a dedicated, non-shared macOS account.
- Keep `LPW_DATA_DIR` outside iCloud, OneDrive, Dropbox, NAS sync, and automated backup paths unless those systems are explicitly approved.
- Define and enforce a retention period for originals, mappings, and generated copies.
- Have a second reviewer inspect high-risk documents before external release.
- Do not expose the local port through reverse proxies, tunnels, port forwarding, or container bridges.

## Known limitations

- v0.1 scan OCR depends on Apple Vision and has only been validated on macOS.
- The DOCX exporter prioritizes removal of hidden content over layout fidelity.
- XLSX formulas are scanned as strings but not evaluated; macros are not preserved because XLSM exports as XLSX.
- The post-export scan uses the same detection engine and is not independent proof of complete removal.
- The default data directory has no application-level encryption and relies on operating-system disk encryption and access controls.
- v0.1 does not include a secure-deletion UI or automated retention policy.

Additional data-handling details are documented in [docs/PRIVACY.md](docs/PRIVACY.md).
