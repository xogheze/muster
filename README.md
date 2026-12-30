# Muster

Finds the best Pack Ta Small team in the cards you own, from public ranked battles. The site updates itself: a
small sample of new battles and a fresh site every hour, and a retrained model once a day.

Muster learns from the battles its players share: the addon reads each player's own battles and nobody else's. The
battleboard asks for a sign-in since 30 December 2026, so reading it directly is off (`battleboard` in `config.json`).
Muster never plays, clicks or signs in for anyone.

## Before you switch it on

Ask the people who make Pack Ta Small. Collecting stays off until you set `MUSTER_ENABLED`, and the site works
without it, using the 4,091 battles it ships with.

Each run sends about 220 requests, one per second, and downloads at most 200 battles. The game plays thousands of
ranked battles an hour, so this is a sample by design. If the server answers 401, 403 or 429 the run ends at once.

## Set it up

1. Create an empty GitHub repository and push this folder to its `main` branch.
2. **Settings > Pages > Source**: choose **GitHub Actions**.
3. **Actions > Update Muster > Run workflow**. The site is live a few minutes later.
4. Once you have permission: put a contact address in `config.json`, then add a repository variable
   `MUSTER_ENABLED` with the value `true` in **Settings > Secrets and variables > Actions > Variables**.

GitHub may start scheduled runs late, and pauses them in public repositories with no activity for 60 days. If that
happens, open the Actions tab and enable the workflow again.

## How it works

| Step | File | What it does |
|---|---|---|
| Collect | `muster/collect.py` | Followed players first, then a random mix of ladder players and everyone else |
| Store | `muster/store.py` | One SQLite file, kept on the `data` branch. Battles older than 21 days are dropped |
| Now | `muster/now.py` | What is winning in the last day and a half. The live coach reads it from `now.json` |
| Train | `muster/model.py` | Fits the win model, tests it on players it has not seen, and grades yesterday's model on today's battles |
| Scout | `muster/scout.py` | Trends, weapon values and comps nobody has played |
| Publish | `muster/site.py` | Writes `dist/`: the pages in `web/` plus the data, and one small file per player |

A new model only goes live if it still calls clap against brawl better than a coin flip and its accuracy has not
dropped by more than four points. Otherwise the site keeps the previous model and still refreshes everything else.

## Security

- The site is plain files. There is no server, no account, no password and no payment to attack, and no cookies.
- The browser is told to run only the four scripts in `web/` and the data files, and to connect to
  nothing but the site itself, plus one image address if the visit counter is on.
- Everything read from the battleboard is checked before it is stored: names, weapons, numbers, dates and size. Anything
  odd is dropped, and names are always shown as text.
- The automatic job that reads the internet cannot change the repository. Saving and publishing are separate jobs, each
  with only the access it needs. Actions and Python packages are fixed to exact builds.
- No password or key is stored anywhere in this project. Keep it that way: never add one to these files.

Turn on two-factor sign-in for the GitHub account that owns this repository. Whoever controls that account controls the site.

## Run it on your computer

```
pip install -r requirements.txt
python -m muster build
python -m http.server -d dist
```

`python -m muster collect` reads new battles. `python -m unittest discover -s tests` runs the tests, which use a
fake battleboard and never touch the real one.

## Settings

Everything is in `config.json`: the players to follow closely, how much to collect, how long to keep it and how much
to train on. `seed/collections/` holds full card lists for players who shared theirs. Everyone else is built from the
cards seen in their battles.

## Counting visits

`site.counter` in `config.json` holds a GoatCounter code. Muster then counts which screens are opened, how many people get
a team (`team-shown`) and how many type a name it does not know (`name-not-found`). It loads no script, sets no cookie and
never sends a player name. Empty the setting to switch it off. Open the site once with `#do-not-count-me` at the end of the
address to leave your own browser out.

## Browser extension

The extension shows this site in a frame and sends the player's own cards to it. The page only listens to a browser
extension that frames it, checks every line, and keeps the cards in that browser.

## Good to know

- A public repository makes the code, the battles and those card lists public too.
- Fonts are Grenze, Grenze Gotisch and Alegreya Sans, under the SIL Open Font License (see `web/fonts`).
- Unofficial fan tool, not affiliated with Pack Ta Small or Albion Online.
