-- =====================================================================
-- Rename: fahrer.driver_code (или driver_id) -> fahrer.driver_uid
-- Теперь водитель входит по 6-символьному driver_uid.
-- Идемпотентно: ничего не делает, если колонка уже driver_uid.
-- Индекс unique по колонке в MySQL сохраняется при переименовании.
-- =====================================================================

SET @uid_exists := (
    SELECT COUNT(*)
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'fahrer'
      AND COLUMN_NAME = 'driver_uid'
);

SET @id_exists := (
    SELECT COUNT(*)
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'fahrer'
      AND COLUMN_NAME = 'driver_id'
);

SET @code_exists := (
    SELECT COUNT(*)
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'fahrer'
      AND COLUMN_NAME = 'driver_code'
);

SET @sql := CASE
    WHEN @uid_exists > 0 THEN 'SELECT ''skip: column driver_uid already exists'' AS info'
    WHEN @code_exists > 0 THEN 'ALTER TABLE fahrer RENAME COLUMN driver_code TO driver_uid'
    WHEN @id_exists > 0 THEN 'ALTER TABLE fahrer RENAME COLUMN driver_id TO driver_uid'
    ELSE 'SELECT ''skip: column driver_code/driver_id missing'' AS info'
END;

PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;
