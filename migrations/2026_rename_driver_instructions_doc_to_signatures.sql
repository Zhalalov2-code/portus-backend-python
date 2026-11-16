-- =====================================================================
-- Rename: driver_instructions_doc → driver_instruction_signatures
-- (подписи инструкций; не путать с driver_instruction_files — медиа)
-- Идемпотентно: ничего не делает, если старой таблицы уже нет.
-- =====================================================================

SET @old_exists := (
    SELECT COUNT(*)
    FROM information_schema.TABLES
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'driver_instructions_doc'
);

SET @new_exists := (
    SELECT COUNT(*)
    FROM information_schema.TABLES
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'driver_instruction_signatures'
);

-- Переименовать только если старое имя есть, а новое ещё нет
SET @sql := IF(
    @old_exists > 0 AND @new_exists = 0,
    'RENAME TABLE driver_instructions_doc TO driver_instruction_signatures',
    'SELECT ''skip: table already renamed or missing'' AS info'
);

PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;
