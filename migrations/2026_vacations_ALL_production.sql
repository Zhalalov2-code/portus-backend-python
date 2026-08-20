-- =====================================================================
-- Urlaubsverwaltung — vollständige Umstellung der Produktionsdatenbank
--
-- Läuft auf MySQL 8.0 und MariaDB. `ADD COLUMN IF NOT EXISTS` wird bewusst
-- NICHT verwendet: das kennt nur MariaDB. Stattdessen wird vor jedem Schritt
-- in information_schema nachgesehen — dadurch ist das Skript beliebig oft
-- wiederholbar und meldet beim zweiten Lauf keine Fehler.
--
-- Reihenfolge ist wichtig: der Datentyp von `days_count` muss vor der
-- Umrechnung stehen, der neue Status vor dem ersten Freigabeschritt.
--
-- DANACH unbedingt noch die Tagesumrechnung ausführen — bestehende Einträge
-- enthalten Kalendertage, nicht Arbeitstage:
--     docker exec portus1_fastapi_backend python migrations/recalc_vacation_days.py --apply
-- =====================================================================


-- ---------------------------------------------------------------------
-- 1. Arbeitstage statt Kalendertage, halbe Tage, Vertretung
-- ---------------------------------------------------------------------

-- Halbe Tage brauchen eine Nachkommastelle. Bestehende Ganzzahlen bleiben
-- erhalten. MODIFY ist von sich aus wiederholbar.
ALTER TABLE vacations
    MODIFY COLUMN days_count DECIMAL(5,1) NOT NULL DEFAULT 0.0;

-- Halber Tag am Anfang des Zeitraums
SET @n := (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'vacations' AND COLUMN_NAME = 'half_day_start');
SET @sql := IF(@n > 0, 'DO 0', 'ALTER TABLE vacations ADD COLUMN half_day_start TINYINT(1) NOT NULL DEFAULT 0 AFTER end_date');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

-- Halber Tag am Ende des Zeitraums
SET @n := (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'vacations' AND COLUMN_NAME = 'half_day_end');
SET @sql := IF(@n > 0, 'DO 0', 'ALTER TABLE vacations ADD COLUMN half_day_end TINYINT(1) NOT NULL DEFAULT 0 AFTER half_day_start');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

-- Vertretung während der Abwesenheit
SET @n := (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'vacations' AND COLUMN_NAME = 'substitute_id');
SET @sql := IF(@n > 0, 'DO 0', 'ALTER TABLE vacations ADD COLUMN substitute_id INT NULL AFTER approver_comment');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

-- Index für die Überschneidungsprüfung
SET @n := (SELECT COUNT(*) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'vacations' AND INDEX_NAME = 'idx_vacations_user_period');
SET @sql := IF(@n > 0, 'DO 0', 'ALTER TABLE vacations ADD INDEX idx_vacations_user_period (user_id, start_date, end_date)');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;


-- ---------------------------------------------------------------------
-- 2. Zweistufige Freigabe: Mitarbeiter -> Personal -> Leitung
-- ---------------------------------------------------------------------

-- Der Zwischenstatus muss in die Spalte passen.
ALTER TABLE vacations
    MODIFY COLUMN status
    ENUM('pending', 'hr_approved', 'approved', 'rejected', 'cancelled')
    NOT NULL DEFAULT 'pending';

-- Stufe 1: wer in der Personalabteilung vorgeprüft hat
SET @n := (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'vacations' AND COLUMN_NAME = 'hr_approver_id');
SET @sql := IF(@n > 0, 'DO 0', 'ALTER TABLE vacations ADD COLUMN hr_approver_id INT NULL AFTER reason');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

-- Stufe 1: wann
SET @n := (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'vacations' AND COLUMN_NAME = 'hr_approved_at');
SET @sql := IF(@n > 0, 'DO 0', 'ALTER TABLE vacations ADD COLUMN hr_approved_at DATETIME NULL AFTER hr_approver_id');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

-- Stufe 1: Vermerk (approver_comment gehört der zweiten Stufe)
SET @n := (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'vacations' AND COLUMN_NAME = 'hr_comment');
SET @sql := IF(@n > 0, 'DO 0', 'ALTER TABLE vacations ADD COLUMN hr_comment TEXT NULL AFTER hr_approved_at');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

-- Stufe 2: Zeitpunkt der endgültigen Freigabe
SET @n := (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'vacations' AND COLUMN_NAME = 'approved_at');
SET @sql := IF(@n > 0, 'DO 0', 'ALTER TABLE vacations ADD COLUMN approved_at DATETIME NULL AFTER approver_comment');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;


-- ---------------------------------------------------------------------
-- 3. Löschen hinterlässt eine Spur
--
-- Ein gestrichener Eintrag verschwindet aus der Anwendung, bleibt aber in
-- der Tabelle. Wiederherstellen:
--     UPDATE vacations SET deleted_at = NULL, deleted_by = NULL WHERE id = ...;
-- ---------------------------------------------------------------------

-- Zeitpunkt des Löschens
SET @n := (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'vacations' AND COLUMN_NAME = 'deleted_at');
SET @sql := IF(@n > 0, 'DO 0', 'ALTER TABLE vacations ADD COLUMN deleted_at DATETIME NULL AFTER substitute_id');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

