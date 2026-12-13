import pandas as pd

from src.urban_mobility.loading.tlc_preview import transform


def test_source_row_lineage_and_validation():
    raw = pd.DataFrame({
        "vendor_name": ["VTS"] * 4,
        "Payment_Type": ["CASH", "Cash", "Credit", "CASH"],
        "Trip_Pickup_DateTime": ["2009-01-01 10:00:00"] * 4,
        "Trip_Dropoff_DateTime": ["2009-01-01 10:02:00", "2009-01-01 09:00:00",
                                  "2009-01-01 10:00:00", "2009-01-01 10:02:00"],
        "Trip_Distance": [1, 1, 0, 1],
        "Fare_Amt": [4.1] * 4, "Tip_Amt": [0.] * 4, "Total_Amt": [4.6] * 4,
    })
    good, bad = transform(raw)
    assert good.SourceRow.tolist() == [1, 3]
    assert good.Payment.tolist() == ["Cash", "Credit"]
    assert good.SecondsElapsed.tolist() == [120, 0]
    assert bad.SourceRow.tolist() == [2, 4]
    assert bad.Reason.tolist() == ["Negative duration", "Exact duplicate"]
