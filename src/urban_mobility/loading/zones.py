"""Map 2009 GPS points to TLC polygons. Key 0 means no polygon matched."""
from io import BytesIO
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

import numpy as np
import pandas as pd
from pyproj import CRS, Transformer
import shapefile
import shapely
from shapely.geometry import shape


def locate(raw, folder: Path):
    folder.mkdir(exist_ok=True, parents=True)

    def fetch(name):
        path = folder / name
        if not path.exists():
            with urlopen("https://d37ci6vzurychx.cloudfront.net/misc/" + name, timeout=45) as response:
                payload = response.read()
            path.write_bytes(payload)
        return path

    lookup = pd.read_csv(fetch("taxi_zone_lookup.csv"), keep_default_na=False)
    zones = [(0, "Unmatched", "Unmatched", "Unknown")]
    zones.extend(lookup.itertuples(index=False, name=None))
    with ZipFile(fetch("taxi_zones.zip")) as archive:
        def read(ext):
            return archive.read("taxi_zones/taxi_zones." + ext)
        transform = Transformer.from_crs(4326, CRS.from_wkt(read("prj").decode()), always_xy=True)
        with shapefile.Reader(shp=BytesIO(read("shp")), dbf=BytesIO(read("dbf")),
                              shx=BytesIO(read("shx"))) as reader:
            pairs = [(int(rec.record["LocationID"]), shape(rec.shape.__geo_interface__))
                     for rec in reader.iterShapeRecords()]
    ids, polygons = zip(*pairs)
    if not set(ids).issubset(set(lookup.LocationID)):
        raise ValueError("Zone lookup does not cover polygon IDs")
    tree = shapely.STRtree(shapely.make_valid(polygons))

    def match(lon, lat):
        valid = lon.between(-75,-72) & lat.between(39,42)
        x,y = transform.transform(lon[valid].to_numpy(), lat[valid].to_numpy())
        points, areas = tree.query(shapely.points(x,y), predicate="within")
        result = np.zeros(len(raw), dtype=int)
        result[np.flatnonzero(valid)[points]] = np.asarray(ids)[areas]
        if not result.any():
            raise ValueError("No GPS points matched the polygons")
        return result

    return zones, match(raw.Start_Lon, raw.Start_Lat), match(raw.End_Lon, raw.End_Lat)
