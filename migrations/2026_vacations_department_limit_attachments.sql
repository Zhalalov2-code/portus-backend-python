-- =====================================================================
-- Department limit + AU attachments + entitlement carryover overrides
--
-- MySQL/MariaDB: `ADD COLUMN IF NOT EXISTS` is NOT used (MySQL 8.0 rejects it).
-- Columns are added only when missing via information_schema checks.
-- Safe to re-run.
-- =====================================================================

-- departments.max_concurrent_absences (NULL = default 3)
SET @n := (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'departments' AND COLUMN_NAME = 'max_concurrent_absences');
SET @sql := IF(@n > 0, 'DO 0', 'ALTER TABLE departments ADD COLUMN max_concurrent_absences INT NULL COMMENT ''Max simultaneous non-sick absences per calendar day; NULL = default 3''');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

-- vacations.attachment_path
SET @n := (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'vacations' AND COLUMN_NAME = 'attachment_path');
SET @sql := IF(@n > 0, 'DO 0', 'ALTER TABLE vacations ADD COLUMN attachment_path VARCHAR(255) NULL AFTER substitute_id');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

-- vacations.attachment_filename
SET @n := (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'vacations' AND COLUMN_NAME = 'attachment_filename');
SET @sql := IF(@n > 0, 'DO 0', 'ALTER TABLE vacations ADD COLUMN attachment_filename VARCHAR(255) NULL AFTER attachment_path');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

-- vacation_entitlements.carryover_days
SET @n := (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'vacation_entitlements' AND COLUMN_NAME = 'carryover_days');
SET @sql := IF(@n > 0, 'DO 0', 'ALTER TABLE vacation_entitlements ADD COLUMN carryover_days DECIMAL(5,1) NULL COMMENT ''HR override; NULL = compute from previous year''');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

-- vacation_entitlements.carryover_deadline
SET @n := (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'vacation_entitlements' AND COLUMN_NAME = 'carryover_deadline');
SET @sql := IF(@n > 0, 'DO 0', 'ALTER TABLE vacation_entitlements ADD COLUMN carryover_deadline DATE NULL COMMENT ''HR override; NULL = 31.03''');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;
