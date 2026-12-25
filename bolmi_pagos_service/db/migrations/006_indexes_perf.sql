-- 006: Indices de performance para el rail de pagos
--
-- Estos índices acompañan los accesos calientes del happy-path BLE:
--
--  1. `movimiento_billetera(billetera_id, fecha_hora DESC)`
--     `GET /payment-tokens/wallet/me` y endpoints de historial leen los
--     movimientos más recientes por billetera. Sin este índice compuesto,
--     Postgres hace seq scan + sort cada vez. Para Bolmi a la escala B
--     (3.000 pagos/día → ~30 movimientos/cliente/mes) ya es suficiente
--     para sacar p95 de 50ms a <5ms.
--
--  2. `payment_token(owner_user_id, status)`
--     `GET /payment-tokens` y `_active_tokens_count` filtran tokens del
--     cliente por estado (ISSUED, REDEEMED, REVOKED, EXPIRED). Sin el
--     índice compuesto, scan por `owner_user_id` y filtro post-fetch por
--     status.
--
--  3. `payment_token_redemption(payment_token_id)`
--     Ya existía como `idx_redemption_payment_token_id` (en el model).
--     Documentado acá para tener visibilidad completa del set: el
--     CREATE IF NOT EXISTS es no-op si ya está.
--
-- Sobre CONCURRENTLY: nuestro `run_migrations.py` ejecuta cada
-- statement dentro de `engine.begin()` (transacción). Postgres NO
-- permite `CREATE INDEX CONCURRENTLY` dentro de un BEGIN. Como las
-- tablas todavía son chicas (< 1M filas a la escala objetivo) y la
-- ventana de mantenimiento es factible, usamos índices "normales".
-- Si en el futuro hay que crear índices en producción con tráfico
-- activo, ejecutar la sentencia equivalente manualmente con
-- CONCURRENTLY desde psql, fuera del runner.

CREATE INDEX IF NOT EXISTS idx_mov_billetera_fecha
  ON movimiento_billetera (billetera_id, fecha_hora DESC);

CREATE INDEX IF NOT EXISTS idx_payment_token_owner_status
  ON payment_token (owner_user_id, status);

CREATE INDEX IF NOT EXISTS idx_redemption_payment_token_id
  ON payment_token_redemption (payment_token_id);
