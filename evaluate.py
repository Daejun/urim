"""2차 PG사 경영지도기준 평가.

DB(PostgreSQL/MySQL)에서 query.sql 결과를 읽어
지표 4종을 계산하고 등급(NORMAL/WATCH/EXIT/CRITICAL)을 산출,
pg_evaluation_YYYYMMDD.csv 로 저장한다.

사용:
    DB_URL=postgresql://user:pw@host:5432/db python evaluate.py
    DB_URL=mysql+pymysql://user:pw@host:3306/db python evaluate.py
"""
from __future__ import annotations

import csv
import os
import sys
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

import yaml
from sqlalchemy import create_engine, text

ROOT = Path(__file__).parent
QUERY_PATH = ROOT / "query.sql"
THRESHOLDS_PATH = ROOT / "thresholds.yaml"

EXPECTED_COLUMNS = [
    "pg_id", "pg_name", "report_date",
    "equity", "total_assets",
    "current_assets", "current_liabilities",
    "net_income", "outstanding_balance",
]


@dataclass
class Thresholds:
    capital_adequacy_ratio: float
    liquidity_ratio: float
    capital_to_outstanding_ratio: float
    roa: float
    critical_capital_adequacy_ratio: float

    @classmethod
    def load(cls, path: Path) -> "Thresholds":
        cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
        t = cfg["thresholds"]
        return cls(
            capital_adequacy_ratio=float(t["capital_adequacy_ratio"]),
            liquidity_ratio=float(t["liquidity_ratio"]),
            capital_to_outstanding_ratio=float(t["capital_to_outstanding_ratio"]),
            roa=float(t["roa"]),
            critical_capital_adequacy_ratio=float(cfg["critical"]["capital_adequacy_ratio"]),
        )


def _ratio(num, denom) -> float | None:
    if num is None or denom is None:
        return None
    d = Decimal(str(denom))
    if d == 0:
        return None
    return float(Decimal(str(num)) / d * 100)


def evaluate_row(row: dict, th: Thresholds) -> dict:
    car = _ratio(row["equity"], row["total_assets"])
    lr = _ratio(row["current_assets"], row["current_liabilities"])
    # 미상환잔액이 0이면 PG 영업 데이터 없음 → 해당 지표 제외
    cor = _ratio(row["equity"], row["outstanding_balance"]) if row["outstanding_balance"] else None
    roa = _ratio(row["net_income"], row["total_assets"])

    fails: list[str] = []
    if car is None or car < th.capital_adequacy_ratio:
        fails.append("capital_adequacy_ratio")
    if lr is None or lr < th.liquidity_ratio:
        fails.append("liquidity_ratio")
    if cor is not None and cor < th.capital_to_outstanding_ratio:
        fails.append("capital_to_outstanding_ratio")
    if roa is None or roa < th.roa:
        fails.append("roa")

    if car is not None and car < th.critical_capital_adequacy_ratio:
        grade = "CRITICAL"
    elif len(fails) == 0:
        grade = "NORMAL"
    elif len(fails) == 1:
        grade = "WATCH"
    else:
        grade = "EXIT"

    return {
        "pg_id": row["pg_id"],
        "pg_name": row["pg_name"],
        "report_date": row["report_date"],
        "capital_adequacy_ratio": car,
        "liquidity_ratio": lr,
        "capital_to_outstanding_ratio": cor,
        "roa": roa,
        "failed_metrics": ",".join(fails),
        "grade": grade,
    }


def fetch_rows(db_url: str) -> list[dict]:
    engine = create_engine(db_url)
    sql = QUERY_PATH.read_text(encoding="utf-8")
    with engine.connect() as conn:
        result = conn.execute(text(sql))
        rows = [dict(zip(result.keys(), r)) for r in result.fetchall()]
    missing = [c for c in EXPECTED_COLUMNS if rows and c not in rows[0]]
    if missing:
        raise RuntimeError(f"query.sql 결과에 누락된 컬럼: {missing}")
    return rows


def write_csv(results: list[dict], out_path: Path) -> None:
    fieldnames = [
        "pg_id", "pg_name", "report_date",
        "capital_adequacy_ratio", "liquidity_ratio",
        "capital_to_outstanding_ratio", "roa",
        "failed_metrics", "grade",
    ]
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)


def main() -> int:
    db_url = os.environ.get("DB_URL")
    if not db_url:
        print("환경변수 DB_URL 이 필요합니다.", file=sys.stderr)
        return 2

    th = Thresholds.load(THRESHOLDS_PATH)
    rows = fetch_rows(db_url)
    results = [evaluate_row(r, th) for r in rows]

    out_path = ROOT / f"pg_evaluation_{date.today():%Y%m%d}.csv"
    write_csv(results, out_path)

    counts: dict[str, int] = {}
    for r in results:
        counts[r["grade"]] = counts.get(r["grade"], 0) + 1
    print(f"평가 완료: {len(results)}개 PG사 → {out_path.name}")
    for g in ("NORMAL", "WATCH", "EXIT", "CRITICAL"):
        print(f"  {g:8s}: {counts.get(g, 0)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
