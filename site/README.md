# Pixel Chennai

The web app behind [pixelchennai.com](https://pixelchennai.com): a public deep-zoom map of Greater Chennai, drawn as
isometric pixel art, with search, places, a metro you can ride, fault reports that the map repairs by itself, and
memories pinned by visitors. It runs on agent.cloud.

## Run it

```sh
uv sync && npm ci      # once, and after a dependency changes. You need uv and Node 24
agc up --detach        # your mirror: http://localhost:<port>, reloading on save
uv run pytest          # the app's tests
agc check              # the app's declared checks, on your mirror
```

## Before you change anything

Read the section "This app: Pixel Chennai" at the end of `AGENTS.md`. It says where things are, which files not to
touch, and who publishes: rc decides what goes live.
