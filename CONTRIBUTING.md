# Contributing

Thanks for helping! A few ground rules keep GamedayLights easy to run anywhere:

- **Standard library only** in `gamedaylights/`. Dev tools (like `tools/render_demo.py`, which uses Pillow)
  may use packages.
- **Python 3.9+.**
- **Keep the in-game look smooth.** Avoid black gaps and hard, fast sparkles in the team-colour
  stripes. Celebrations can be as loud as you like.
- **Don't break the timing.** If you touch `engine.py`, run the tests: `tests/test_engine.py` plays a
  scripted game and checks when each effect fires.
- **No secrets or personal data** in commits: `data/` is gitignored for a reason.
- **No team logos or league marks** in the repo; they are fetched from ESPN at runtime.

```sh
python3 -m unittest discover -s tests      # tests
python3 -m gamedaylights                   # run locally; add a "preview" device in setup to see effects in the page
python3 tools/render_demo.py               # re-render the GIFs in docs/images (needs Pillow)
```

[docs/how-it-works.md](docs/how-it-works.md#extending-it) explains how to add a league or a light type.

If you are reporting a timing problem, please include:
- your league;
- how you watch (cable, app ...);
- the log lines around the score. They show when the score was seen, the feed lag and when it was
  shown.

## Releasing

1. Bump `__version__` in `gamedaylights/__init__.py` **and** `version` in
   `homeassistant/gamedaylights/config.yaml` (a test checks they match: the add-on pulls the image with
   that tag).
2. Tag `vX.Y.Z` and push the tag. Then:
   - CI publishes the Docker image (`X.Y.Z`, `X.Y`, `latest`) for amd64, arm64 and armv7;
   - CI builds the Windows and macOS tray apps and attaches them to the GitHub release.
