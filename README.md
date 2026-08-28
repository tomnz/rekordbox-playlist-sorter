# rbsorter

## Development

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync                 # create .venv and install deps
uv run rbsorter         # run the CLI
uv run pytest           # tests
uv run ruff check .     # lint
uv run ruff format .    # format
uv run mypy             # type check
```

Optional git hooks:

```bash
uv run pre-commit install
```
