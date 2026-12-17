"""The MCP server: tools, /upload, /health.

Strong has no official API, so this server is CSV-based: Jeppe exports
his workouts from Strong (Profile > Settings > Export Workouts) and
uploads the CSV on the web page served here. The tools then answer from
the latest uploaded file. The CSV is stored on the server's disk only
(DATA_DIR/strong.csv) and is never committed to git.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
from zoneinfo import ZoneInfo

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse

from .config import Config
from .strong import (
    StrongError,
    load_csv,
    parse_csv,
)
from .strong import exercise_history as exercise_history_fn
from .strong import (
    key_lifts as key_lifts_fn,
)
from .strong import (
    workout_summary as workout_summary_fn,
)

log = logging.getLogger("strong_mcp")


def validate_and_store(config: Config, filename: str, data: bytes) -> dict:
    """Validate an uploaded CSV and store it as the current export."""
    if not filename.lower().endswith(".csv"):
        raise StrongError("upload a .csv file exported from Strong")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise StrongError("could not read the file as UTF-8 text") from None
    workouts = parse_csv(text)  # raises StrongError if the columns are wrong
    os.makedirs(config.data_dir, exist_ok=True)
    tmp_path = config.csv_path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp_path, config.csv_path)
    return {
        "uploaded": filename,
        "workouts": len(workouts),
        "first_date": workouts[0].date if workouts else None,
        "last_date": workouts[-1].date if workouts else None,
        "exercises": len({s.exercise for w in workouts for s in w.sets}),
    }


def upload_page(config: Config) -> str:
    try:
        workouts = load_csv(config.csv_path)
        loaded = (
            f"<p>Loaded: <b>{len(workouts)} workouts</b>, "
            f"{workouts[0].date} to {workouts[-1].date}, "
            f"{len({s.exercise for w in workouts for s in w.sets})} exercises.</p>"
        )
    except StrongError:
        loaded = "<p>No CSV uploaded yet.</p>"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Strong MCP – upload CSV</title></head>
<body>
<h1>Strong MCP</h1>
{loaded}
<p>Export your workouts in Strong: Profile &gt; Settings &gt; Export Workouts.
Then upload the CSV file here.</p>
<form action="/upload" method="post" enctype="multipart/form-data">
<label>Passcode: <input type="password" name="passcode" required></label><br><br>
<label>Strong CSV: <input type="file" name="file" accept=".csv" required></label><br><br>
<button type="submit">Upload</button>
</form>
<p>The CSV stays on this server only and is never committed to git.</p>
</body></html>"""


