"""Refresh the first 100 unmodified PaySim rows from a public mirror."""

import csv
import json
from pathlib import Path
from urllib.request import urlopen

URL = ("https://datasets-server.huggingface.co/rows?"
       "dataset=LordNR%2FAMLGraphX-Paysim&config=default&split=train&offset=0&length=100")

if __name__ == "__main__":
    with urlopen(URL, timeout=60) as response:
        rows = [item["row"] for item in json.load(response)["rows"]]
    target = Path(__file__).resolve().parent.parent / "samples/paysim.csv"
    with target.open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Saved {len(rows)} PaySim rows to {target}")
