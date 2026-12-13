from __future__ import annotations

import argparse
import hashlib
import html
import json
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd


SOURCE_TO_CANONICAL = {
    "vendor_name": "VendorName",
    "Trip_Pickup_DateTime": "PickupDateTime",
    "Trip_Dropoff_DateTime": "DropoffDateTime",
    "Passenger_Count": "PassengerCount",
    "Trip_Distance": "TripDistance",
    "Start_Lon": "PickupLongitude",
    "Start_Lat": "PickupLatitude",
    "Rate_Code": "RateCode",
    "store_and_forward": "StoreAndForwardFlag",
    "End_Lon": "DropoffLongitude",
    "End_Lat": "DropoffLatitude",
    "Payment_Type": "PaymentType",
    "Fare_Amt": "FareAmount",
    "surcharge": "SurchargeAmount",
    "mta_tax": "MtaTaxAmount",
    "Tip_Amt": "TipAmount",
    "Tolls_Amt": "TollsAmount",
    "Total_Amt": "TotalAmount",
}

NUMERIC_COLUMNS = [
    "PassengerCount",
    "TripDistance",
    "PickupLongitude",
    "PickupLatitude",
    "DropoffLongitude",
    "DropoffLatitude",
    "FareAmount",
    "SurchargeAmount",
    "MtaTaxAmount",
    "TipAmount",
    "TollsAmount",
    "TotalAmount",
]

CANONICAL_COLUMNS = [
    "VendorName",
    "PickupDateTime",
    "DropoffDateTime",
    "PassengerCount",
    "TripDistance",
    "PickupLongitude",
    "PickupLatitude",
    "RateCode",
    "StoreAndForwardFlag",
    "DropoffLongitude",
    "DropoffLatitude",
    "PaymentType",
    "FareAmount",
    "SurchargeAmount",
    "MtaTaxAmount",
    "TipAmount",
    "TollsAmount",
    "TotalAmount",
]


def read_source(source_path: Path, limit: int) -> pd.DataFrame:
    """Read a source partition and optionally cap it for a quick demo run."""
    if source_path.suffix.lower() == ".parquet":
        source = pd.read_parquet(source_path)
    elif source_path.suffix.lower() == ".csv":
        source = pd.read_csv(source_path)
    else:
        raise ValueError(f"Unsupported source format: {source_path.suffix}")

    if limit > 0:
        source = source.head(limit)
    return source.reset_index(drop=True)


def canonicalize(
    source: pd.DataFrame,
    source_path: Path,
    source_year: int,
    source_month: int,
) -> pd.DataFrame:
    """Create the canonical Silver shape while retaining source lineage."""
    working = source.copy()
    working.insert(0, "SourceRowNumber", range(1, len(working) + 1))
    working = working.rename(columns=SOURCE_TO_CANONICAL)

    for column in CANONICAL_COLUMNS:
        if column not in working.columns:
            working[column] = pd.NA

    for column in NUMERIC_COLUMNS:
        working[column] = pd.to_numeric(working[column], errors="coerce")

    working["PickupDateTime"] = pd.to_datetime(
        working["PickupDateTime"], errors="coerce"
    )
    working["DropoffDateTime"] = pd.to_datetime(
        working["DropoffDateTime"], errors="coerce"
    )

    for column in ["VendorName", "RateCode", "StoreAndForwardFlag"]:
        working[column] = working[column].astype("string").str.strip()

    payment_map = {
        "cash": "Cash",
        "credit": "Credit",
        "no charge": "No Charge",
        "dispute": "Dispute",
    }
    payment_values = working["PaymentType"].astype("string").str.strip()
    working["PaymentType"] = payment_values.map(
        lambda value: (
            payment_map.get(str(value).lower(), str(value).title())
            if pd.notna(value)
            else pd.NA
        )
    ).astype("string")

    working["TripDurationMinutes"] = (
        working["DropoffDateTime"] - working["PickupDateTime"]
    ).dt.total_seconds() / 60
    working["PickupDate"] = working["PickupDateTime"].dt.date.astype("string")
    working["DropoffDate"] = working["DropoffDateTime"].dt.date.astype("string")
    working["PickupHour"] = working["PickupDateTime"].dt.hour.astype("Int64")
    working["PickupDayOfWeek"] = working["PickupDateTime"].dt.day_name().astype(
        "string"
    )
    working["SourceFile"] = str(source_path)
    working["SourceYear"] = source_year
    working["SourceMonth"] = source_month

    key_columns = [
        "VendorName",
        "PickupDateTime",
        "DropoffDateTime",
        "PassengerCount",
        "TripDistance",
        "PickupLongitude",
        "PickupLatitude",
        "DropoffLongitude",
        "DropoffLatitude",
        "TotalAmount",
    ]

    def row_key(row: pd.Series) -> str:
        values = [
            "" if pd.isna(row[column]) else str(row[column])
            for column in key_columns
        ]
        return hashlib.sha1("|".join(values).encode("utf-8")).hexdigest()

    working["TripBusinessKey"] = working.apply(row_key, axis=1)
    return working


