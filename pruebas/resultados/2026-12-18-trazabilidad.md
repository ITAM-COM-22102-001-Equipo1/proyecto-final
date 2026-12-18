# Trazabilidad de un certificado de gob.mx, del log de CT al JSON público

Cada paso busca el mismo certificado con la clave que dejó el anterior.

| paso | tabla | clave | encontrado | detalle |
|---|---|---|---|---|
| 1 | log de CT | log_id = parcelyard2027h1; idx = 1468669869 | sí | releído con tile/data/x005/x736/991; tbs_sha256 a7b7dcf1d6410e254936ba5ec4deb9135485ea5ccbac084eadf7fc5f71d43a5b, igual al de entradas |
| 2 | entradas | log_id = parcelyard2027h1; bucket = 22410; idx = 1468669869 | sí | x509, registrado 2026-12-17T23:20:39Z; emisor YE2; SAN: cred.padronuniversalsalud.atdt.gob.mx, www.cred.padronuniversalsalud.atdt.gob.mx |
| 3 | por_dominio | dominio_registrado = atdt.gob.mx; not_before = 2026-12-17T22:22:06Z; tbs_sha256 = a7b7dcf1d6410e254936ba5ec4deb9135485ea5ccbac084eadf7fc5f71d43a5b | sí | FQDN: cred.padronuniversalsalud.atdt.gob.mx, www.cred.padronuniversalsalud.atdt.gob.mx; la fila la escribió parcelyard2027h1, idx 1468669869 |
| 4 | gob_mx | dominio_registrado = atdt.gob.mx; fqdn = cred.padronuniversalsalud.atdt.gob.mx; tbs_sha256 = a7b7dcf1d6410e254936ba5ec4deb9135485ea5ccbac084eadf7fc5f71d43a5b | sí | emisor YE2, validación DV; la fila la escribió parcelyard2027h1, idx 1468669869 |
| 5 | Neo4j | dominio = atdt.gob.mx; tbs_sha256 = a7b7dcf1d6410e254936ba5ec4deb9135485ea5ccbac084eadf7fc5f71d43a5b | sí | (:Dependencia AGENCIA DE TRANSFORMACIÓN DIGITAL Y TELECOMUNICACIONES)-[:OPERA]->(:Dominio)-[:EN_CERT]->(:Certificado) |
| 6 | JSON público | bloque = consulta_4; celda = [dependencia=AGENCIA DE TRANSFORMACIÓN DIGITAL Y TELECOMUNICACIONES].subdominios | sí | valor publicado: 453 |
