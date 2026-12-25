.PHONY: setup run test eval smoke

setup:
	uv sync

run:
	uv run uvicorn tools.main:app --reload

test:
	uv run pytest -q

eval:
	@echo "eval harness is scaffolded but not implemented yet"

smoke:
	uv run python -m tools.smoke