def quality_check(records: pd.DataFrame) -> pd.DataFrame:
    """Apply transparent, source-evidence-driven rules for the demo."""
    checked = records.copy()
    source_columns = list(SOURCE_TO_CANONICAL.values())

    reasons: dict[str, pd.Series] = {
        "missing_vendor": checked["VendorName"].isna(),
        "missing_payment_type": checked["PaymentType"].isna(),
        "invalid_pickup_timestamp": checked["PickupDateTime"].isna(),
        "invalid_dropoff_timestamp": checked["DropoffDateTime"].isna(),
        "negative_duration": checked["TripDurationMinutes"].notna()
        & (checked["TripDurationMinutes"] < 0),
        "negative_distance": checked["TripDistance"].notna()
        & (checked["TripDistance"] < 0),
        "invalid_pickup_longitude": checked["PickupLongitude"].notna()
        & ~checked["PickupLongitude"].between(-180, 180),
        "invalid_pickup_latitude": checked["PickupLatitude"].notna()
        & ~checked["PickupLatitude"].between(-90, 90),
        "invalid_dropoff_longitude": checked["DropoffLongitude"].notna()
        & ~checked["DropoffLongitude"].between(-180, 180),
        "invalid_dropoff_latitude": checked["DropoffLatitude"].notna()
        & ~checked["DropoffLatitude"].between(-90, 90),
        "negative_fare": checked["FareAmount"].notna()
        & (checked["FareAmount"] < 0),
        "negative_surcharge": checked["SurchargeAmount"].notna()
        & (checked["SurchargeAmount"] < 0),
        "negative_tip": checked["TipAmount"].notna()
        & (checked["TipAmount"] < 0),
        "negative_tolls": checked["TollsAmount"].notna()
        & (checked["TollsAmount"] < 0),
        "negative_total": checked["TotalAmount"].notna()
        & (checked["TotalAmount"] < 0),
        "duplicate_source_row": checked.duplicated(
            subset=source_columns, keep="first"
        ),
    }

    reason_frame = pd.DataFrame(reasons)
    checked["RejectionReason"] = reason_frame.apply(
        lambda row: "; ".join(row.index[row].tolist()), axis=1
    )
    checked["QualityStatus"] = reason_frame.any(axis=1).map(
        {True: "rejected", False: "accepted"}
    )

    checked["QualityWarning"] = ""
    zero_duration = checked["TripDurationMinutes"].eq(0)
    zero_distance = checked["TripDistance"].eq(0)
    checked.loc[zero_duration, "QualityWarning"] = "zero_duration"
    checked.loc[
        zero_distance & (checked["QualityWarning"] == ""), "QualityWarning"
    ] = "zero_distance"
    checked.loc[
        zero_duration & zero_distance, "QualityWarning"
    ] = "zero_duration; zero_distance"
    return checked


def as_date_key(value: Any) -> int | None:
    if pd.isna(value):
        return None
    timestamp = pd.Timestamp(value)
    return int(timestamp.strftime("%Y%m%d"))


def as_time_key(value: Any) -> int | None:
    if pd.isna(value):
        return None
    timestamp = pd.Timestamp(value)
    return int(timestamp.strftime("%H%M%S"))


