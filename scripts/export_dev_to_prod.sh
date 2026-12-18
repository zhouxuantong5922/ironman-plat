cd ~/ironman-platform
DUMP_FILE=$(ls -1t backups/ironman_dev_init_*.dump | head -n 1)

# 导入到生产 ironman_prod（剥离开发机 owner，归属给 ironman_app）
PGPASSWORD='3edc$RFV' pg_restore \
  -h 192.168.60.206 -p 15432 -U ironman_app -d ironman_prod \
  --clean --if-exists --no-owner --no-privileges --exit-on-error \
  "${DUMP_FILE}"

# 清理开发机遗留的 running/queued 运行态与过期限流冷却
PGPASSWORD='3edc$RFV' psql -h 192.168.60.206 -p 15432 -U ironman_app -d ironman_prod -v ON_ERROR_STOP=1 <<'SQL'
UPDATE sync_ys_watermarks SET status = 'partial', last_error = '首次导入生产：已复位运行态' WHERE status IN ('running', 'queued');
UPDATE sync_ys_backfill_jobs SET status = 'cancelled', finished_at = (clock_timestamp() AT TIME ZONE 'UTC') WHERE status IN ('running', 'queued');
UPDATE sync_ys_rate_limit SET next_allowed_at = (clock_timestamp() AT TIME ZONE 'UTC') WHERE id = 'global';
SELECT COUNT(*) AS prod_ys_records FROM sync_ys_records;
SQL
