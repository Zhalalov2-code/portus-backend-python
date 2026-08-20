-- =====================================================================
-- Urlaubsverwaltung: Arbeitstage statt Kalendertage, halbe Tage,
-- Vertretung.
--
-- Bisher zählte days_count Kalendertage — ein Urlaub von Montag bis
-- Sonntag verbrauchte 7 statt 5 Tage. Ab jetzt stehen dort Arbeitstage
-- (Mo–Fr ohne gesetzliche Feiertage Hamburgs), halbe Tage inklusive.
--
-- Reihenfolge:
--   1. dieses Skript einspielen
--   2. python migrations/recalc_vacation_days.py --apply
--      (rechnet die vorhandenen Einträge um)
-- =====================================================================

-- Halbe Tage brauchen eine Nachkommastelle.
ALTER TABLE vacations
    MODIFY COLUMN days_count DECIMAL(5,1) NOT NULL DEFAULT 0.0;
    
-- Halber Tag am Anfang bzw. am Ende des Zeitraums.
ALTER TABLE vacations
    ADD COLUMN IF NOT EXISTS half_day_start TINYINT(1) NOT NULL DEFAULT 0 AFTER end_date;

ALTER TABLE vacations
    ADD COLUMN IF NOT EXISTS half_day_end TINYINT(1) NOT NULL DEFAULT 0 AFTER half_day_start;

-- Vertretung während der Abwesenheit.
ALTER TABLE vacations
    ADD COLUMN IF NOT EXISTS substitute_id INT NULL AFTER approver_comment;

ALTER TABLE vacations
    ADD CONSTRAINT fk_vacations_substitute
    FOREIGN KEY (substitute_id) REFERENCES users(id) ON DELETE SET NULL;

-- Überschneidungen werden bei jedem Anlegen geprüft; der Index hält das billig.
ALTER TABLE vacations
    ADD INDEX idx_vacations_user_period (user_id, start_date, end_date);
