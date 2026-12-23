-- Skema Database PostgreSQL untuk Supabase (AquaLens AI)
-- Catatan: Tabel ini juga dibuat otomatis saat aplikasi pertama kali dijalankan,
-- namun file ini dapat dijalankan manual di Supabase SQL Editor bila diperlukan.

CREATE TABLE IF NOT EXISTS users (
  id SERIAL PRIMARY KEY,
  username VARCHAR(64) NOT NULL UNIQUE,
  password_hash VARCHAR(128) NOT NULL,
  role VARCHAR(20) NOT NULL DEFAULT 'user',
  full_name VARCHAR(120),
  email VARCHAR(160),
  google_id VARCHAR(128),
  avatar_url TEXT,
  auth_provider VARCHAR(32) DEFAULT 'local',
  created_at VARCHAR(40) NOT NULL
);

CREATE TABLE IF NOT EXISTS inspections (
  id SERIAL PRIMARY KEY,
  user_id INTEGER NULL,
  created_at VARCHAR(40) NOT NULL,
  mode VARCHAR(32) NOT NULL,
  filename VARCHAR(255),
  overall_label VARCHAR(32),
  overall_confidence DOUBLE PRECISION,
  skin_label VARCHAR(32),
  skin_confidence DOUBLE PRECISION,
  eye_label VARCHAR(32),
  eye_confidence DOUBLE PRECISION,
  length_cm DOUBLE PRECISION,
  width_cm DOUBLE PRECISION,
  est_weight_g INTEGER,
  size_category VARCHAR(32),
  aruco_detected INTEGER DEFAULT 0,
  aruco_id INTEGER,
  segmentation_mode VARCHAR(64),
  processing_ms INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS settings (
  "key" VARCHAR(64) PRIMARY KEY,
  "value" VARCHAR(255) NOT NULL
);

INSERT INTO settings ("key", "value") VALUES
  ('skin_weight', '0.60'),
  ('aruco_size_cm', '5.0'),
  ('aruco_dict', 'DICT_4X4_50'),
  ('default_skin_engine', 'hybrid_v2'),
  ('default_eye_engine', 'ensemble')
ON CONFLICT ("key") DO NOTHING;
