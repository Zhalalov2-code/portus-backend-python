-- Оңдоо: Базада бош (пустой) калып калган колдонуучулардын ролун 'mitarbeiter' кылуу
UPDATE users 
SET role = 'mitarbeiter' 
WHERE role = '' OR role IS NULL OR role = 'user';
