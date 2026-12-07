# Contributing

1. Be a collaborator on the repo, branch off `main`, make the change.
2. Bump `version` in `.claude-plugin/plugin.json` and `engine/pyproject.toml` (and `engine/vmsetup/__init__.py`) and add a CHANGELOG entry. Without a version bump, `/plugin marketplace update acceler-tools` reports nothing new.
3. Run the offline tests: `cd engine && python -m unittest discover -s tests`.
4. Run `claude plugin validate .`.
5. Open a PR. Teammates pick the change up with `/plugin marketplace update acceler-tools`, then rerun `setup.sh`.

Keep the marketplace name `acceler-tools` stable, since it is the suffix in everyone's install id.

Do not commit anything from a job folder: screenshots, run logs, state files, reference images of client pages, recipes with real client addresses, or any password. Reference images for the engine's own checks go in `engine/vmsetup/refs/` only after masking them to the regions a check reads (`core.masked_copy`).

Engine changes that come from one job's quirk usually belong in that job's recipe or custom step. Fix the engine only for a bug that every job would hit.
