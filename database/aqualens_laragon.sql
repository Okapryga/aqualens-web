-- Skema & Reset Akun Database MySQL / MariaDB untuk Laragon (AquaLens)
CREATE DATABASE IF NOT EXISTS `aqualens` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE `aqualens`;

CREATE TABLE IF NOT EXISTS `users` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `username` VARCHAR(64) NOT NULL UNIQUE,
  `password_hash` VARCHAR(128) NOT NULL,
  `role` VARCHAR(20) NOT NULL DEFAULT 'user',
  `full_name` VARCHAR(120),
  `email` VARCHAR(160),
  `google_id` VARCHAR(128),
  `avatar_url` TEXT,
  `auth_provider` VARCHAR(32) DEFAULT 'local',
  `created_at` VARCHAR(40) NOT NULL
);

CREATE TABLE IF NOT EXISTS `inspections` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `user_id` INT NULL,
  `created_at` VARCHAR(40) NOT NULL,
  `mode` VARCHAR(32) NOT NULL,
  `filename` VARCHAR(255),
  `overall_label` VARCHAR(32),
  `overall_confidence` DOUBLE,
  `skin_label` VARCHAR(32),
  `skin_confidence` DOUBLE,
  `eye_label` VARCHAR(32),
  `eye_confidence` DOUBLE,
  `length_cm` DOUBLE,
  `width_cm` DOUBLE,
  `est_weight_g` INT,
  `size_category` VARCHAR(32),
  `aruco_detected` TINYINT DEFAULT 0,
  `aruco_id` INT,
  `segmentation_mode` VARCHAR(64),
  `processing_ms` INT DEFAULT 0
);

CREATE TABLE IF NOT EXISTS `settings` (
  `key` VARCHAR(64) PRIMARY KEY,
  `value` VARCHAR(255) NOT NULL
);

INSERT IGNORE INTO `settings` (`key`, `value`) VALUES
  ('skin_weight', '0.60'),
  ('aruco_size_cm', '5.0'),
  ('aruco_dict', 'DICT_4X4_50'),
  ('default_skin_engine', 'hybrid_v2'),
  ('default_eye_engine', 'ensemble');

-- Reset tabel akun mulai dari ID 1 (password default keduanya: admin123)
TRUNCATE TABLE `users`;

INSERT INTO `users` (`username`, `password_hash`, `role`, `full_name`, `email`, `auth_provider`, `created_at`) VALUES
  ('superadmin@gmail.com', 'scrypt$47ade968dcd0d4e06a0f2fadb2ae08ae$7f46e5983a73275c606130908436ce981bf7b34837dfacea8264883b5317419c', 'super_admin', 'Super Admin AquaLens', 'superadmin@gmail.com', 'local', NOW()),
  ('admin1@gmail.com', 'scrypt$4acbd2912cadee2706c149a705819705$c6515bab3f831927c0b61dd27da02b82f92aa4ee5259b96963b35d50d2817387', 'admin', 'Admin 1 AquaLens', 'admin1@gmail.com', 'local', NOW());
