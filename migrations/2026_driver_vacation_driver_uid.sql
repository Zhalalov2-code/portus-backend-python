-- =====================================================================
-- driver_vacation.driver_uid
-- Колонка могла быть добавлена вручную — скрипт идемпотентный:
-- добавляет её, если нет, создаёт индекс и заполняет старые строки
-- значением из fahrer.driver_uid.
-- =====================================================================

SET @col_exists := (
    SELECT COUNT(*)
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'driver_vacation'
      AND COLUMN_NAME = 'driver_uid'
);

SET @sql := IF(
    @col_exists > 0,
    'SELECT ''skip: column driver_uid already exists'' AS info',
    'ALTER TABLE driver_vacation ADD COLUMN driver_uid VARCHAR(20) NULL AFTER id_fahrer'
);

PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @idx_exists := (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'driver_vacation'
      AND INDEX_NAME = 'idx_driver_vacation_driver_uid'
);

SET @sql := IF(
    @idx_exists > 0,
    'SELECT ''skip: index already exists'' AS info',
    'CREATE INDEX idx_driver_vacation_driver_uid ON driver_vacation (driver_uid)'
);

PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

-- Заполнить пропущенные значения у старых заявок
UPDATE driver_vacation dv
JOIN fahrer f ON f.id_fahrer = dv.id_fahrer
SET dv.driver_uid = f.driver_uid
WHERE dv.driver_uid IS NULL;