def create_app(config: Config):
    tz = ZoneInfo(config.timezone)

    def today() -> str:
        return dt.datetime.now(tz).date().isoformat()

    def valid_date(date: str | None) -> str:
        if not date:
            return today()
        try:
            return dt.date.fromisoformat(date).isoformat()
        except ValueError:
            raise ToolError(f"date must be YYYY-MM-DD, got '{date}'") from None

    def workouts_or_error():
        try:
            return load_csv(config.csv_path)
        except StrongError as exc:
            raise ToolError(f"{exc} – upload a Strong CSV export at {config.public_url}") from None

    server = MCPServer(
        "Strong",
        instructions=(
            "Answer from the user's Strong workout history (CSV export). "
            "Use list_workouts and workout_summary for overviews, exercise_history "
            "for one exercise, and key_lifts for the four key lifts: "
            "Incline Bench Press (Dumbbell), Bent Over Row (Barbell), "
            "Lat Pulldown (Cable) and Shoulder Press Seated. "
            "In a cut, holding strength holds muscle – flag a lift only if its "
            "best set falls several weeks in a row, not after one session."
        ),
    )

    @server.tool()
    def status() -> dict:
        """Is a Strong CSV loaded? Shows upload, workout count and date range."""
        try:
            workouts = load_csv(config.csv_path)
        except StrongError as exc:
            return {"loaded": False, "problem": str(exc), "upload_url": config.public_url}
        return {
            "loaded": True,
            "upload_url": config.public_url,
            "workouts": len(workouts),
            "sets": sum(len(w.sets) for w in workouts),
            "exercises": len({s.exercise for w in workouts for s in w.sets}),
            "first_date": workouts[0].date if workouts else None,
            "last_date": workouts[-1].date if workouts else None,
            "csv_mtime": dt.datetime.fromtimestamp(os.path.getmtime(config.csv_path), tz).isoformat(),
        }

    @server.tool()
    def list_workouts(start_date: str | None = None, end_date: str | None = None) -> dict:
        """List workouts (default: all), with date, name, duration, sets and volume."""
        start = valid_date(start_date) if start_date else None
        end = valid_date(end_date) if end_date else None
        workouts = workouts_or_error()
        ranged = [w for w in workouts if (not start or w.date >= start) and (not end or w.date <= end)]
        return {"workouts": [w.summary() for w in ranged], "count": len(ranged)}

    @server.tool()
    def workout_summary(start_date: str | None = None, end_date: str | None = None) -> dict:
        """Sessions, sets and volume for a period, plus counts per workout name."""
        start = valid_date(start_date) if start_date else None
        end = valid_date(end_date) if end_date else None
        return workout_summary_fn(workouts_or_error(), start, end)

    @server.tool()
    def exercise_history(exercise: str, start_date: str | None = None, end_date: str | None = None) -> dict:
        """Per-date history for one exercise: sets, best set and top set per day."""
        start = valid_date(start_date) if start_date else None
        end = valid_date(end_date) if end_date else None
        return exercise_history_fn(workouts_or_error(), exercise, start, end)

    @server.tool()
    def key_lifts(start_date: str | None = None, end_date: str | None = None) -> dict:
        """Progress for the four key lifts: best set, latest best set and change in kg."""
        start = valid_date(start_date) if start_date else None
        end = valid_date(end_date) if end_date else None
        return key_lifts_fn(workouts_or_error(), start, end)

    @server.tool()
    def latest_workout() -> dict:
        """The most recent workout in full, with every set."""
        workouts = workouts_or_error()
        if not workouts:
            raise ToolError("the uploaded CSV has no workouts")
        w = workouts[-1]
        return {**w.summary(), "sets": [s.summary() for s in w.sets]}

    @server.custom_route("/", methods=["GET"])
    async def index(request: Request):
        return HTMLResponse(upload_page(config))

    @server.custom_route("/upload", methods=["POST"])
    async def upload(request: Request):
        form = await request.form()
        passcode = form.get("passcode")
        if passcode != config.passcode:
            return JSONResponse({"ok": False, "error": "wrong passcode"}, status_code=403)
        upload_file = form.get("file")
        if upload_file is None or not hasattr(upload_file, "read"):
            return JSONResponse({"ok": False, "error": "no file uploaded"}, status_code=400)
        data = await upload_file.read()
        filename = getattr(upload_file, "filename", "") or "strong.csv"
        try:
            result = validate_and_store(config, filename, data)
        except StrongError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        return JSONResponse({"ok": True, **result})

    @server.custom_route("/health", methods=["GET"])
    async def health(request: Request):
        try:
            workouts = load_csv(config.csv_path)
            loaded, count = True, len(workouts)
        except StrongError:
            loaded, count = False, 0
        return JSONResponse({"ok": True, "csv_loaded": loaded, "workouts": count})

    hosts = [config.host, "*.fly.dev", "*.mcp-use.com"]
    if config.host.split(":")[0] in ("localhost", "127.0.0.1"):
        hosts += ["localhost:*", "127.0.0.1:*"]
    app = server.streamable_http_app(
        stateless_http=True,
        json_response=True,
        host=config.host.split(":")[0],
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=False,
            allowed_hosts=hosts,
            allowed_origins=[config.public_url],
        ),
    )
    return app


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO)
    config = Config.from_env()
    app = create_app(config)
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8000")),
        proxy_headers=True,
        forwarded_allow_ips="*",
    )


if __name__ == "__main__":
    main()
