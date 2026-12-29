"""Download AESO's published wind files. They need no key and are not stored in this repo."""
import sys, urllib.request
from pathlib import Path
FILES = {
    "archive": [f"https://aeso.ca/download/listedfiles/Wind_Data_{y}.csv"
                for y in ("2022", "2023", "2024", "2025-v5", "2026")],
    "curtailment": [f"https://aeso.ca/assets/Uploads/data-requests/{f}.csv" for f in (
        "Constrained-MW-by-Planning-Area-and-Fuel-Type",
        "Hourly_Metered_Volumes_and_Pool_Price_and_AIL_2020-Jul2025")],
    "dayahead": ["https://aeso.ca/assets/WIND_GEN_MAR_2023-MAR_2025-Day-ahead.csv"],
}
def main(root):
    for sub, urls in FILES.items():
        folder = Path(root) / sub
        folder.mkdir(parents=True, exist_ok=True)
        for url in urls:
            req = urllib.request.Request(url, headers={"User-Agent": "wind-shortfall-at-risk"})
            with urllib.request.urlopen(req, timeout=60) as r:
                (folder / url.rsplit("/", 1)[1]).write_bytes(r.read())
            print("saved", url.rsplit("/", 1)[1])
if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data")
