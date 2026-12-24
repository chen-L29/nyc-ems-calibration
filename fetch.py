"""Freeze the public NYC EMS monthly slices as one typed Parquet file."""

import argparse
from datetime import date
import csv
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlencode

import duckdb

ROOT = Path(__file__).resolve().parent
ENDPOINT = "https://data.cityofnewyork.us/resource/76xm-jjuj.csv"
FIELDS = (
    "incident_id",
    "incident_datetime",
    "initial_severity_level_code",
    "valid_incident_rspns_time_indc",
    "incident_response_seconds_qy",
    "borough",
    "incident_dispatch_area",
    "dispatch_response_seconds_qy",
    "incident_travel_tm_seconds_qy",
    "valid_dispatch_rspns_time_indc",
)
YEARS = tuple(range(2019, 2026))


def checksum(path):
    h = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(2**20), b""):
            h.update(block)
    return h.hexdigest()


def download(directory, year, month):
    stamp = f"{year}-{month:02}"
    start = f"{stamp}-01T00:00:00"
    end = f"{year+(month==12)}-{month%12+1:02}-01T00:00:00"
    query = urlencode(
        {
            "$select": ",".join(FIELDS),
            "$where": f"incident_datetime >= '{start}' AND incident_datetime < '{end}'",
            "$limit": 200000,
        }
    )
    target = directory / f"{stamp}.csv"
    receipt = directory / f"{stamp}.json"
    if receipt.exists() and target.exists():
        entry = json.loads(receipt.read_text())
        if checksum(target) == entry["csv_sha256"]:
            return entry
    temp = directory / f"{stamp}.partial"
    subprocess.run(
        [
            "curl",
            "-fsSL",
            "--compressed",
            "--retry",
            "3",
            "--retry-max-time",
            "150",
            "--max-time",
            "75",
            ENDPOINT + "?" + query,
            "-o",
            str(temp),
        ],
        check=True,
    )
    with temp.open(newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        if tuple(next(reader)) != FIELDS:
            raise ValueError(f"CSV columns changed for {stamp}")
        count = sum(1 for _ in reader)
    if not 0 < count < 200000:
        raise ValueError(f"Likely truncated or empty month {stamp}: {count}")
    temp.replace(target)
    entry = {
        "month": stamp,
        "count": count,
        "csv_sha256": checksum(target),
        "query": ENDPOINT + "?" + query,
    }
    receipt.write_text(json.dumps(entry, indent=2) + "\n")
    print(stamp, count, flush=True)
    return entry


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source-dir", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    args.source_dir.mkdir(parents=True, exist_ok=True)
    items = [(year, month) for year in YEARS for month in range(1, 13)]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        result = list(pool.map(lambda i: download(args.source_dir, *i), items))
    (ROOT / "data").mkdir(exist_ok=True)
    output = ROOT / "data" / "ems_2019_2025.parquet"
    path = args.source_dir.resolve()
    files = [str(path / (v["month"] + ".csv")) for v in result]
    with duckdb.connect() as db:
        db.execute("SET threads=3")
        db.read_csv(files, header=True, all_varchar=True).create_view("source_rows")
        snapshot = db.sql("""
          SELECT try_cast(incident_id AS BIGINT) AS incident_id,
                 try_cast(incident_datetime AS TIMESTAMP) AS received,
                 try_cast(initial_severity_level_code AS SMALLINT) AS initial_severity,
                 valid_incident_rspns_time_indc AS valid_response,
                 try_cast(incident_response_seconds_qy AS INTEGER) AS response_seconds,
                 borough, incident_dispatch_area AS dispatch_area,
                 try_cast(dispatch_response_seconds_qy AS INTEGER) AS dispatch_seconds,
                 try_cast(incident_travel_tm_seconds_qy AS INTEGER) AS travel_seconds,
                 valid_dispatch_rspns_time_indc AS valid_dispatch
          FROM source_rows ORDER BY received, incident_id
        """)
        actual = db.sql("SELECT count(*) FROM source_rows").fetchone()[0]
        assert actual == sum(x["count"] for x in result)
        snapshot.write_parquet(str(output), compression="zstd", row_group_size=131072)
    manifest = {
        "dataset": "76xm-jjuj",
        "snapshot_date": date.today().isoformat(),
        "years": list(YEARS),
        "rows": actual,
        "parquet_sha256": checksum(output),
        "months": result,
    }
    (ROOT / "data" / "source_manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n"
    )
    print(f"Frozen {actual} rows across {len(result)} months", flush=True)


if __name__ == "__main__":
    main()
