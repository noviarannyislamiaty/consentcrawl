.PHONY: install test demo examples fixtures
install:
	pip install -e ".[dev]"
test:
	pytest -q
demo:
	consentcrawl demo
fixtures:
	python scripts/build_fixtures.py
examples:
	python scripts/make_examples.py
