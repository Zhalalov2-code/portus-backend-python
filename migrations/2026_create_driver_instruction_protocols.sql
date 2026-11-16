-- =====================================================================
-- Протокол ознакомления с инструкциями (офис: галочки + подпись → PDF)
-- Заменяет пустую driver_instruction_signatures (если была).
-- =====================================================================

-- Убрать старую таблицу подписей-на-одну-инструкцию (пустая / не использовалась в API)
SET @sig_exists := (
    SELECT COUNT(*) FROM information_schema.TABLES
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'driver_instruction_signatures'
);
SET @sql := IF(
    @sig_exists > 0,
    'DROP TABLE driver_instruction_signatures',
    'SELECT ''skip: no driver_instruction_signatures'' AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

CREATE TABLE IF NOT EXISTS driver_instruction_protocols (
    id INT AUTO_INCREMENT PRIMARY KEY,
    id_fahrer INT NOT NULL,
    fahrer_name VARCHAR(100) NOT NULL,
    fahrer_lastname VARCHAR(100) NOT NULL,
    birth_date DATE NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'signed',
    protocol_pdf_path VARCHAR(500) NOT NULL,
    protocol_pdf_filename VARCHAR(255) NOT NULL,
    signature_image_path VARCHAR(500) NULL,
    created_by INT NULL,
    signed_at DATETIME NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_dip_fahrer
        FOREIGN KEY (id_fahrer) REFERENCES fahrer(id_fahrer) ON DELETE RESTRICT,
    CONSTRAINT fk_dip_created_by
        FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX idx_dip_fahrer ON driver_instruction_protocols (id_fahrer);
CREATE INDEX idx_dip_signed_at ON driver_instruction_protocols (signed_at);

CREATE TABLE IF NOT EXISTS driver_instruction_protocol_items (
    id INT AUTO_INCREMENT PRIMARY KEY,
    id_protocol INT NOT NULL,
    id_instruction INT NOT NULL,
    instruction_name VARCHAR(256) NOT NULL,
    version VARCHAR(20) NOT NULL,
    viewed TINYINT(1) NOT NULL DEFAULT 0,

    CONSTRAINT fk_dipi_protocol
        FOREIGN KEY (id_protocol) REFERENCES driver_instruction_protocols(id) ON DELETE CASCADE,
    CONSTRAINT fk_dipi_instruction
        FOREIGN KEY (id_instruction) REFERENCES driver_instructions(id) ON DELETE RESTRICT
);

CREATE INDEX idx_dipi_protocol ON driver_instruction_protocol_items (id_protocol);
CREATE INDEX idx_dipi_instruction ON driver_instruction_protocol_items (id_instruction);
