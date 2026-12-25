-- Minimal schema for Sindicato service (PostgreSQL)
-- NOTE: In your real stack, you likely already run the full Bolmi init script.
-- This file is provided only for standalone local testing.

CREATE TABLE IF NOT EXISTS sindicato (
  id BIGSERIAL PRIMARY KEY,
  nombre VARCHAR(50),
  fecha_creacion DATE,
  presidente VARCHAR(50),
  vicepresidente VARCHAR(50),
  direccion VARCHAR(200),
  telefono VARCHAR(20),
  telefono2 VARCHAR(20),
  afiliacion VARCHAR(500)
);

CREATE TABLE IF NOT EXISTS rol (
  id BIGSERIAL PRIMARY KEY,
  rol VARCHAR(20) UNIQUE NOT NULL,
  descripcion VARCHAR(500),
  estado VARCHAR(20) DEFAULT 'ACTIVO'
);

CREATE TABLE IF NOT EXISTS persona (
  id BIGSERIAL PRIMARY KEY,
  ci VARCHAR(20) UNIQUE,
  nombre VARCHAR(50),
  apellido VARCHAR(50),
  zona VARCHAR(50),
  telefono VARCHAR(20),
  direccion VARCHAR(150),
  sexo VARCHAR(20),
  departamento VARCHAR(50),
  nacionalidad VARCHAR(50),
  fecha_nacimiento DATE,
  estado VARCHAR(20) DEFAULT 'ACTIVO'
);

CREATE TABLE IF NOT EXISTS usuario (
  id BIGSERIAL PRIMARY KEY,
  username VARCHAR(30) UNIQUE NOT NULL,
  email VARCHAR(150) UNIQUE NOT NULL,
  password_hash VARCHAR(255),
  fecha_registro TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  estado VARCHAR(20) DEFAULT 'ACTIVO',
  persona_id BIGINT NOT NULL REFERENCES persona(id)
);

CREATE TABLE IF NOT EXISTS usuario_sindicato (
  id BIGSERIAL PRIMARY KEY,
  tipo VARCHAR(20) DEFAULT 'CONDUCTOR',
  rol_id BIGINT NOT NULL REFERENCES rol(id),
  sindicato_id BIGINT NOT NULL REFERENCES sindicato(id),
  usuario_id BIGINT NOT NULL REFERENCES usuario(id),
  UNIQUE (rol_id, sindicato_id, usuario_id)
);

-- Seeds (optional)
INSERT INTO rol (id, rol, descripcion, estado)
VALUES
  (1, 'CONDUCTOR', 'Conductor', 'ACTIVO'),
  (2, 'ADMIN_SINDICATO', 'Administrador de sindicato', 'ACTIVO'),
  (3, 'PRESIDENTE', 'Presidente', 'ACTIVO')
ON CONFLICT (id) DO NOTHING;


SELECT setval(pg_get_serial_sequence('sindicato','id'), (SELECT COALESCE(MAX(id),0) FROM sindicato));
