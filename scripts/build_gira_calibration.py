"""
build_gira_calibration.py - Extracts a minimal 1-line-per-station JSON
(`data/gira_lisbon_calibration.json`) from `estacoes-gira-1-trimestre-2023.xlsx`:
station identifier, coordinates, dock capacity (`docks`), and start-of-day
occupancy percentage (07:00 local time).
"""

from collections import defaultdict
from datetime import datetime
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from constants import GIRA_DATASET_PATH, GIRA_XLSX_PATH

LISBON_TZ = ZoneInfo("Europe/Lisbon")


def main():
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    seen = set()
    stations = {}
    morning_acc = defaultdict(lambda: [0, 0])  # [bikes, docks] at 07:00 local time
    all_acc = defaultdict(lambda: [0, 0])      # fallback if no 07:00 readings exist

    with zipfile.ZipFile(GIRA_XLSX_PATH, "r") as z:
        shared = [
            "".join(t.text or "" for t in el.iter(ns + "t"))
            for _, el in ET.iterparse(z.open("xl/sharedStrings.xml"), events=("end",))
            if el.tag == ns + "si"
        ]

        row_vals = {}
        for _, el in ET.iterparse(z.open("xl/worksheets/sheet1.xml"), events=("end",)):
            if el.tag == ns + "c":
                v = el.find(ns + "v")
                if v is not None and v.text is not None:
                    col = el.attrib.get("r", "")[0]
                    row_vals[col] = shared[int(v.text)] if el.attrib.get("t") == "s" else v.text
                el.clear()
            elif el.tag == ns + "row":
                name = row_vals.get("A")
                ts = row_vals.get("E")
                est = row_vals.get("F")
                if name and name != "desigcomercial" and est == "active" and ts and (name, ts) not in seen:
                    seen.add((name, ts))
                    try:
                        bikes = int(float(row_vals.get("B", "")))
                        docks = int(float(row_vals.get("C", "")))
                        if docks > 0 and 0 <= bikes <= docks:
                            if name not in stations:
                                lon, lat = json.loads(row_vals["D"])["coordinates"]
                                code = name.split("-")[0].strip() if "-" in name else name
                                stations[name] = {
                                    "code": code,
                                    "name": name,
                                    "lat": round(float(lat), 6),
                                    "lon": round(float(lon), 6),
                                    "docks": docks,
                                }
                            elif docks > stations[name]["docks"]:
                                stations[name]["docks"] = docks

                            hr = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(LISBON_TZ).hour
                            all_acc[name][0] += bikes
                            all_acc[name][1] += docks
                            if hr == 7:
                                morning_acc[name][0] += bikes
                                morning_acc[name][1] += docks
                    except (TypeError, ValueError, KeyError, json.JSONDecodeError):
                        pass
                row_vals.clear()
                el.clear()

    rows = []
    for name, st in stations.items():
        sb, sd = morning_acc[name]
        if sd == 0:
            sb, sd = all_acc[name]
        st["start_occupancy_pct"] = round(sb / sd * 100.0, 1) if sd > 0 else 0.0
        rows.append(st)

    rows.sort(key=lambda r: (0, int(r["code"])) if r["code"].isdigit() else (1, r["code"]))

    GIRA_DATASET_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(GIRA_DATASET_PATH, "w", encoding="utf-8") as f:
        f.write("[\n")
        for i, item in enumerate(rows):
            comma = "," if i < len(rows) - 1 else ""
            f.write("  " + json.dumps(item, ensure_ascii=False) + comma + "\n")
        f.write("]\n")

    print(f"Generated {GIRA_DATASET_PATH} with {len(rows)} stations ({GIRA_DATASET_PATH.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
