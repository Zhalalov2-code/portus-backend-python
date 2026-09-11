-- =====================================================================
-- Urlaubsverwaltung (Office) — drop legacy `type` column
-- The system now uses `absence_type` exclusively (same as driver_vacation)
-- =====================================================================

ALTER TABLE vacations
    DROP COLUMN type;
