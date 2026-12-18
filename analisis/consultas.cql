-- Consultas de Cassandra del Plan 3 (Tarea 7), como `analista` (solo SELECT). `analisis.consultas.cargar_bloques`
-- separa el archivo por las líneas «-- nombre:». Cada una lee una sola partición y usa %s; nunca ALLOW FILTERING.
--
-- El denominador de la consulta 3 (entradas por log, tipo y organización de la CA) sale de
-- `procesamiento.senales.cobertura`, que lee `ct.conteos_bucket` una partición (log) a la vez y suma solo los
-- buckets con `ts_min` dentro del régimen; `analisis.consultas.combinar_q3` suma los tramos de vencimiento de cada
-- operador y toma el mayor de los conteos por operador y tipo (`precert` o final).
--
-- La consulta 2 trae `sans` para contar como mención la señal cuyo certificado tiene un SAN de gob.mx.

-- consulta_2:
SELECT dominio, detectado_en, nivel, spki_sha256, score, evidencia, sans FROM ct.senales
WHERE marca = %s AND detectado_en >= %s AND detectado_en < %s
