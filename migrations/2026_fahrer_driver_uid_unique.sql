-- =====================================================================
-- fahrer.driver_uid должен быть уникальным.
-- Идемпотентно: если уникальный индекс уже есть — ничего не делает.
-- Если найдены дубли — останавливается с ошибкой, чтобы их разобрали вручную.
-- NULL допускается (несколько NULL не считаются дублями).
-- =====================================================================

SET @uniq_exists := (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'fahrer'
      AND COLUMN_NAME = 'driver_uid'
      AND NON_UNIQUE = 0
);

SET @dup_count := (
    SELECT COUNT(*)
    FROM (
        SELECT driver_uid
        FROM fahrer
        WHERE driver_uid IS NOT NULL
        GROUP BY driver_uid
        HAVING COUNT(*) > 1
    ) d
);

-- Ошибка "Subquery returns more than 1 row" остановит выполнение, если есть дубли
SET @dup_guard := (
    SELECT IF(@uniq_exists > 0 OR @dup_count = 0, 1, (SELECT 1 UNION SELECT 2))
);

SET @sql := IF(
    @uniq_exists > 0,
    'SELECT ''skip: unique index on fahrer.driver_uid already exists'' AS info',
    'CREATE UNIQUE INDEX uq_fahrer_driver_uid ON fahrer (driver_uid)'
);

PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;
