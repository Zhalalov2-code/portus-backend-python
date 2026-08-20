-- =====================================================================
-- Urlaubshistorie beim Löschen eines Mitarbeiters erhalten
--
-- Bisher stand fk_vacations_user auf ON DELETE CASCADE: mit dem Mitarbeiter
-- verschwanden seine sämtlichen Abwesenheiten. Für Kadrendaten gelten
-- Aufbewahrungsfristen, deshalb blockiert der Fremdschlüssel das Löschen
-- jetzt. Die API meldet das mit einer verständlichen Fehlermeldung (409),
-- statt einen Datenbankfehler durchzureichen.
-- =====================================================================

ALTER TABLE vacations
    DROP FOREIGN KEY fk_vacations_user;

ALTER TABLE vacations
    ADD CONSTRAINT fk_vacations_user
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT;
