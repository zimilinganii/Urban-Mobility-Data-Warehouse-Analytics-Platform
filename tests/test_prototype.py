from pathlib import Path

import pandas as pd

from prototype.run_demo import canonicalize, quality_check


REPO_ROOT = Path(__file__).resolve().parents[1]


def test_sample_can_be_canonicalized_and_profiled() -> None:
    source_path = REPO_ROOT / "sample_50_rows.csv"
    source = pd.read_csv(source_path)

    canonical = canonicalize(source, source_path, 2009, 1)
    checked = quality_check(canonical)

    assert len(checked) == 50
    assert {"VendorName", "PickupDateTime", "TripDurationMinutes"}.issubset(
        checked.columns
    )
    assert set(checked["VendorName"].dropna()) == {"CMT", "DDS", "VTS"}
    assert set(checked["PaymentType"].dropna()) == {"Cash", "Credit"}


def test_negative_duration_is_quarantined() -> None:
    source = pd.read_csv(REPO_ROOT / "sample_50_rows.csv").head(1)
    source.loc[0, "Trip_Dropoff_DateTime"] = "2009-01-01 00:00:00"

    checked = quality_check(canonicalize(source, Path("fixture.csv"), 2009, 1))

    assert checked.loc[0, "QualityStatus"] == "rejected"
    assert "negative_duration" in checked.loc[0, "RejectionReason"]

