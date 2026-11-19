# Contributing to Tonal - Muscle Memory

Thanks for your interest in contributing! Muscle Memory helps Tonal users back up
their own workout data and explore it in a small self-hosted dashboard.

## Credits

- **Original project:** this repo is a fork of
  [ToneGet](https://github.com/curlrequests/toneget), which provided the
  original Tonal export tool (`sync_workouts.py`). Fixes to the core export
  that would help everyone are worth offering upstream as well.
- **Dashboard inspiration:** the visualisations were inspired by
  [this r/tonalgym post](https://www.reddit.com/r/tonalgym/comments/1xmdj0a/my_experience_connecting_tonal_with_my_ai_agent/)
  about connecting Tonal data to an AI agent.

## Project Structure

```
tonal-muscle-memory/
├── sync_workouts.py        # Original one-shot JSON export CLI
├── toneget/                # Python package
│   ├── api.py              # Tonal API client (auth + requests)
│   ├── config.py           # Environment / .env settings
│   ├── db.py               # SQLite schema and access
│   ├── export.py           # JSON export
│   ├── metrics.py          # Training insights (1RM, plateaus, gainers)
│   ├── queries.py          # Dashboard queries
│   ├── sync.py             # Incremental sync into SQLite
│   └── web/                # Flask dashboard (templates, static, chart data)
├── deploy/                 # Raspberry Pi systemd units and install script
├── docs/                   # Setup guide, API notes, design specs and plans
├── tests/                  # pytest suite and fixtures
├── requirements.txt
└── requirements-dev.txt
```

## Development Setup

```bash
# Create a virtual environment
python -m venv .venv
source .venv/bin/activate   # or `.venv\Scripts\activate` on Windows

# Install runtime + test dependencies
python -m pip install -r requirements-dev.txt

# Credentials for sync (never commit .env)
cp .env.example .env        # then edit .env

python -m toneget.sync      # sync into toneget.db
python -m toneget.web       # dashboard at http://127.0.0.1:8081
python -m pytest -q         # run the tests
```

## How to Contribute

### Reporting Bugs

1. Check whether the issue already exists in [Issues](../../issues).
2. If not, open a new issue with:
   - A clear, descriptive title
   - Steps to reproduce the problem
   - Expected vs actual behaviour
   - Your Python version and OS (and whether it's on a Raspberry Pi)
   - Any error messages, **with emails, tokens and personal data redacted**

### Suggesting Features

Open an issue with the `enhancement` label describing:
- What problem it solves
- How you envision it working (a sketch or screenshot helps for dashboard ideas)
- Any alternatives you've considered

### Submitting Code

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Make your changes, with tests
4. Run `python -m pytest -q` and make sure everything passes
5. Commit with clear messages (`feat: ...`, `fix: ...`, `docs: ...`)
6. Push to your fork and open a Pull Request

## Code Guidelines

### Python
- Follow PEP 8
- Use type hints where helpful
- Use meaningful names and keep functions focused and small
- Add tests for new metrics, queries and routes (see `tests/` for patterns)
- Use the fixture data in `tests/fixtures/` rather than real account data

### Dashboard
- Keep it dependency-light: vendored static assets, no build step, no CDN calls
- Charts should stay readable on a phone-sized screen

### Security (Critical)
- **Never** log or store credentials outside the user's own `.env` / env file
- **Never** commit API keys, tokens, `.env` files or `toneget.db`
- Sanitise any user data in error messages
- Use HTTPS for all external requests
- Only connect to `tonal.auth0.com` and `api.tonal.com`
- The dashboard is meant for a home network; don't add features that expose it
  to the internet by default

### Privacy
- Only access the authenticated user's own data
- Don't add features that could access other users' data
- Don't include real workout exports or databases in issues, PRs or tests

## What We're Looking For

### High Priority
- Bug fixes
- Cross-platform and Raspberry Pi compatibility
- Error handling improvements
- Documentation improvements

### Welcome Additions
- New insights and charts built from your own data
- Output format options (CSV, etc.)
- Data validation
- More tests

### Out of Scope
- Features that access non-user data
- Downloading Tonal's proprietary content (programs, videos, coaches, etc.)
- Anything that could be used to scrape Tonal's platform at scale
- Features requiring reverse engineering beyond personal data access
- Integration with paid services (keep it free and open)

## Code of Conduct

- Be respectful and inclusive
- Focus on constructive feedback
- Help others learn and grow
- Keep discussions on-topic

## Questions?

Open an issue with the `question` label or start a discussion.

By contributing, you agree that your contributions are licensed under the
project's [MIT License](LICENSE).

Thanks for helping make this better! 🏋️
