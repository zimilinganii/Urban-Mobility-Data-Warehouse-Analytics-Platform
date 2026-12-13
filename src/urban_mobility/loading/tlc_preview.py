"""Load a bounded January 2009 Yellow Taxi extract into SQL Express."""
from pathlib import Path
import re

import pandas as pd
import pyarrow.parquet as pq
import pyodbc

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "data/bronze/yellow_taxi/year=2009/month=01/source.parquet"
CONNECTION = (r"DRIVER={ODBC Driver 18 for SQL Server};SERVER=.\SQLEXPRESS;"
              "DATABASE=UrbanMobilityDW_DEV;Trusted_Connection=yes;TrustServerCertificate=yes")


def transform(raw):
    df = pd.DataFrame(index=raw.index)
    df["SourceRow"] = range(1, len(raw)+1)
    df["Vendor"] = raw.vendor_name.str.strip().fillna("Unknown")
    df["Payment"] = raw.Payment_Type.str.strip().str.title().fillna("Unknown")
    df["Pickup"] = pd.to_datetime(raw.Trip_Pickup_DateTime, errors="coerce")
    df["Dropoff"] = pd.to_datetime(raw.Trip_Dropoff_DateTime, errors="coerce")
    df["SecondsElapsed"] = (df.Dropoff-df.Pickup).dt.total_seconds()
    df["Miles"] = raw.Trip_Distance.round(4)
    for label in ("Fare", "Tip", "Total"):
        df[label] = raw[label+"_Amt"].round(2)
    reason = pd.Series("", index=df.index)
    for invalid, message in [
        (df.SecondsElapsed.isna(), "Invalid timestamp"),
        (df.SecondsElapsed < 0, "Negative duration"),
        (df.Pickup.dt.strftime("%Y-%m") != "2009-01", "Outside period"),
        (df.Miles.isna() | (df.Miles < 0), "Invalid distance"),
        (df[["Fare","Total","Tip"]].isna().any(axis=1), "Missing amount"),
        (raw.duplicated(), "Exact duplicate"),
    ]:
        reason.loc[invalid & reason.eq("")] = message
    ok = reason.eq("")
    return df[ok], df.loc[~ok, ["SourceRow"]].assign(Reason=reason[~ok])


def load():
    if __package__:
        from .zones import locate
    else:
        from zones import locate
    raw = next(pq.ParquetFile(SOURCE).iter_batches(batch_size=50000)).to_pandas()
    good, bad = transform(raw)
    if good.empty:
        raise ValueError("No accepted records")
    zones, pickups, drops = locate(raw, ROOT / "data/bronze/reference")
    with pyodbc.connect(CONNECTION, timeout=8) as db:
        cur = db.cursor()
        sql = (ROOT / "databases/migrations/tlc_preview.sql").read_text()
        sql += "\nGO\n" + (ROOT / "databases/migrations/tlc_star.sql").read_text()
        for statement in re.split(r"(?m)^GO\s*$", sql):
            cur.execute(statement)
        for key, borough, zone, service in zones:
            cur.execute("IF NOT EXISTS (SELECT 1 FROM tlc_preview.DimZone WHERE ZoneKey=?) "
                        "INSERT tlc_preview.DimZone VALUES (?,?,?,?)", key,key,borough,zone,service)
        for d in pd.date_range(min(pd.Timestamp("2009-01-01"),good.Pickup.min().normalize()),
                               max(pd.Timestamp("2009-01-31"),good.Dropoff.max().normalize())):
            key = int(d.strftime("%Y%m%d"))
            cur.execute("IF NOT EXISTS (SELECT 1 FROM tlc_preview.DimDate WHERE DateKey=?) "
                        "INSERT tlc_preview.DimDate VALUES (?,?,?,?,?)", key,key,d.date(),
                        d.date().isoformat(),d.day_name(),"Weekend" if d.weekday()>=5 else "Weekday")
        batch = cur.execute(
            "INSERT tlc_preview.Batch(SourceFile,RowsRead) OUTPUT inserted.BatchID VALUES (?,?)",
            SOURCE.relative_to(ROOT).as_posix(), len(raw)).fetchval()
        for name in ("Vendor","Payment"):
            for value in good[name].unique():
                cur.execute(f"IF NOT EXISTS (SELECT 1 FROM tlc_preview.Dim{name} WHERE {name}=?) "
                            f"INSERT tlc_preview.Dim{name}({name}) VALUES (?)", value, value)
            keys = {v:k for k,v in cur.execute(f"SELECT {name}Key,{name} FROM tlc_preview.Dim{name}")}
            good = good.assign(**{name:good[name].map(keys)})
        cur.fast_executemany = True
        passengers = raw.Passenger_Count.tolist()
        tolls = raw.Tolls_Amt.round(2).tolist()
        rows = [(batch,i,v,p,a.to_pydatetime(),b.to_pydatetime(),int(s),m,f,t,x,
                 int(pickups[i-1]),int(drops[i-1]),passengers[i-1],tolls[i-1])
                for i,v,p,a,b,s,m,f,t,x in good.itertuples(index=False,name=None)]
        cur.executemany("INSERT tlc_preview.FactTrip (BatchID,SourceRow,VendorKey,PaymentKey,"
                        "Pickup,Dropoff,SecondsElapsed,Miles,Fare,Tip,Total,PickupZoneKey,"
                        "DropoffZoneKey,Passengers,Tolls) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        if len(bad):
            cur.executemany("INSERT tlc_preview.Rejected VALUES (?,?,?)",
                            [(batch,i,r) for i,r in bad.itertuples(index=False,name=None)])
        n,amount = cur.execute("SELECT COUNT(*),SUM(Total) FROM tlc_preview.Trips").fetchone()
        rejected = cur.execute("SELECT COUNT(*) FROM tlc_preview.Rejected WHERE BatchID=?",batch).fetchval()
        if n != len(good) or n + rejected != len(raw) or round(good.Total.sum()*100) != int(amount*100):
            raise ValueError("Reconciliation failed")
        print(batch,n,amount,cur.execute("SELECT * FROM tlc_preview.Quality").fetchall())


if __name__ == "__main__":
    load()
