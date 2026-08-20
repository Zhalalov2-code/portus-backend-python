-- =====================================================================
-- 1. Löschen hinterlässt eine Spur (weiches Löschen)
-- 2. Urlaubsanspruch je Jahr statt nur des heutigen Werts
-- =====================================================================

-- --- 1. Weiches Löschen ---------------------------------------------
-- Ein gestrichener Eintrag verschwindet aus der Anwendung, bleibt aber in
-- der Tabelle: wer wann was gelöscht hat, muss nachvollziehbar sein.
-- Wiederherstellen geht über: UPDATE vacations SET deleted_at = NULL,
-- deleted_by = NULL WHERE id = ...;
ALTER TABLE vacations
    ADD COLUMN IF NOT EXISTS deleted_at DATETIME NULL AFTER substitute_id;

ALTER TABLE vacations
    ADD COLUMN IF NOT EXISTS deleted_by INT NULL AFTER deleted_at;

ALTER TABLE vacations
    ADD INDEX idx_vacations_deleted (deleted_at);

ALTER TABLE vacations
    ADD CONSTRAINT fk_vacations_deleted_by
    FOREIGN KEY (deleted_by) REFERENCES users(id) ON DELETE SET NULL;

-- --- 2. Anspruch je Jahr --------------------------------------------
-- users.vacation_days_per_year kennt nur den heutigen Stand. Ohne diese
-- Tabelle würde eine Anpassung rückwirkend auch den Übertrag vergangener
-- Jahre neu berechnen. Fehlt ein Eintrag, gilt der Wert aus dem Profil.
CREATE TABLE IF NOT EXISTS vacation_entitlements (
    user_id INT NOT NULL,
    year INT NOT NULL,
    days_per_year INT NOT NULL,
    created_at DATETIME NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, year),
    CONSTRAINT fk_entitlement_user FOREIGN KEY (user_id)
        REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;
