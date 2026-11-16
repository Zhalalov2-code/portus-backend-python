-- =====================================================================
-- Несколько PDF / видео на одну инструкцию (driver_instruction_files)
-- =====================================================================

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

-- Backfill: legacy-колонки → дочерние строки (только если ещё нет файлов у инструкции)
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
