# strong-mcp

A self-hosted Strong workout MCP server for Muse: upload your Strong CSV
export and query your training history.

Strong has no official API. The official export (Profile > Settings >
Export Workouts) is a CSV with one row per set. This server stores the
latest uploaded export and answers questions about it over MCP – so there
is no need to send the CSV in chat every week.

## How it works

1. Export your workouts in Strong: Profile > Settings > Export Workouts.
2. Open the server's web page and upload the CSV with your passcode.
3. Muse can then use the tools below. Upload a new export whenever you
   want fresh data – the old file is replaced.

## Tools

| Tool | What it does |
| --- | --- |
| `status` | Is a CSV loaded? Workout/set/exercise counts and date range. |
| `list_workouts(start_date?, end_date?)` | Workouts with date, name, duration, sets and volume. |
| `workout_summary(start_date?, end_date?)` | Sessions, sets and volume for a period, per workout name. |
| `exercise_history(exercise, start_date?, end_date?)` | Per-date history for one exercise: sets, best set, top set. |
| `key_lifts(start_date?, end_date?)` | Progress for the four key lifts (best set, latest best set, change in kg). |
| `latest_workout()` | The most recent workout in full, with every set. |

The four key lifts are Incline Bench Press (Dumbbell), Bent Over Row
(Barbell), Lat Pulldown (Cable) and Shoulder Press Seated. Dates are
`YYYY-MM-DD`, weights are in kg as logged in Strong, and volume is
`sum(weight × reps)`, ignoring cardio rows (weight 0 / reps 0).

## Deploy

### Manufact (preferred)

Create a server from this repository in Manufact with:

- Dockerfile: `Dockerfile`
- Port: `8000`
- Start command: `python -m strong_mcp.server`
- Environment variables:
  - `PUBLIC_URL` – the server's public URL (set after the first deploy)
  - `MCP_PASSCODE` – a passcode you choose; needed to upload a CSV
  - `DATA_DIR` – `/data`
  - `TIMEZONE` – `Europe/Copenhagen`

Caveat: the uploaded CSV lives on the server's disk. If Manufact
redeploys the container without persistent storage, the CSV may be gone
and you will need to upload it again – check `status` after a redeploy.

### Fly.io (fallback)

```sh
cp fly.toml.template fly.toml
fly secrets set PUBLIC_URL=https://<app>.fly.dev MCP_PASSCODE=<passcode>
./setup.sh   # runs `fly deploy`
```

On Fly.io the CSV lives on a volume (`strong_data` → `/data`), so it
survives redeploys. Create the volume first: `fly volumes create strong_data`.

## Upload your first CSV

1. Deploy the server (see above) and note its public URL.
2. Open the URL in a browser – you will see the upload page.
3. Enter your `MCP_PASSCODE` and choose the CSV file exported from Strong.
4. You should get `{"ok": true, "workouts": ...}` back. Ask Muse to run
   `status` to confirm the export is loaded.

## Privacy

The CSV stays on the server only (`DATA_DIR/strong.csv`) and is never
committed to git – `*.csv` is in `.gitignore`, and the tests use a small
invented sample, never a real export.

## Development

```sh
pip install -e ".[dev]"
ruff check . && ruff format --check . && mypy src && pytest -q
```

## Licence

MIT – see `LICENSE`.
