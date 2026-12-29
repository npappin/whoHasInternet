#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyshp"]
# ///
"""Build data/geo/counties.json from Census cartographic boundary files.

The 2021 vintage is deliberate: it is the last one with Connecticut's eight
counties, which is what the FCC data uses. 2022+ has planning regions instead.

Uses the light 1:20M file, plus 1:5M shapes for the island territories that
the 1:20M file leaves out.
"""

import io
import json
import pathlib
import urllib.request
import zipfile

import shapefile

URL = "https://www2.census.gov/geo/tiger/GENZ2021/shp/cb_2021_us_county_{}.zip"
OUT = pathlib.Path(__file__).parents[1] / "data" / "geo" / "counties.json"


def rounded(coords, places):
    if isinstance(coords[0], (int, float)):
        return [round(c, places) for c in coords]
    return [rounded(c, places) for c in coords]


def features(resolution, places):
    raw = urllib.request.urlopen(URL.format(resolution)).read()
    archive = zipfile.ZipFile(io.BytesIO(raw))
    parts = {
        ext: io.BytesIO(archive.read(f"cb_2021_us_county_{resolution}.{ext}"))
        for ext in ("shp", "shx", "dbf")
    }
    with shapefile.Reader(**parts) as reader:
        for item in reader.iterShapeRecords():
            geometry = item.shape.__geo_interface__
            yield item.record["GEOID"], {
                "type": "Feature",
                "properties": {
                    "geoid": item.record["GEOID"],
                    "county": item.record["NAMELSAD"],
                    "state": item.record["STUSPS"],
                },
                "geometry": {
                    "type": geometry["type"],
                    "coordinates": rounded(geometry["coordinates"], places),
                },
            }


if __name__ == "__main__":
    counties = dict(features("5m", 4))
    counties.update(features("20m", 3))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    collection = {"type": "FeatureCollection", "features": list(counties.values())}
    OUT.write_text(json.dumps(collection, separators=(",", ":")))
    print(f"Wrote {len(counties)} counties to {OUT} ({OUT.stat().st_size / 1e6:.1f} MB)")
