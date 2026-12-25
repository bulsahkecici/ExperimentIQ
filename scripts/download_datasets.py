"""Download public experiment datasets. Raw files are gitignored.

Without arguments every dataset is fetched (Criteo alone is about 311 MB). Pass
names to fetch only some: ``download_datasets.py hillstrom cookie_cats``.
"""

from __future__ import annotations

import argparse
import json
import urllib.request
from pathlib import Path

RAW = Path("data/raw")
LOG = Path("reports/dataset_download_log.json")

SOURCES = {
    "hillstrom": {
        "url": "http://www.minethatdata.com/Kevin_Hillstrom_MineThatData_E-MailAnalytics_DataMiningChallenge_2008.03.20.csv",
        "filename": "hillstrom.csv",
    },
    "cookie_cats": {
        "url": "https://raw.githubusercontent.com/ryanschaub/Mobile-Games-A-B-Testing-with-Cookie-Cats/master/cookie_cats.csv",
        "filename": "cookie_cats.csv",
    },
    "upworthy": {
        "url": "https://osf.io/download/3vqmp/",
        "filename": "upworthy_exploratory_packages.csv",
    },
    "online_retail": {
        "url": "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip",
        "filename": "online_retail_II.zip",
    },
    "asos": {
        "url": "https://osf.io/62t7f/download",
        "filename": "asos_digital_experiments_dataset.parquet",
    },
    "criteo_hf_mirror": {
        "url": "https://huggingface.co/datasets/criteo/criteo-uplift/resolve/main/criteo-research-uplift-v2.1.csv.gz",
        "filename": "criteo-research-uplift-v2.1.csv.gz",
    },
}


def download(name: str) -> dict:
    spec = SOURCES[name]
    dest = RAW / spec["filename"]
    try:
        urllib.request.urlretrieve(spec["url"], dest)
        return {
            "name": name,
            "status": "downloaded",
            "path": str(dest),
            "bytes": dest.stat().st_size,
        }
    except Exception as exc:  # noqa: BLE001
        return {"name": name, "status": "failed", "error": str(exc), "url": spec["url"]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Download public experiment datasets")
    parser.add_argument("names", nargs="*", metavar="name", help=f"any of: {', '.join(SOURCES)}")
    names = parser.parse_args().names or list(SOURCES)
    unknown = sorted(set(names) - set(SOURCES))
    if unknown:
        parser.error(f"unknown datasets {unknown}; choose from {list(SOURCES)}")

    RAW.mkdir(parents=True, exist_ok=True)
    Path("data/processed").mkdir(parents=True, exist_ok=True)
    results = [download(name) for name in names]
    # Keep the entries of datasets that were not requested this time.
    logged = {entry["name"]: entry for entry in json.loads(LOG.read_text())} if LOG.exists() else {}
    logged.update({entry["name"]: entry for entry in results})
    LOG.write_text(json.dumps([logged[n] for n in SOURCES if n in logged], indent=2) + "\n")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
