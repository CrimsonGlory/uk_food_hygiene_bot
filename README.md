# Bot URL

Bot is live at [t.me/uk_food_hygiene_bot](https://t.me/uk_food_hygiene_bot)

# UK food hygiene Telegram bot

Telegram bot that accepts a **Google Maps** link to a UK food business, resolves short links once, then matches against a local copy of the Food Standards Agency open-data register ([FHRS](https://ratings.food.gov.uk/open-data)). No live hygiene API calls per request.

## What you need

- A Telegram bot token from [@BotFather](https://t.me/BotFather)
- Disk space for the SQLite DB (on the order of hundreds of MB after import)
- **Python 3.12+** (e.g. on the host or **inside the Docker image**)

## Quick start (Docker)

1. Copy environment template and set your token:

   ```bash
   cp .env.example .env
   # edit .env: TELEGRAM_BOT_TOKEN=...
   ```

2. Build and download or refresh the offline dataset (run from the repo root; needs outbound network **once** for the CSV):

   ```bash
   docker compose build
   docker compose run --rm uk-hygiene-bot python scripts/update_fhrs_data.py
   ```

3. Start the bot:

   ```bash
   docker compose up -d
   ```

The compose file mounts `./data` on the host to `/app/data` in the container so the SQLite file persists.

### Refresh data later

The FSA publishes a daily full CSV. Re-run the same update command; by default it skips work if the file checksum is unchanged. Force a rebuild:

```bash
docker compose run --rm uk-hygiene-bot python scripts/update_fhrs_data.py --force
```

Use an existing CSV without downloading:

```bash
docker compose run --rm uk-hygiene-bot python scripts/update_fhrs_data.py --skip-download
```

(Expect `data/raw/FHRS_All_en-GB.csv` on the mounted volume.)

## Local run (if you have Python)

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
# set TELEGRAM_BOT_TOKEN
export PYTHONPATH=.
python scripts/update_fhrs_data.py
python -m bot.main
```

## Configuration

| Variable | Meaning |
|----------|--------|
| `TELEGRAM_BOT_TOKEN` | Bot API token (required) |
| `DATABASE_PATH` | SQLite path (default `./data/fhrs.sqlite3`) |
| `DATA_DIR` | Download/cache directory (default `./data`) |
| `FHRS_CSV_URL` | Override CSV URL if needed |
| `MATCH_HIGH_MIN_SCORE`, `MATCH_HIGH_GAP`, `MATCH_MEDIUM_MIN_SCORE` | Matching thresholds |

## Behaviour

- **Short Maps links** (`maps.app.goo.gl`, `goo.gl`, etc.): one HTTP GET with redirects to read the final URL (no Google API key).
- **Matching**: postcode and coordinates (when present in the URL) narrow candidates; **RapidFuzz** plus UK-specific **street abbreviation** normalisation ranks rows. Uncertain cases return up to **three** inline choices.
- **Hygiene lookup**: SQLite only; ingestion uses the official `FHRS_All_en-GB.csv` field set.

## Tests

```bash
pip install -r requirements.txt -r requirements-dev.txt
export PYTHONPATH=.
pytest
```

## Licence / data

Hygiene data is © Crown / local authorities and subject to the [FSA terms](https://www.food.gov.uk/terms-and-conditions) and [Open Government Licence](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). This project is an independent tool and is not affiliated with the FSA or Telegram.
