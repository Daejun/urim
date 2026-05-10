-- 2차 PG사 경영지도기준 평가용 데이터 추출
-- PostgreSQL / MySQL 공통 (윈도우 함수 사용)
--
-- 가정 스키마
--   secondary_pg(pg_id, pg_name, status)
--   financial_reports(pg_id, report_date, equity, total_assets,
--                     current_assets, current_liabilities, net_income)
--   settlements(pg_id, status, amount)   -- status='PENDING' = 미정산
--
-- 결과 컬럼은 evaluate.py 의 EXPECTED_COLUMNS 와 정확히 일치해야 한다.

WITH latest_report AS (
    SELECT
        fr.pg_id,
        fr.report_date,
        fr.equity,
        fr.total_assets,
        fr.current_assets,
        fr.current_liabilities,
        fr.net_income,
        ROW_NUMBER() OVER (PARTITION BY fr.pg_id ORDER BY fr.report_date DESC) AS rn
    FROM financial_reports fr
),
outstanding AS (
    SELECT pg_id, COALESCE(SUM(amount), 0) AS outstanding_balance
    FROM settlements
    WHERE status = 'PENDING'
    GROUP BY pg_id
)
SELECT
    pg.pg_id,
    pg.pg_name,
    lr.report_date,
    lr.equity,
    lr.total_assets,
    lr.current_assets,
    lr.current_liabilities,
    lr.net_income,
    COALESCE(o.outstanding_balance, 0) AS outstanding_balance
FROM secondary_pg pg
LEFT JOIN latest_report lr ON lr.pg_id = pg.pg_id AND lr.rn = 1
LEFT JOIN outstanding   o  ON o.pg_id  = pg.pg_id
WHERE pg.status = 'ACTIVE'
ORDER BY pg.pg_id;