-- Urheber des Löschens
SET @n := (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'vacations' AND COLUMN_NAME = 'deleted_by');
SET @sql := IF(@n > 0, 'DO 0', 'ALTER TABLE vacations ADD COLUMN deleted_by INT NULL AFTER deleted_at');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

-- Jede Abfrage filtert auf deleted_at IS NULL
SET @n := (SELECT COUNT(*) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'vacations' AND INDEX_NAME = 'idx_vacations_deleted');
SET @sql := IF(@n > 0, 'DO 0', 'ALTER TABLE vacations ADD INDEX idx_vacations_deleted (deleted_at)');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;


-- ---------------------------------------------------------------------
-- 4. Fremdschlüssel
-- ---------------------------------------------------------------------

-- Vertretung
SET @n := (SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'vacations' AND CONSTRAINT_NAME = 'fk_vacations_substitute');
SET @sql := IF(@n > 0, 'DO 0', 'ALTER TABLE vacations ADD CONSTRAINT fk_vacations_substitute FOREIGN KEY (substitute_id) REFERENCES users(id) ON DELETE SET NULL');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

-- Personalstufe
SET @n := (SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'vacations' AND CONSTRAINT_NAME = 'fk_vacations_hr_approver');
SET @sql := IF(@n > 0, 'DO 0', 'ALTER TABLE vacations ADD CONSTRAINT fk_vacations_hr_approver FOREIGN KEY (hr_approver_id) REFERENCES users(id) ON DELETE SET NULL');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

-- Urheber des Löschens
SET @n := (SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'vacations' AND CONSTRAINT_NAME = 'fk_vacations_deleted_by');
SET @sql := IF(@n > 0, 'DO 0', 'ALTER TABLE vacations ADD CONSTRAINT fk_vacations_deleted_by FOREIGN KEY (deleted_by) REFERENCES users(id) ON DELETE SET NULL');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;


-- Urlaubshistorie nicht mit dem Mitarbeiter löschen: RESTRICT statt CASCADE.
-- Zwei Schritte, weil ein Fremdschlüssel nicht direkt geändert werden kann.
SET @rule := (SELECT DELETE_RULE FROM information_schema.REFERENTIAL_CONSTRAINTS
               WHERE CONSTRAINT_SCHEMA = DATABASE()
                 AND TABLE_NAME = 'vacations'
                 AND CONSTRAINT_NAME = 'fk_vacations_user');
SET @sql := IF(@rule IS NULL OR @rule = 'RESTRICT',
    'DO 0',
    'ALTER TABLE vacations DROP FOREIGN KEY fk_vacations_user');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

SET @sql := IF(@rule = 'RESTRICT',
    'DO 0',
    'ALTER TABLE vacations ADD CONSTRAINT fk_vacations_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;


-- ---------------------------------------------------------------------
-- 5. Urlaubsanspruch je Jahr
--
-- users.vacation_days_per_year kennt nur den heutigen Stand. Ohne diese
-- Tabelle würde eine Anpassung rückwirkend auch den Übertrag vergangener
-- Jahre neu berechnen. Fehlt ein Eintrag, gilt der Wert aus dem Profil.
-- ---------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS vacation_entitlements (
    user_id INT NOT NULL,
    year INT NOT NULL,
    days_per_year INT NOT NULL,
    created_at DATETIME NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, year),
    CONSTRAINT fk_entitlement_user FOREIGN KEY (user_id)
        REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;


-- ---------------------------------------------------------------------
-- 6. Altbestand: die Freigabekette lückenlos machen
--
-- Bereits genehmigte Einträge stammen aus der Zeit vor der zweiten Stufe.
-- Die Freigabe gilt; Stufe 1 wird auf denselben Bearbeiter gesetzt, damit
-- der Verlauf im Detailfenster nicht abgerissen aussieht.
-- ---------------------------------------------------------------------

UPDATE vacations
   SET hr_approver_id = approver_id,
       hr_approved_at = COALESCE(hr_approved_at, updated_at, created_at),
       approved_at    = COALESCE(approved_at, updated_at, created_at)
 WHERE status = 'approved'
   AND hr_approver_id IS NULL;


-- ---------------------------------------------------------------------
-- 7. Kontrolle
-- ---------------------------------------------------------------------

-- Erwartet: days_count als decimal(5,1), status als ENUM mit fünf Werten und
-- die Spalten half_day_start, half_day_end, substitute_id, hr_approver_id,
-- hr_approved_at, hr_comment, approved_at, deleted_at, deleted_by.
--     SHOW COLUMNS FROM vacations;

-- Die Freigabestufen werden über den Abteilungsnamen erkannt. Es muss je eine
-- Abteilung mit "Personal" und mit "Leitende" im Namen geben, und in beiden
-- mindestens einen Mitarbeiter — sonst erreichen die Anträge niemanden:
--     SELECT d.name, COUNT(u.id) AS mitarbeiter
--       FROM departments d LEFT JOIN users u ON u.department_id = d.id
--      WHERE LOWER(d.name) LIKE '%personal%' OR LOWER(d.name) LIKE '%leitend%'
--      GROUP BY d.name;