def as_sql_value(value: Any) -> Any:
    if value is None or pd.isna(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.isoformat(sep=" ")
    if hasattr(value, "item"):
        return value.item()
    return value


def build_warehouse(
    accepted: pd.DataFrame,
    warehouse_path: Path,
    run_id: str,
    source_path: Path,
    rows_read: int,
    rejected_count: int,
) -> dict[str, Any]:
    """Load a compact SQLite star schema that mirrors the SQL Server target."""
    warehouse_path.parent.mkdir(parents=True, exist_ok=True)
    if warehouse_path.exists():
        warehouse_path.unlink()

    connection = sqlite3.connect(warehouse_path)
    connection.execute("PRAGMA foreign_keys = ON")
    cursor = connection.cursor()

    cursor.executescript(
        """
        CREATE TABLE dim_date (
            date_key INTEGER PRIMARY KEY,
            full_date TEXT NOT NULL UNIQUE,
            year INTEGER NOT NULL,
            month INTEGER NOT NULL,
            day INTEGER NOT NULL,
            day_name TEXT NOT NULL
        );

        CREATE TABLE dim_time (
            time_key INTEGER PRIMARY KEY,
            hour INTEGER NOT NULL,
            minute INTEGER NOT NULL,
            second INTEGER NOT NULL
        );

        CREATE TABLE dim_vendor (
            vendor_key INTEGER PRIMARY KEY AUTOINCREMENT,
            vendor_name TEXT NOT NULL UNIQUE
        );

        CREATE TABLE dim_payment_type (
            payment_type_key INTEGER PRIMARY KEY AUTOINCREMENT,
            payment_type TEXT NOT NULL UNIQUE
        );

        CREATE TABLE fact_trip (
            trip_key INTEGER PRIMARY KEY AUTOINCREMENT,
            trip_business_key TEXT NOT NULL UNIQUE,
            pickup_date_key INTEGER NOT NULL REFERENCES dim_date(date_key),
            dropoff_date_key INTEGER NOT NULL REFERENCES dim_date(date_key),
            pickup_time_key INTEGER NOT NULL REFERENCES dim_time(time_key),
            dropoff_time_key INTEGER NOT NULL REFERENCES dim_time(time_key),
            vendor_key INTEGER NOT NULL REFERENCES dim_vendor(vendor_key),
            payment_type_key INTEGER NOT NULL REFERENCES dim_payment_type(payment_type_key),
            passenger_count INTEGER,
            trip_distance REAL,
            duration_minutes REAL,
            fare_amount REAL,
            surcharge_amount REAL,
            mta_tax_amount REAL,
            tip_amount REAL,
            tolls_amount REAL,
            total_amount REAL,
            pickup_longitude REAL,
            pickup_latitude REAL,
            dropoff_longitude REAL,
            dropoff_latitude REAL,
            source_file TEXT NOT NULL,
            source_row_number INTEGER NOT NULL
        );

        CREATE TABLE audit_pipeline_run (
            run_id TEXT PRIMARY KEY,
            pipeline_name TEXT NOT NULL,
            status TEXT NOT NULL,
            source_file TEXT NOT NULL,
            rows_read INTEGER NOT NULL,
            rows_accepted INTEGER NOT NULL,
            rows_rejected INTEGER NOT NULL,
            rows_loaded INTEGER NOT NULL,
            started_at_utc TEXT NOT NULL,
            finished_at_utc TEXT NOT NULL
        );
        """
    )

    dates: set[date] = set()
    times: set[tuple[int, int, int]] = set()
    for column in ["PickupDateTime", "DropoffDateTime"]:
        dates.update(timestamp.date() for timestamp in accepted[column].dropna())
        times.update(
            (timestamp.hour, timestamp.minute, timestamp.second)
            for timestamp in accepted[column].dropna()
        )

    date_rows = []
    for current_date in sorted(dates):
        date_rows.append(
            (
                int(current_date.strftime("%Y%m%d")),
                current_date.isoformat(),
                current_date.year,
                current_date.month,
                current_date.day,
                current_date.strftime("%A"),
            )
        )
    cursor.executemany(
        "INSERT INTO dim_date VALUES (?, ?, ?, ?, ?, ?)", date_rows
    )

    time_rows = [
        (
            hour * 10000 + minute * 100 + second,
            hour,
            minute,
            second,
        )
        for hour, minute, second in sorted(times)
    ]
    cursor.executemany("INSERT INTO dim_time VALUES (?, ?, ?, ?)", time_rows)

    vendors = sorted(accepted["VendorName"].dropna().unique().tolist())
    cursor.executemany(
        "INSERT INTO dim_vendor(vendor_name) VALUES (?)",
        [(str(vendor),) for vendor in vendors],
    )
    payments = sorted(accepted["PaymentType"].dropna().unique().tolist())
    cursor.executemany(
        "INSERT INTO dim_payment_type(payment_type) VALUES (?)",
        [(str(payment),) for payment in payments],
    )

    vendor_keys = {
        row[1]: row[0]
        for row in cursor.execute("SELECT vendor_key, vendor_name FROM dim_vendor")
    }
    payment_keys = {
        row[1]: row[0]
        for row in cursor.execute(
            "SELECT payment_type_key, payment_type FROM dim_payment_type"
        )
    }

    fact_rows = []
    for _, row in accepted.iterrows():
        fact_rows.append(
            (
                row["TripBusinessKey"],
                as_date_key(row["PickupDateTime"]),
                as_date_key(row["DropoffDateTime"]),
                as_time_key(row["PickupDateTime"]),
                as_time_key(row["DropoffDateTime"]),
                vendor_keys[str(row["VendorName"])],
                payment_keys[str(row["PaymentType"])],
                as_sql_value(row["PassengerCount"]),
                as_sql_value(row["TripDistance"]),
                as_sql_value(row["TripDurationMinutes"]),
                as_sql_value(row["FareAmount"]),
                as_sql_value(row["SurchargeAmount"]),
                as_sql_value(row["MtaTaxAmount"]),
                as_sql_value(row["TipAmount"]),
                as_sql_value(row["TollsAmount"]),
                as_sql_value(row["TotalAmount"]),
                as_sql_value(row["PickupLongitude"]),
                as_sql_value(row["PickupLatitude"]),
                as_sql_value(row["DropoffLongitude"]),
                as_sql_value(row["DropoffLatitude"]),
                str(row["SourceFile"]),
                int(row["SourceRowNumber"]),
            )
        )

    cursor.executemany(
        """
        INSERT INTO fact_trip (
            trip_business_key, pickup_date_key, dropoff_date_key,
            pickup_time_key, dropoff_time_key, vendor_key, payment_type_key,
            passenger_count, trip_distance, duration_minutes, fare_amount,
            surcharge_amount, mta_tax_amount, tip_amount, tolls_amount,
            total_amount, pickup_longitude, pickup_latitude,
            dropoff_longitude, dropoff_latitude, source_file, source_row_number
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        fact_rows,
    )

    cursor.executescript(
        """
        CREATE VIEW vw_trip_daily AS
        SELECT
            d.full_date,
            d.year,
            d.month,
            COUNT(*) AS trip_count,
            ROUND(SUM(f.total_amount), 2) AS total_revenue,
            ROUND(AVG(f.fare_amount), 2) AS average_fare,
            ROUND(AVG(f.trip_distance), 2) AS average_distance,
            ROUND(AVG(f.duration_minutes), 2) AS average_duration
        FROM fact_trip f
        JOIN dim_date d ON d.date_key = f.pickup_date_key
        GROUP BY d.full_date, d.year, d.month;

        CREATE VIEW vw_trip_by_hour AS
        SELECT
            t.hour,
            COUNT(*) AS trip_count,
            ROUND(SUM(f.total_amount), 2) AS total_revenue
        FROM fact_trip f
        JOIN dim_time t ON t.time_key = f.pickup_time_key
        GROUP BY t.hour;

        CREATE VIEW vw_trip_by_vendor AS
        SELECT
            v.vendor_name,
            COUNT(*) AS trip_count,
            ROUND(SUM(f.total_amount), 2) AS total_revenue
        FROM fact_trip f
        JOIN dim_vendor v ON v.vendor_key = f.vendor_key
        GROUP BY v.vendor_name;

        CREATE VIEW vw_trip_by_payment AS
        SELECT
            p.payment_type,
            COUNT(*) AS trip_count,
            ROUND(SUM(f.total_amount), 2) AS total_revenue
        FROM fact_trip f
        JOIN dim_payment_type p ON p.payment_type_key = f.payment_type_key
        GROUP BY p.payment_type;
        """
    )

    finished_at = datetime.now(timezone.utc)
    cursor.execute(
        """
        INSERT INTO audit_pipeline_run (
            run_id, pipeline_name, status, source_file, rows_read,
            rows_accepted, rows_rejected, rows_loaded,
            started_at_utc, finished_at_utc
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            run_id,
            "tlc_local_prototype",
            "success",
            str(source_path),
            rows_read,
            len(accepted),
            rejected_count,
            len(fact_rows),
            finished_at.isoformat(),
            finished_at.isoformat(),
        ),
    )
    connection.commit()

    metrics = cursor.execute(
        """
        SELECT
            COUNT(*),
            COALESCE(SUM(total_amount), 0),
            COALESCE(AVG(fare_amount), 0),
            COALESCE(AVG(duration_minutes), 0),
            COALESCE(AVG(trip_distance), 0)
        FROM fact_trip
        """
    ).fetchone()
    hourly = cursor.execute(
        "SELECT hour, trip_count, total_revenue FROM vw_trip_by_hour ORDER BY hour"
    ).fetchall()
    vendor_summary = cursor.execute(
        "SELECT vendor_name, trip_count, total_revenue FROM vw_trip_by_vendor ORDER BY trip_count DESC"
    ).fetchall()
    payment_summary = cursor.execute(
        "SELECT payment_type, trip_count, total_revenue FROM vw_trip_by_payment ORDER BY trip_count DESC"
    ).fetchall()
    daily = cursor.execute(
        "SELECT full_date, trip_count, total_revenue, average_fare, average_distance, average_duration FROM vw_trip_daily ORDER BY full_date"
    ).fetchall()
    table_counts = {
        table: cursor.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in [
            "dim_date",
            "dim_time",
            "dim_vendor",
            "dim_payment_type",
            "fact_trip",
            "audit_pipeline_run",
        ]
    }
    connection.close()

    return {
        "trip_count": int(metrics[0]),
        "total_revenue": float(metrics[1]),
        "average_fare": float(metrics[2]),
        "average_duration": float(metrics[3]),
        "average_distance": float(metrics[4]),
        "hourly": [
            {
                "hour": int(row[0]),
                "trip_count": int(row[1]),
                "total_revenue": float(row[2] or 0),
            }
            for row in hourly
        ],
        "vendors": [
            {
                "vendor": row[0],
                "trip_count": int(row[1]),
                "total_revenue": float(row[2] or 0),
            }
            for row in vendor_summary
        ],
        "payments": [
            {
                "payment_type": row[0],
                "trip_count": int(row[1]),
                "total_revenue": float(row[2] or 0),
            }
            for row in payment_summary
        ],
        "daily": [
            {
                "date": row[0],
                "trip_count": int(row[1]),
                "total_revenue": float(row[2] or 0),
                "average_fare": float(row[3] or 0),
                "average_distance": float(row[4] or 0),
                "average_duration": float(row[5] or 0),
            }
            for row in daily
        ],
        "table_counts": table_counts,
    }


def money(value: float) -> str:
    return "$" + f"{value:,.2f}"


def number(value: float) -> str:
    return f"{value:,.1f}"


def bar_rows(
    rows: list[dict[str, Any]],
    label_key: str,
    value_key: str,
    formatter: str = "{value:,.0f}",
) -> str:
    if not rows:
        return '<p class="muted">No accepted rows were available.</p>'
    max_value = max(float(row[value_key]) for row in rows) or 1
    output = []
    for row in rows:
        value = float(row[value_key])
        width = value / max_value * 100
        label = html.escape(str(row[label_key]))
        output.append(
            f'<div class="bar-row"><span class="bar-label">{label}</span>'
            f'<div class="bar-track"><div class="bar-fill" style="width:{width:.1f}%"></div></div>'
            f'<span class="bar-value">{formatter.format(value=value)}</span></div>'
        )
    return "".join(output)


def render_dashboard(
    dashboard_path: Path,
    source_path: Path,
    source_rows: int,
    accepted: pd.DataFrame,
    rejected: pd.DataFrame,
    metrics: dict[str, Any],
    silver_path: Path,
    warehouse_path: Path,
) -> None:
    dashboard_path.parent.mkdir(parents=True, exist_ok=True)
    accepted_count = len(accepted)
    rejected_count = len(rejected)
    acceptance_rate = accepted_count / source_rows * 100 if source_rows else 0
    warning_count = int((accepted["QualityWarning"] != "").sum())
    zero_duration_count = int(accepted["TripDurationMinutes"].eq(0).sum())
    zero_distance_count = int(accepted["TripDistance"].eq(0).sum())

    rejected_rows = "".join(
        "<tr>"
        f"<td>{int(row.SourceRowNumber)}</td>"
        f"<td>{html.escape(str(row.RejectionReason))}</td>"
        "</tr>"
        for _, row in rejected.head(10).iterrows()
    )
    if not rejected_rows:
        rejected_rows = (
            '<tr><td colspan="2" class="muted">No rejected rows in this demo run.</td></tr>'
        )

    vendor_bars = bar_rows(metrics["vendors"], "vendor", "trip_count")
    payment_bars = bar_rows(metrics["payments"], "payment_type", "trip_count")
    hour_rows = [
        {"hour": f"{row['hour']:02d}:00", "trip_count": row["trip_count"]}
        for row in metrics["hourly"]
    ]
    hour_bars = bar_rows(hour_rows, "hour", "trip_count")

    daily_rows = "".join(
        "<tr>"
        f"<td>{html.escape(row['date'])}</td>"
        f"<td>{row['trip_count']:,}</td>"
        f"<td>{money(row['total_revenue'])}</td>"
        f"<td>{money(row['average_fare'])}</td>"
        f"<td>{number(row['average_distance'])} mi</td>"
        f"<td>{number(row['average_duration'])} min</td>"
        "</tr>"
        for row in metrics["daily"]
    )
    if not daily_rows:
        daily_rows = (
            '<tr><td colspan="6" class="muted">No accepted rows in the warehouse.</td></tr>'
        )

    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    source_display = html.escape(str(source_path))
    silver_display = html.escape(str(silver_path))
    warehouse_display = html.escape(str(warehouse_path))
    page = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Urban Mobility Warehouse Preview</title>
  <style>
    :root {{
      --ink: #172033;
      --muted: #667085;
      --line: #e4e7ec;
      --surface: #ffffff;
      --wash: #f5f7fb;
      --blue: #2563eb;
      --teal: #0f766e;
      --amber: #b45309;
      --red: #b42318;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--wash);
      color: var(--ink);
      font: 14px/1.45 Inter, ui-sans-serif, system-ui, -apple-system, Segoe UI, sans-serif;
    }}
    .shell {{ max-width: 1360px; margin: 0 auto; padding: 34px 28px 60px; }}
    .eyebrow {{ color: var(--blue); font-size: 12px; font-weight: 750; letter-spacing: .12em; text-transform: uppercase; }}
    h1 {{ margin: 8px 0 4px; font-size: 32px; letter-spacing: -.04em; }}
    h2 {{ margin: 0 0 16px; font-size: 18px; letter-spacing: -.02em; }}
    h3 {{ margin: 0 0 10px; font-size: 14px; }}
    .subtitle {{ color: var(--muted); margin: 0 0 24px; }}
    .flow {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 10px; margin: 24px 0; }}
    .flow-step {{ background: var(--surface); border: 1px solid var(--line); border-radius: 12px; padding: 14px; position: relative; }}
    .flow-step:not(:last-child)::after {{ content: "→"; color: var(--blue); position: absolute; right: -18px; top: 18px; font-size: 22px; z-index: 2; }}
    .flow-step strong {{ display: block; font-size: 14px; }}
    .flow-step span {{ color: var(--muted); font-size: 12px; }}
    .kpis {{ display: grid; grid-template-columns: repeat(6, 1fr); gap: 12px; margin: 18px 0; }}
    .kpi, .card {{ background: var(--surface); border: 1px solid var(--line); border-radius: 14px; }}
    .kpi {{ padding: 16px; }}
    .kpi .label {{ color: var(--muted); font-size: 12px; }}
    .kpi .value {{ display: block; margin-top: 6px; font-size: 24px; font-weight: 760; letter-spacing: -.03em; }}
    .kpi.good .value {{ color: var(--teal); }}
    .kpi.warn .value {{ color: var(--amber); }}
    .grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; margin-top: 16px; }}
    .card {{ padding: 20px; }}
    .wide {{ grid-column: 1 / -1; }}
    .bar-row {{ display: grid; grid-template-columns: 86px 1fr 60px; gap: 10px; align-items: center; margin: 10px 0; }}
    .bar-label, .bar-value {{ font-size: 12px; }}
    .bar-value {{ color: var(--muted); text-align: right; }}
    .bar-track {{ background: #edf1f7; border-radius: 99px; height: 10px; overflow: hidden; }}
    .bar-fill {{ background: linear-gradient(90deg, var(--blue), #72a1ff); border-radius: inherit; height: 100%; }}
    table {{ width: 100%; border-collapse: collapse; }}
    th, td {{ border-bottom: 1px solid var(--line); padding: 9px 8px; text-align: left; font-size: 12px; }}
    th {{ color: var(--muted); font-weight: 650; }}
    .muted {{ color: var(--muted); }}
    .note {{ background: #eef4ff; border: 1px solid #c9dbff; border-radius: 10px; color: #24447b; padding: 12px 14px; }}
    .schema {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 10px; }}
    .schema-item {{ background: #fafbfc; border: 1px solid var(--line); border-radius: 10px; padding: 12px; }}
    .schema-item strong {{ display: block; font-size: 12px; }}
    .schema-item span {{ color: var(--muted); font-size: 11px; }}
    code {{ background: #f2f4f7; border-radius: 4px; padding: 2px 4px; font-size: 11px; }}
    footer {{ color: var(--muted); font-size: 12px; margin-top: 22px; }}
    @media (max-width: 950px) {{
      .kpis {{ grid-template-columns: repeat(3, 1fr); }}
      .flow {{ grid-template-columns: 1fr; }}
      .flow-step:not(:last-child)::after {{ content: "↓"; right: 15px; top: 42px; }}
      .schema {{ grid-template-columns: repeat(2, 1fr); }}
    }}
    @media (max-width: 620px) {{
      .shell {{ padding: 24px 16px 40px; }}
      .kpis, .grid {{ grid-template-columns: 1fr; }}
      .wide {{ grid-column: auto; }}
    }}
  </style>
</head>
<body>
  <main class="shell">
    <div class="eyebrow">Prototype preview · generated {generated_at}</div>
    <h1>Urban Mobility Warehouse</h1>
    <p class="subtitle">A thin slice of the planned NYC TLC platform: one source partition, governed Silver records, a star-shaped warehouse, and dashboard-ready aggregates.</p>

    <section class="flow" aria-label="Data flow">
      <div class="flow-step"><strong>Source</strong><span>NYC TLC Parquet/CSV</span></div>
      <div class="flow-step"><strong>Bronze</strong><span>Source-aligned partition</span></div>
      <div class="flow-step"><strong>Silver</strong><span>Canonical + quality status</span></div>
      <div class="flow-step"><strong>Warehouse</strong><span>Dimensions + FactTrip</span></div>
      <div class="flow-step"><strong>Dashboard</strong><span>Curated analytical views</span></div>
    </section>

    <section class="kpis">
      <div class="kpi good"><span class="label">Trips loaded</span><span class="value">{metrics['trip_count']:,}</span></div>
      <div class="kpi"><span class="label">Total revenue</span><span class="value">{money(metrics['total_revenue'])}</span></div>
      <div class="kpi"><span class="label">Average fare</span><span class="value">{money(metrics['average_fare'])}</span></div>
      <div class="kpi"><span class="label">Average duration</span><span class="value">{number(metrics['average_duration'])} min</span></div>
      <div class="kpi"><span class="label">Average distance</span><span class="value">{number(metrics['average_distance'])} mi</span></div>
      <div class="kpi {'good' if acceptance_rate == 100 else 'warn'}"><span class="label">Silver acceptance</span><span class="value">{acceptance_rate:.1f}%</span></div>
    </section>

    <div class="note">
      <strong>Demo controls:</strong> read {source_rows:,} rows from <code>{source_display}</code>, accepted {accepted_count:,}, quarantined {rejected_count:,}. Warnings are retained for {warning_count:,} accepted rows ({zero_duration_count:,} zero-duration and {zero_distance_count:,} zero-distance).
    </div>

    <section class="grid">
      <article class="card">
        <h2>Trips by pickup hour</h2>
        {hour_bars}
      </article>
      <article class="card">
        <h2>Vendor mix</h2>
        {vendor_bars}
      </article>
      <article class="card">
        <h2>Payment mix</h2>
        {payment_bars}
      </article>
      <article class="card">
        <h2>Warehouse tables</h2>
        <div class="schema">
          <div class="schema-item"><strong>FactTrip</strong><span>{metrics['table_counts']['fact_trip']:,} rows</span></div>
          <div class="schema-item"><strong>DimDate</strong><span>{metrics['table_counts']['dim_date']:,} rows</span></div>
          <div class="schema-item"><strong>DimTime</strong><span>{metrics['table_counts']['dim_time']:,} rows</span></div>
          <div class="schema-item"><strong>DimVendor</strong><span>{metrics['table_counts']['dim_vendor']:,} rows</span></div>
          <div class="schema-item"><strong>DimPayment</strong><span>{metrics['table_counts']['dim_payment_type']:,} rows</span></div>
        </div>
      </article>
      <article class="card wide">
        <h2>Daily analytical view</h2>
        <table>
          <thead><tr><th>Pickup date</th><th>Trips</th><th>Revenue</th><th>Avg fare</th><th>Avg distance</th><th>Avg duration</th></tr></thead>
          <tbody>{daily_rows}</tbody>
        </table>
      </article>
      <article class="card wide">
        <h2>Quarantine preview</h2>
        <table>
          <thead><tr><th>Source row</th><th>Reason</th></tr></thead>
          <tbody>{rejected_rows}</tbody>
        </table>
      </article>
      <article class="card wide">
        <h2>Artifacts produced</h2>
        <table>
          <tbody>
            <tr><th>Silver output</th><td><code>{silver_display}</code></td></tr>
            <tr><th>Local warehouse</th><td><code>{warehouse_display}</code></td></tr>
            <tr><th>SQL Server next step</th><td><code>databases/migrations/V001__prototype_warehouse.sql</code></td></tr>
          </tbody>
        </table>
      </article>
    </section>
    <footer>Prototype only: the warehouse engine is local SQLite because the configured SQL Server Express instance was not reachable in this session. The dimensional grain remains one row per accepted completed trip.</footer>
  </main>
</body>
</html>
"""
    dashboard_path.write_text(page, encoding="utf-8")


def default_source(repo_root: Path) -> Path:
    sample = repo_root / "sample_50_rows.csv"
    if sample.exists():
        return sample
    return (
        repo_root
        / "data"
        / "bronze"
        / "yellow_taxi"
        / "year=2009"
        / "month=01"
        / "source.parquet"
    )


def main() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(
        description="Run a small source-to-warehouse dashboard preview."
    )
    parser.add_argument(
        "--source",
        type=Path,
        help="CSV or Parquet source path. Defaults to sample_50_rows.csv.",
    )
    parser.add_argument("--year", type=int, default=2009)
    parser.add_argument("--month", type=int, default=1)
    parser.add_argument(
        "--limit",
        type=int,
        default=50,
        help="Rows to process for the preview; use 0 for the full source.",
    )
    parser.add_argument("--output-root", type=Path, default=Path("data"))
    parser.add_argument(
        "--dashboard", type=Path, default=Path("dashboard/index.html")
    )
    args = parser.parse_args()

    source_path = args.source or default_source(repo_root)
    if not source_path.is_absolute():
        source_path = repo_root / source_path
    if not source_path.exists():
        raise FileNotFoundError(f"Source file not found: {source_path}")

    output_root = args.output_root
    if not output_root.is_absolute():
        output_root = repo_root / output_root
    dashboard_path = args.dashboard
    if not dashboard_path.is_absolute():
        dashboard_path = repo_root / dashboard_path

    run_id = datetime.now(timezone.utc).strftime("demo-%Y%m%dT%H%M%SZ")
    source = read_source(source_path, args.limit)
    canonical = canonicalize(source, source_path, args.year, args.month)
    checked = quality_check(canonical)
    accepted = checked.loc[checked["QualityStatus"] == "accepted"].copy()
    rejected = checked.loc[checked["QualityStatus"] == "rejected"].copy()

    partition = (
        output_root
        / "silver"
        / "yellow_taxi"
        / f"year={args.year}"
        / f"month={args.month:02d}"
    )
    partition.mkdir(parents=True, exist_ok=True)
    silver_path = partition / "silver.parquet"
    quarantine_partition = (
        output_root
        / "quarantine"
        / "yellow_taxi"
        / f"year={args.year}"
        / f"month={args.month:02d}"
    )
    quarantine_partition.mkdir(parents=True, exist_ok=True)
    quarantine_path = quarantine_partition / "rejected.parquet"

    accepted.to_parquet(silver_path, index=False)
    rejected.to_parquet(quarantine_path, index=False)

    warehouse_path = output_root / "gold" / "urban_mobility_demo.sqlite"
    metrics = build_warehouse(
        accepted=accepted,
        warehouse_path=warehouse_path,
        run_id=run_id,
        source_path=source_path,
        rows_read=len(source),
        rejected_count=len(rejected),
    )

    metadata = {
        "run_id": run_id,
        "source_file": str(source_path),
        "source_year": args.year,
        "source_month": args.month,
        "rows_read": len(source),
        "rows_accepted": len(accepted),
        "rows_rejected": len(rejected),
        "rows_loaded": metrics["trip_count"],
        "silver_output": str(silver_path),
        "quarantine_output": str(quarantine_path),
        "warehouse_output": str(warehouse_path),
    }
    (partition / "metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    render_dashboard(
        dashboard_path=dashboard_path,
        source_path=source_path,
        source_rows=len(source),
        accepted=accepted,
        rejected=rejected,
        metrics=metrics,
        silver_path=silver_path,
        warehouse_path=warehouse_path,
    )

    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()

