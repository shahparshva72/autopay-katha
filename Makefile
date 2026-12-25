.PHONY: setup run test eval smoke

setup:
	python3 -m venv .venv
	.venv/bin/pip install -r requirements.txt

run:
	.venv/bin/uvicorn tools.main:app --reload

test:
	.venv/bin/pytest -q

eval:
	@echo "eval harness is scaffolded but not implemented yet"

smoke:
	.venv/bin/python -m tools.smoke
