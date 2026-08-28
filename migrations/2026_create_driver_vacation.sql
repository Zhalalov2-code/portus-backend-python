-- =====================================================================
-- Создание таблицы driver_vacation
-- =====================================================================

CREATE TABLE IF NOT EXISTS driver_vacation (
    id INT AUTO_INCREMENT PRIMARY KEY,
    id_fahrer INT NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    count_day_vacation INT NOT NULL,
    driver_comment VARCHAR(500) DEFAULT NULL,
    status VARCHAR(50) NOT NULL DEFAULT 'pending_teamlead',
    teamlead_id INT DEFAULT NULL,
    teamlead_comment TEXT DEFAULT NULL,
    boss_id INT DEFAULT NULL,
    boss_comment TEXT DEFAULT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    
    CONSTRAINT fk_driver_vacation_fahrer 
        FOREIGN KEY (id_fahrer) 
        REFERENCES fahrer(id_fahrer) 
        ON DELETE CASCADE
);

-- Индекс для быстрого поиска отпусков конкретного водителя
CREATE INDEX idx_driver_vacation_fahrer_id ON driver_vacation (id_fahrer);

-- Индекс по датам для быстрой проверки пересечений при создании заявок
CREATE INDEX idx_driver_vacation_dates ON driver_vacation (start_date, end_date);
