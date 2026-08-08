.PHONY: setup run test build-ocr

setup:
	./setup.command

run:
	./run.command

test:
	.venv/bin/python -m unittest discover -s tests -v

build-ocr:
	./scripts/build_ocr.command
