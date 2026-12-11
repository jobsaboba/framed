# Framed

**Framed** scores every UK runner on the card against a 12-point framework and frames the top three in every race as gold, silver and bronze.

**Live app:** https://jobsaboba.github.io/framed/

Install it from Chrome/Edge (“Install app”) or on iPhone Safari (Share → Add to Home Screen). Once installed it opens full-screen and keeps working offline after the first load.

The paper score is automatic and out of 10:

| Section | Points | Checks |
|---|---:|---|
| Hard form & conditions | 4 | Recent form, track & trip, ground, weight/rating |
| Yard & jockey intent | 3 | Hot stable, jockey signal, stable routine |
| Pack tactics & race shape | 3 | Pace fit, clean air, headgear |
| Live paddock check | 2 | Cool & glossy, settled with handler |

Shortlist at **6+/10** on paper. Back at **8+/12** only after the live paddock check.

## Open it

The app is fully static and the data is embedded, so it works straight from disk:

```bash
xdg-open index.html
```

Or serve it locally:

```bash
python3 -m http.server 8799 --bind 127.0.0.1
# then open http://127.0.0.1:8799/
```

Everything is UK-only by default. Dundalk (Ireland) is available behind the “Include Dundalk (IRE)” switch.

## What is in the app

- **Podiums** — every race, every runner, with gold/silver/bronze and an expandable full field.
- **Horse card** — the 12-point breakdown with the evidence behind every automatic point. Any point can be overridden; paddock points are manual.
- **Medal board** — the day's gold, silver and bronze lists, re-ranked live as you add paddock points. Copy the list as markdown.
- **How it scores** — the exact house rules and the limits of what the feed can see.
- Manual checks and paddock reviews are saved in `localStorage` on the device.

The default ranking tie-breakers are: score, then Timeform stars, then odds, then cloth number.

## Installable app / offline

The site is a PWA:

- `manifest.webmanifest` — install metadata, icons and standalone display.
- `sw.js` — app-shell cache with a network-first strategy for the race data.
- `assets/icon-*.png`, `assets/icon.svg` — home-screen and browser icons.

On a secure origin the app registers the service worker automatically. The latest race data is fetched from the network when available and falls back to the cached copy offline. Under plain `file://` the service worker is skipped, but the app still runs because the data is embedded in `data/latest.js`.

Deployment is from the `main` branch, root folder, via GitHub Pages. Push a change and Pages rebuilds automatically:

```bash
git add .
git commit -m "Update Framed"
git push origin main
```

The app is cached, so bump `VERSION` in `sw.js` when you want installed clients to pick up new CSS/JS promptly.

## Data

The generated dataset for 11 December 2026 is:

- `data/races-2026-12-11.json` — full dataset, scoring evidence and rankings.
- `data/races-2026-12-11.js` — the same data wrapped in `window.FRAMED_DATA`.
- `data/latest.js` — the copy loaded by `index.html`.
- `PODIUM-2026-12-11.md` — a readable UK podium list and day board.

The builder uses cached Sporting Life racecards plus the local `ult_store` results history, for personal/educational use with the source attributed in the app footer:

```bash
python3 tools/build_data.py 2026-12-11
python3 tools/build_podium.py 2026-12-11
```

The paper score is a transparent ordering of the evidence, not a prediction guarantee. Non-runners and jockey “Non Runner” entries are excluded. Doubtful runners are tagged if the feed supplies that status.

## Caveats

- The feed does not contain jockey weight claims, so no claim allowance is invented in the weight/rating check.
- Paddock points are deliberately manual; the app never claims to have seen the horse.
- Pace, draw and headgear checks are heuristics from the racecard, not a live tracker.
- For information and entertainment only. Not betting advice. 18+.
