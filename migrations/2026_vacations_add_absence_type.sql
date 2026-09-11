-- =====================================================================
-- Urlaubsverwaltung (Office) — absence_type Spalte hinzufügen
-- =====================================================================

ALTER TABLE vacations
    ADD COLUMN absence_type VARCHAR(30) NOT NULL DEFAULT 'urlaub' AFTER days_count;
