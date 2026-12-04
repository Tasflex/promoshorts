# Contributing to PromoShorts studio

Thanks for helping. Bug reports, ideas and pull requests are all welcome.

## Getting set up

Follow the quick start in the [README](README.md). No API keys are needed to work on most of it: without them
you get rule-based scripts and your computer's built-in voice.

## Before you open a pull request

- Run the tests: `.venv/bin/python -m unittest discover tests`
- Keep changes focused: one feature or fix per pull request.
- For changes you can see, add a screenshot or a short clip to the pull request.
- Never commit `.env`, API keys or anything in `data/`.

## Good first areas

- **Scene templates** (`engine/templates.py`): each one is a `draw(t, T, amp, b, br)` function plus an entry in
  `TEMPLATE_DOCS`. The planner and editor pick them up automatically.
- **Looks** (`engine/looks.py`): new visual styles.
- **Voices and languages**: more narration options and non-English scripts.

## Reporting a security issue

Please don't open a public issue for security problems. Use GitHub's private vulnerability reporting on this
repository instead.
