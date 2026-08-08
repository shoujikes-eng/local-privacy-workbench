## What changed

Describe the change and the user/developer impact.

## Privacy and security impact

- Does this introduce any network request, telemetry, remote asset, model download, or new local storage?
- Could sensitive content appear in logs, metadata, file names, exceptions, tests, or screenshots?
- How does the change affect false positives and false negatives?

## Validation

- [ ] Unit tests pass: `python -m unittest discover -s tests -v`
- [ ] New recognizers include synthetic positive and negative fixtures
- [ ] No real sensitive data is included
- [ ] No `data/`, SQLite, runtime binary, module cache, or `output/` artifact is tracked
- [ ] Documentation is updated when behavior changes
