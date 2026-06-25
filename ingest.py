"""
CSV → Parquet 변환 스크립트
사용법: python3 ingest.py [날짜]
  날짜 없으면 오늘 날짜 기준으로 루트의 CSV를 탐색
  예) python3 ingest.py 2025-01-02
"""
import sys
import pandas as pd
from pathlib import Path
from datetime import date

ROOT = Path(__file__).parent
DATA = ROOT / "data"

SOURCES = {
    "channel":    DATA / "channel",
    "appsflyer":  DATA / "appsflyer",
}


def ingest(target_date: str):
    for source, out_dir in SOURCES.items():
        out_dir.mkdir(parents=True, exist_ok=True)
        csv_path = ROOT / f"{target_date}_{source}.csv"
        parquet_path = out_dir / f"{target_date}_{source}.parquet"

        if not csv_path.exists():
            print(f"[SKIP] {csv_path.name} 없음")
            continue

        if parquet_path.exists():
            print(f"[SKIP] {parquet_path.name} 이미 존재")
            continue

        df = pd.read_csv(csv_path)
        df["일"] = pd.to_datetime(df["일"])
        df.to_parquet(parquet_path, index=False)
        print(f"[OK]   {csv_path.name} → {parquet_path.relative_to(ROOT)} ({len(df)} rows)")


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else str(date.today())
    ingest(target)
