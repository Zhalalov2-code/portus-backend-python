-- =====================================================================
-- Urlaubsverwaltung: zweistufige Freigabe
--
--   Mitarbeiter  ->  Personalabteilung  ->  Leitung
--     pending          hr_approved           approved
--
-- Krankheit und sonstige Abwesenheiten überspringen die zweite Stufe:
-- sie werden von der Personalabteilung nur erfasst, nicht genehmigt.
-- =====================================================================

-- Der neue Zwischenstatus muss in die Spalte passen. Ist `status` bei Ihnen
-- bereits VARCHAR statt ENUM, kann diese Anweisung entfallen.
ALTER TABLE vacations
    MODIFY COLUMN status
    ENUM('pending', 'hr_approved', 'approved', 'rejected', 'cancelled')
    NOT NULL DEFAULT 'pending';

-- Stufe 1: wer in der Personalabteilung vorgeprüft hat, wann und mit welchem
-- Vermerk. Bisher gab es nur ein Genehmiger-Feld, das die zweite Stufe
-- überschrieben hätte.
ALTER TABLE vacations
    ADD COLUMN IF NOT EXISTS hr_approver_id INT NULL AFTER reason;

ALTER TABLE vacations
    ADD COLUMN IF NOT EXISTS hr_approved_at DATETIME NULL AFTER hr_approver_id;

ALTER TABLE vacations
    ADD COLUMN IF NOT EXISTS hr_comment TEXT NULL AFTER hr_approved_at;

-- Stufe 2: Zeitpunkt der endgültigen Freigabe (approver_id existiert bereits).
ALTER TABLE vacations
    ADD COLUMN IF NOT EXISTS approved_at DATETIME NULL AFTER approver_comment;

ALTER TABLE vacations
    ADD CONSTRAINT fk_vacations_hr_approver
    FOREIGN KEY (hr_approver_id) REFERENCES users(id) ON DELETE SET NULL;

-- Bereits genehmigte Altbestände: die Freigabe gilt, Stufe 1 wird auf denselben
-- Bearbeiter gesetzt, damit die Kette lückenlos nachvollziehbar bleibt.
UPDATE vacations
   SET hr_approver_id = approver_id,
       hr_approved_at = COALESCE(hr_approved_at, updated_at, created_at),
       approved_at    = COALESCE(approved_at, updated_at, created_at)
 WHERE status = 'approved'
   AND hr_approver_id IS NULL;

-- Die Abteilung der Leitung muss "Leitende" im Namen tragen, damit sie als
-- zweite Freigabestufe erkannt wird (analog zu "Personal"):
--   SELECT id, name FROM departments;
