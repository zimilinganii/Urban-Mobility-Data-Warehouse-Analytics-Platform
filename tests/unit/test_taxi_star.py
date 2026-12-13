from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[2] / "powerbi"


def test_star_relationships_and_visual_fields():
    model = json.loads((ROOT / "TaxiStar.SemanticModel/model.bim").read_text())["model"]
    fields = {t["name"]: {f["name"] for f in t["columns"] + t.get("measures", [])}
              for t in model["tables"]}
    assert len(model["relationships"]) == 8
    for r in model["relationships"]:
        assert r["isActive"] and r["fromTable"] == "FactTrip"
        assert r["fromColumn"] in fields["FactTrip"]
        assert r["toColumn"] in fields[r["toTable"]]
        assert (r["fromCardinality"], r["toCardinality"]) == ("many", "one")
    report = json.loads((ROOT / "TaxiStar.Report/report.json").read_text())
    assert len(report["sections"]) == 5
    assert "themeCollection" in json.loads(report["config"])
    for page in report["sections"]:
        for visual in page["visualContainers"]:
            config = json.loads(visual["config"])["singleVisual"]
            for item in config.get("prototypeQuery", {}).get("Select", []):
                table, name = item["Name"].split(".", 1)
                assert name in fields[table]
