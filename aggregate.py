"""Optional rebuild of the grouped counts from a local Parquet snapshot."""

from pathlib import Path
import duckdb
import json

root = Path(__file__).resolve().parent
out = root / "results"
out.mkdir(exist_ok=True)
config = json.loads((root / "ems_settings.json").read_text())
with duckdb.connect() as db:
    db.execute("SET threads=3")
    for key, value in dict(
        snapshot=str(root / "data" / "ems_2019_2025.parquet"),
        max_response=config["max_valid_response_seconds"],
        slow_seconds=config["slow_seconds"],
        validation=2024,
        test=2025,
    ).items():
        db.execute(f"SET VARIABLE {key} = ?", [value])
    for f in ["01_scope.sql", "02_scorecards.sql"]:
        db.execute((root / f).read_text())
    rows = db.sql("SELECT * FROM model_rows").df()
    rows.to_csv(out / "ems_counts.csv.gz", index=False)
    print("Responses with a previous hour of load data:", rows.n.sum())
