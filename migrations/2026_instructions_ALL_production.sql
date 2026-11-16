-- =====================================================================
-- Portus: все таблицы инструкций (для чистого прода без этих таблиц)
-- MySQL / MariaDB — выполнить целиком один раз.
-- Зависит от существующих: fahrer(id_fahrer), users(id)
-- =====================================================================

-- 1) Основная таблица инструкций
CREATE TABLE IF NOT EXISTS driver_instructions (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name_instruction VARCHAR(256) NOT NULL,
    pdf_path VARCHAR(500) NOT NULL,
    pdf_filename VARCHAR(255) NOT NULL,
    video_path VARCHAR(500) NULL,
    video_filename VARCHAR(255) NULL,
    version VARCHAR(20) NOT NULL,
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    update_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

-- 2) Несколько PDF / видео на одну инструкцию
CREATE TABLE IF NOT EXISTS driver_instruction_files (
    id INT AUTO_INCREMENT PRIMARY KEY,
    id_instruction INT NOT NULL,
    kind VARCHAR(16) NOT NULL,
    file_path VARCHAR(500) NOT NULL,
    filename VARCHAR(255) NOT NULL,
    sort_order INT NOT NULL DEFAULT 0,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_dif_instruction
        FOREIGN KEY (id_instruction) REFERENCES driver_instructions(id) ON DELETE CASCADE
);

CREATE INDEX idx_dif_instruction ON driver_instruction_files (id_instruction);
CREATE INDEX idx_dif_kind ON driver_instruction_files (kind);

-- Backfill из legacy-колонок (безопасно на пустой БД — ничего не вставит)
INSERT INTO driver_instruction_files (id_instruction, kind, file_path, filename, sort_order)
SELECT di.id, 'pdf', di.pdf_path, di.pdf_filename, 0
FROM driver_instructions di
WHERE di.pdf_path IS NOT NULL
  AND di.pdf_path != ''
  AND NOT EXISTS (
      SELECT 1 FROM driver_instruction_files f
      WHERE f.id_instruction = di.id AND f.kind = 'pdf'
  );

INSERT INTO driver_instruction_files (id_instruction, kind, file_path, filename, sort_order)
SELECT di.id, 'video', di.video_path, COALESCE(di.video_filename, 'video.mp4'), 0
FROM driver_instructions di
WHERE di.video_path IS NOT NULL
  AND di.video_path != ''
  AND NOT EXISTS (
      SELECT 1 FROM driver_instruction_files f
      WHERE f.id_instruction = di.id AND f.kind = 'video'
  );

-- 3) Офисный протокол ознакомления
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
