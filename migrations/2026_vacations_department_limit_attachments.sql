-- Department concurrent-absence cap + AU attachments + entitlement carryover overrides.

ALTER TABLE departments
    ADD COLUMN IF NOT EXISTS max_concurrent_absences INT NULL
    COMMENT 'Max simultaneous non-sick absences per calendar day; NULL = default 3';

ALTER TABLE vacations
    ADD COLUMN IF NOT EXISTS attachment_path VARCHAR(255) NULL AFTER substitute_id;

ALTER TABLE vacations
    ADD COLUMN IF NOT EXISTS attachment_filename VARCHAR(255) NULL AFTER attachment_path;

ALTER TABLE vacation_entitlements
    ADD COLUMN IF NOT EXISTS carryover_days DECIMAL(5,1) NULL
    COMMENT 'HR override; NULL = compute from previous year';

ALTER TABLE vacation_entitlements
    ADD COLUMN IF NOT EXISTS carryover_deadline DATE NULL
    COMMENT 'HR override; NULL = 31.03 of
