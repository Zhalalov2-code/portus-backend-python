-- =====================================================================
-- Fahrerbekleidung: Bestand + Buchungen (Ausgabe an Fahrer / Rückgabe)
-- =====================================================================

CREATE TABLE IF NOT EXISTS clothing_items (
    id INT AUTO_INCREMENT PRIMARY KEY,
    clothing_type VARCHAR(32) NOT NULL,
    size VARCHAR(16) NOT NULL,
    name VARCHAR(255) NULL,
    name_key VARCHAR(255) NOT NULL DEFAULT '',
    sku VARCHAR(64) NULL,
    description TEXT NULL,
    min_quantity INT NULL,
    current_quantity INT NOT NULL DEFAULT 0,
    is_active TINYINT NOT NULL DEFAULT 1,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    created_by INT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    updated_by INT NULL,

    CONSTRAINT uq_clothing_items_type_size_name
        UNIQUE (clothing_type, size, name_key),
    CONSTRAINT fk_clothing_items_created_by
        FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL,
    CONSTRAINT fk_clothing_items_updated_by
        FOREIGN KEY (updated_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX idx_clothing_items_type ON clothing_items (clothing_type);
CREATE INDEX idx_clothing_items_size ON clothing_items (size);
CREATE INDEX idx_clothing_items_active ON clothing_items (is_active);

CREATE TABLE IF NOT EXISTS clothing_transactions (
    id INT AUTO_INCREMENT PRIMARY KEY,
    transaction_type VARCHAR(32) NOT NULL,
    item_id INT NOT NULL,
    fahrer_id INT NULL,
    quantity INT NOT NULL,
    quantity_before INT NOT NULL,
    quantity_after INT NOT NULL,
    user_id INT NULL,
    comment TEXT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    source VARCHAR(50) NOT NULL DEFAULT 'API',

    CONSTRAINT fk_clothing_tx_item
        FOREIGN KEY (item_id) REFERENCES clothing_items(id),
    CONSTRAINT fk_clothing_tx_fahrer
        FOREIGN KEY (fahrer_id) REFERENCES fahrer(id_fahrer) ON DELETE SET NULL,
    CONSTRAINT fk_clothing_tx_user
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX idx_clothing_tx_type ON clothing_transactions (transaction_type);
CREATE INDEX idx_clothing_tx_item ON clothing_transactions (item_id);
CREATE INDEX idx_clothing_tx_fahrer ON clothing_transactions (fahrer_id);
CREATE INDEX idx_clothing_tx_user ON clothing_transactions (user_id);
CREATE INDEX idx_clothing_tx_created ON clothing_transactions (created_at);
