INSERT INTO users_scores (id, score)
VALUES (1, 100)
ON DUPLICATE KEY UPDATE score = 100;
