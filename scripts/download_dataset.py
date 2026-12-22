"""Download the UCI Individual Household Electric Power Consumption dataset.

Source: https://archive.ics.uci.edu/dataset/235/individual+household+electric+power+consumption

Checks for existing file before downloading. Verifies the ZIP and extracts
household_power_consumption.txt to data/raw/.
"""
from pathlib import Path
import hashlib
import io
import sys
import time
import requests
import zipfile

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
RAW.mkdir(parents=True, exist_ok=True)

URL = "https://archive.ics.uci.edu/static/public/235/individual+household+electric+power+consumption.zip"
TARGET = RAW / "household_power_consumption.txt"

# Expected minimum file size (bytes) — real file is ~130 MB uncompressed.
MIN_SIZE_BYTES = 50_000_000


def download_with_retry(url: str, timeout: int = 180, retries: int = 3) -> bytes:
    for attempt in range(1, retries + 1):
        try:
            print(f"  Attempt {attempt}/{retries}: GET {url}")
            response = requests.get(url, timeout=timeout, stream=True)
            response.raise_for_status()
            chunks = []
            total = 0
            for chunk in response.iter_content(chunk_size=1 << 20):  # 1 MB
                chunks.append(chunk)
                total += len(chunk)
                print(f"\r  Downloaded {total / 1e6:.1f} MB...", end="", flush=True)
            print()
            return b"".join(chunks)
        except requests.RequestException as exc:
            print(f"\n  Download error: {exc}")
            if attempt < retries:
                time.sleep(5 * attempt)
    raise RuntimeError(f"Failed to download after {retries} attempts: {url}")


def main() -> None:
    if TARGET.exists() and TARGET.stat().st_size >= MIN_SIZE_BYTES:
        print(f"Dataset already present: {TARGET} ({TARGET.stat().st_size / 1e6:.1f} MB)")
        return

    print("Downloading UCI dataset (~20 MB ZIP / ~130 MB uncompressed)...")
    content = download_with_retry(URL)

    print("Extracting...")
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        matches = [
            n for n in zf.namelist()
            if n.lower().endswith("household_power_consumption.txt")
        ]
        if not matches:
            names = zf.namelist()
            raise RuntimeError(
                f"household_power_consumption.txt not found in ZIP. Contents: {names}"
            )
        with zf.open(matches[0]) as src, TARGET.open("wb") as dst:
            data = src.read()
            dst.write(data)

    size = TARGET.stat().st_size
    safe_path = str(TARGET).encode('ascii', 'backslashreplace').decode('ascii')
    print(f"Saved: {safe_path} ({size / 1e6:.1f} MB)")
    if size < MIN_SIZE_BYTES:
        print(
            f"WARNING: File size ({size:,} bytes) is smaller than expected "
            f"({MIN_SIZE_BYTES:,} bytes). The file may be incomplete.",
            file=sys.stderr,
        )
    else:
        print("Download complete and verified.")


if __name__ == "__main__":
    main()
