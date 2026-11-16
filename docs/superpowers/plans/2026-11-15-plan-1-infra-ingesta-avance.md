# Plan 1: infraestructura e ingesta para el avance del 23 de noviembre

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (ejecución en la sesión principal, decisión D5 de André) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **Reglas de André, que prevalecen sobre la skill** (se copian como primeras líneas del registro de ejecución):
> 1. Parada al cerrar cada tarea: resumen de 5 líneas o menos. La parada no bloquea; Claude sigue con la siguiente tarea y André revisa cuando puede. Si algo no lo convence, se corrige.
> 2. Las decisiones que Claude toma solas solo valen para plomería y se reportan en la parada.
> 3. Las decisiones de André y los pasos **[André]** sí detienen la ejecución.
> 4. Sin worktree: la rama vive en el checkout principal.

**Goal:** Para el 23 de noviembre de 2026 dejar funcionando la ingesta de Certificate Transparency de punta a punta: 2 logs → consumidor Python → Cassandra con 3 nodos, roles y checkpoints. También el README de la etapa 1 reescrito para CT y el material de la etapa 2 (esquema, roles, CAP, diagrama).

**Architecture:**
- Un worker por log lee bloques por índice con dos adaptadores (RFC 6962 y tiled), parsea cada entrada a un `Event` de 17 atributos y la escribe en Cassandra.
- El checkpoint avanza solo cuando el bloque completo quedó confirmado, así que la entrega es al menos una vez con escrituras idempotentes.
- Todo corre con Docker Compose: un perfil de desarrollo para la Mac (1 nodo) y uno de producción para la VM de Oracle (3 nodos, con Neo4j bajo demanda).

**Tech Stack:** Python 3.12, uv, httpx, cryptography, cassandra-driver (o scylla-driver si falla en arm64), tldextract, pytest, Docker Compose, Cassandra 5.0.9, Neo4j 5.26 Community + GDS.

**Spec:** `docs/superpowers/specs/2026-11-15-huella-digital-design.md` (secciones 3, 4, 5.1, 5.2, 5.6, 5.8, 5.9 y 7).

## Global Constraints

- **Reparto del trabajo:** Claude hace la plomería y explica cada pieza al terminarla. André escribe y decide lo que tiene criterio. Las tareas o pasos marcados **[André]** no los escribe Claude.
- **Parada de revisión:** al cerrar cada tarea, Claude resume en 5 líneas o menos qué hace la pieza y cómo se probó. Según D5, la parada no bloquea (ver las reglas del encabezado).
- **Valores esperados:** si un valor esperado del plan no coincide con los datos reales, se detiene la tarea y se reporta con evidencia. Nunca se cambia el código para forzar el número.
- **Verificación:** cada paso que corre un comando dice qué salida espera. Los pasos de más de 10 minutos corren en segundo plano con un criterio de éxito. Antes del merge hay una revisión final de toda la rama con la Review Focus.
- **Decisiones de André** (detalle en `docs/investigacion/2026-11-16-revision-pre-ejecucion.md`):
  - D1-D3 (región, forma de la VM y qué hacer si no hay capacidad): pendientes; André pospuso Oracle el 16-nov.
  - D4 (correo al profesor y alcance si no contesta): pendiente.
  - D5 (ejecución): executing-plans, paradas no bloqueantes y sin worktree (recomendación aceptada el 16-nov).
  - D6 (push y merge): pendiente; hasta que André lo confirme no hay push.
  - D7-D11 se deciden antes de la Tarea 3.
- **Python 3.12**, administrado con `uv` y `pyproject.toml`. Sin `sudo` en la Mac.
- **Logs:**
  - `elephant2027h1` (RFC 6962): `https://elephant2027h1.ct.sectigo.com/`
  - `parcelyard2027h1` (tiled): `https://storage.googleapis.com/parcelyard2027h1.prod.certificate.transparency.goog/`
  - Ambos se definen en `ingesta/config.yaml`.
- **User-Agent:** `huella-digital-bdnr/0.1 (proyecto academico ITAM)`.
- **Cassandra:** imagen `cassandra:5.0.9`. Keyspace `ct` con `NetworkTopologyStrategy`, `dc1` = RF (1 en dev, 3 en prod). Escrituras y lecturas con `LOCAL_QUORUM`.
- **Tablas con TTL:** `default_time_to_live = 86400`, `TimeWindowCompactionStrategy` con ventanas de 1 hora y `gc_grace_seconds = 10800`.
- **Producción:** cada nodo con `MAX_HEAP_SIZE=1200M`, `mem_limit: 2g` y `concurrent_compactors: 1`. Neo4j con heap de 1.5G, pagecache de 512M, `mem_limit: 2.5g` y profile `analisis`.
- **Red:** los puertos 9042, 7474 y 7687 se publican solo en `127.0.0.1`.
- **Secretos:** las contraseñas viven en `.env`, que no se versiona. En el repo va `.env.example`.
- **Ética:** nunca se resuelven ni se visitan los dominios del stream. Ningún archivo versionado contiene dominios con señal.
- **Commits:** en la branch `ct-infra-ingesta`, creada desde `diseno-ct`. El push y el PR los decide André (D6); la recomendación es push al cerrar cada tarea, PR en borrador desde la Tarea 1 y merge a `main` a más tardar el lunes 23 a las 15:00. Todos los commits, pushes y PR van **solo con la firma de André** (`butronand-png`): sin `Co-Authored-By`, sin "Generated with Claude Code" y sin ninguna otra atribución a Claude.

## Calendario y ruta crítica

La Entrega 2 vence el **lunes 23-nov a las 17:30** y cuenta lo que esté en `main`.

| Día | Claude | André |
|---|---|---|
| Lun 16 (feriado) | Tareas 1 y 2 | D1-D6; Tarea 0 cuando pueda |
| Mar 17 | Tarea 8 en la Mac (con `caffeinate -i`, mediodía y madrugada) y Tarea 3 | D7-D11 antes de la Tarea 3 |
| Mié 18 | Tareas 4 y 5 | **Límite para crear la cuenta de Oracle.** A las 20:00 se decide la capacidad (D3) |
| Jue 19 | Tarea 6 y Neo4j en la Mac; si hay VM, Tarea 7 pasos 3-5 | |
| Vie 20 | Tarea 7 (compuerta de 60 min) y borradores de la Tarea 9 | A las 20:00, plan B si no hay VM |
| Sáb 21 | Evidencia en la VM y Tarea 9 completa. **Línea de corte** | Secciones [André] del README |
| Dom 22 | Revisión final de toda la rama | Revisión del README |
| Lun 23 | | Merge a `main` a más tardar a las 15:00 |

**Plan B** (sin VM el viernes 20 a las 20:00): el avance corre en la Mac con 1 nodo y los consumidores reales, más una demo de 3 nodos con heap de 512M y swap (ya probada en la revisión), documentado como provisional.

## Review Focus

1. **Bloque incompleto:** el log devuelve menos entradas de las pedidas (o el tile todavía no está completo). El worker debe avanzar solo por lo recibido, sin saltar índices. Lo prueba la Tarea 5 (`test_respuesta_parcial_avanza_solo_lo_recibido`).
2. **Certificado imposible de parsear** (DER corrupto o extensión rara). Debe guardarse con `parse_error=True` y el DER en base64, avanzar el checkpoint y nunca tumbar al worker. Lo prueba la Tarea 1 (`test_der_corrupto_da_parse_error`).
3. **Falla de Cassandra a mitad de un bloque.** El checkpoint no se mueve, el bloque se reintenta completo y no aparecen filas duplicadas. Lo prueba la Tarea 5 (`test_falla_de_escritura_no_mueve_checkpoint`).
4. **SANs raros:** comodín `*.`, mayúsculas, punycode `xn--`, punto final o IP en lugar de nombre. Se normalizan o se ignoran sin error. Lo prueba la Tarea 4 (`test_normaliza_sans_raros`).
5. **El log no crece** (STH congelado, como Nimbus o Tiger en la medición). El worker espera `poll_seconds` sin reintentar en bucle ni registrar errores. Lo prueba la Tarea 5 (`test_log_sin_crecer_no_hace_trabajo`).

---

## Estructura de archivos

```
pyproject.toml, uv.lock, .gitignore, .env.example
ingesta/__init__.py
ingesta/modelo.py          RawEntry y Event (dataclasses)
ingesta/parser.py          bytes de CT → RawEntry → Event
ingesta/logs.py            RFC6962Log, TiledLog, tile_path, cargar_logs
ingesta/dominios.py        normalizar_san, dominio_registrado
ingesta/store.py           Store: write_block, get_checkpoint, save_checkpoint
ingesta/consumidor.py      Worker y CLI `python -m ingesta.consumidor`
ingesta/config.yaml
datos/estaticos/psl.dat    copia fija de la Public Suffix List
infra/compose.dev.yml, infra/compose.yml
infra/cassandra/Dockerfile
infra/consumidor/Dockerfile
infra/cql/esquema.cql, infra/cql/roles.cql
infra/init_db.py           aplica keyspace, esquema y roles con RF configurable
infra/neo4j/verificar_gds.cypher
infra/oracle.md            guía para crear la VM
pruebas/fixtures/          tile y get-entries reales (Tarea 1)
pruebas/unit/              tests sin red ni base
pruebas/integracion/       tests contra Cassandra dev (marcador `integration`)
pruebas/recuperacion/verificar_huecos.py, caos_consumidor.sh
pruebas/carga/medir_tasa.py, muestrear_memoria.sh
pruebas/resultados/        CSV y MD con fecha
docs/arquitectura.md       diagrama mermaid + CAP + control de accesos
README.md                  etapa 1 reescrita
```

---

### Task 0: Cuenta de Oracle y correo al profesor (en paralelo con las Tareas 1 a 6)

- [ ] **Step 1 (Claude, 30 min o menos):** sección "Cuenta y VM" de `infra/oracle.md`, con:
  - los requisitos de la tarjeta (de crédito, o de débito que funcione como crédito; una cuenta por persona);
  - la región de origen según D1 (irreversible; Querétaro y Monterrey tienen 1 dominio de disponibilidad);
  - la forma de la VM según D2;
  - Ubuntu 24.04 aarch64 y volumen de arranque de 200 GB;
  - sin fijar fault domain, entrada solo por el puerto 22 y sin UFW;
  - una alerta de presupuesto de US$1 y la fecha de fin del trial, con un recordatorio **[André]** 5 días antes (detener la VM, cambiar la forma a 2/12 y arrancarla, o pasar a pago).
- [ ] **Step 2 [André]:** crea la cuenta y la VM a más tardar el miércoles 18. Si sale "Out of host capacity", reintenta 2-3 veces al día. El miércoles 18 a las 20:00 se escala según D3, y si el viernes 20 a las 20:00 no hay VM se aplica el plan B.
- [ ] **Step 3 [André]:** manda el correo (y el mismo texto por mensaje de Canvas). Debe incluir:
  - el aviso del cambio a CT, citando el `ct` de su repositorio `stream-consumers`;
  - qué etapas y qué formato cubre la Entrega 2, y si se califica `main`;
  - si hay demo, y las fechas de la entrega final y de la presentación;
  - el alcance que se asume si no contesta antes del miércoles 18.

La Tarea 7 usa la VM de esta tarea.

---

### Task 1: Esqueleto del proyecto y parser de entradas CT

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `.env.example`, `ingesta/__init__.py`, `ingesta/modelo.py`, `ingesta/parser.py`
- Create: `pruebas/fixtures/descargar_fixtures.py`, `pruebas/fixtures/parcelyard2027h1_tile_3214213.bin`, `pruebas/fixtures/elephant2027h1_entries.json`
- Create: `pruebas/conftest.py` (marca como `integration` todo lo que esté en `pruebas/integracion/`)
- Test: `pruebas/unit/test_parser.py`

**Interfaces:**
- Produces:
  - `RawEntry(idx: int, timestamp_ms: int, entry_type: Literal["x509","precert"], der: bytes, tbs: bytes | None)`. Para un precert, `der` es el pre_certificate completo (con poison) y `tbs` es el TBS de la hoja. Para x509, `tbs=None`.
  - `Event`, dataclass congelada con estos campos y en este orden: `log_id: str, idx: int, log_timestamp: datetime, entry_type: str, tbs_sha256: str | None, spki_sha256: str | None, serial: str | None, issuer_dn: str | None, issuer_cn: str | None, not_before: datetime | None, not_after: datetime | None, subject_cn: str | None, sans: tuple[str, ...], key_type: str | None, validation_type: str, parse_error: bool, ingest_ts: datetime, raw_b64: str | None`.
  - `parse_tile(data: bytes, tile_index: int) -> list[RawEntry]`
  - `parse_rfc6962(entry: dict, idx: int) -> RawEntry`, con `entry` = `{"leaf_input": b64, "extra_data": b64}`.
  - `to_event(raw: RawEntry, log_id: str, ingest_ts: datetime) -> Event`

- [ ] **Step 1: Preparar el proyecto.** `git checkout -b ct-infra-ingesta`. Crear `pyproject.toml` con:
  - `requires-python = ">=3.12,<3.13"`
  - Dependencias: `httpx`, `cryptography`, `cassandra-driver>=3.29`, `tldextract`, `pyyaml`.
  - Grupo dev con `pytest`.
  - `[tool.pytest.ini_options]` con `testpaths=["pruebas"]`, `pythonpath=["."]`, `addopts = "-m 'not integration'"` y el marcador `integration`. Así `uv run pytest` corre solo los unitarios y `uv run pytest -m integration` corre los de integración.

  Después, `uv sync`. En `.gitignore` van `.env`, `.venv/` y `__pycache__/`.
- [ ] **Step 2: Fixtures reales.** Escribir `pruebas/fixtures/descargar_fixtures.py`:
  - Baja el tile 3214213 de parcelyard2027h1 a `parcelyard2027h1_tile_3214213.bin` y verifica que mida 376,879 B y que su sha256 sea `4a808e6edcb4f7be6a36bb3214cde88dddfb4c1834bc05f64cb11efc9ca136f9`. Si no coincide, falla.
  - Baja `get-entries` de elephant2027h1 para el rango `[S, S+255]`, con S = el inicio del último bloque completo, y guarda solo las primeras 4 entradas más `"start": S` en `elephant2027h1_entries.json`.

  Correrlo una vez y versionar los dos archivos. Ninguno de estos dominios se publica: son metadatos crudos de prueba.
- [ ] **Step 3: Escribir los tests que fallan** en `pruebas/unit/test_parser.py`:

```python
def test_tile_real_tiene_256_entradas_con_indices_correctos():
    raws = parse_tile(FIXTURE_TILE, tile_index=3214213)
    assert len(raws) == 256
    assert all(r.idx == 3214213 * 256 + i for i, r in enumerate(raws))

def test_tile_real_mezcla_precert_y_x509():
    raws = parse_tile(FIXTURE_TILE, 3214213)
    assert sum(r.entry_type == "x509" for r in raws) == 158
    assert sum(r.entry_type == "precert" for r in raws) == 98
    assert all((r.tbs is None) == (r.entry_type == "x509") for r in raws)

def test_event_tiene_17_atributos_y_hashes_hex():
    ev = to_event(parse_tile(FIXTURE_TILE, 3214213)[0], "parcelyard2027h1", NOW)
    assert len(dataclasses.fields(ev)) == 18          # 17 atributos + raw_b64
    assert re.fullmatch(r"[0-9a-f]{64}", ev.tbs_sha256)
    assert re.fullmatch(r"[0-9a-f]{64}", ev.spki_sha256)
    assert ev.parse_error is False and ev.raw_b64 is None

def test_rfc6962_real_parsea():
    data = json.load(open(FIXTURE_RFC))
    raws = [parse_rfc6962(e, data["start"] + i) for i, e in enumerate(data["entries"])]
    evs = [to_event(r, "elephant2027h1", NOW) for r in raws]
    assert all(not e.parse_error and e.sans for e in evs)

def test_tbs_de_x509_excluye_sct():   # el hash debe coincidir con el de su precert
    raw = next(r for r in parse_tile(FIXTURE_TILE, 3214213) if r.entry_type == "x509")
    cert = x509.load_der_x509_certificate(raw.der)
    ev = to_event(raw, "parcelyard2027h1", NOW)
    assert ev.tbs_sha256 == hashlib.sha256(cert.tbs_precertificate_bytes).hexdigest()

def test_der_corrupto_da_parse_error():
    raw = RawEntry(idx=7, timestamp_ms=1_700_000_000_000, entry_type="x509", der=b"\x30\x03basura", tbs=None)
    ev = to_event(raw, "x", NOW)
    assert ev.parse_error is True and ev.raw_b64 and ev.sans == () and ev.tbs_sha256 is None
```

- [ ] **Step 4: Correr y ver que fallan.** `uv run pytest pruebas/unit/test_parser.py -v` debe fallar con `ImportError`.
- [ ] **Step 5: Implementar `modelo.py` y `parser.py`.** Reglas:
  - El formato del tile sigue el spec, sección 5.1. En los precerts, el `pre_certificate` va **después** de las extensiones. El índice sale de `tile_index*256 + posición`.
  - En RFC 6962, `leaf_input` trae 1 byte de versión, 1 de leaf_type, 8 de timestamp y 2 de entry_type, seguidos del cuerpo. El `pre_certificate` sale de `extra_data` (uint24 de longitud + DER).
  - `tbs_sha256`: en un precert se hashea `raw.tbs`. En un x509 se hashea `cert.tbs_precertificate_bytes`, y si lanza `ValueError`, `cert.tbs_certificate_bytes`.
  - `spki_sha256` = sha256 de `public_key().public_bytes(DER, SubjectPublicKeyInfo)`.
  - `validation_type` sale de los OID de CertificatePolicies: `2.23.140.1.2.1`→`"DV"`, `2.23.140.1.2.2` y `.2.3`→`"OV"`, `2.23.140.1.1`→`"EV"`, y cualquier otro→`"desconocido"`.
  - `key_type` ∈ {`"rsa"`, `"ec"`, `"ed25519"`, `"otro"`}.
  - `sans` = los dNSName tal cual vienen; la normalización es de la Tarea 4.
  - Cualquier excepción de parseo devuelve un `Event` con `parse_error=True`, `raw_b64=base64(der)` y `validation_type="desconocido"`.
- [ ] **Step 6: Correr y ver que pasan.** El mismo comando debe dar 6 passed.
- [ ] **Step 7: Commit.** `git add pyproject.toml uv.lock .gitignore .env.example ingesta pruebas` y luego `git commit -m "feat: parser de entradas CT (tiled y RFC 6962)"`.

---

### Task 2: Adaptadores de logs

**Files:**
- Create: `ingesta/logs.py`, `ingesta/config.yaml`
- Test: `pruebas/unit/test_logs.py`

**Interfaces:**
- Consumes: `parse_tile` y `parse_rfc6962` de la Tarea 1.
- Produces:
  - Protocolo `CTLog` con `log_id: str`, `tree_size() -> int` y `fetch(start: int, tree_size: int) -> list[RawEntry]`.
  - `RFC6962Log(log_id, url, client: httpx.Client)`, `TiledLog(log_id, url, client)` y `tile_path(n: int) -> str`.
  - `cargar_logs(path="ingesta/config.yaml", client=None) -> dict[str, CTLog]`.

- [ ] **Step 1: Tests que fallan** (con `httpx.MockTransport`, sin red):

```python
def test_tile_path():
    assert tile_path(5) == "tile/data/005"
    assert tile_path(1000) == "tile/data/x001/000"
    assert tile_path(3214213) == "tile/data/x003/x214/213"

def test_tiled_tree_size_lee_linea_2_del_checkpoint(): ...   # "origen\n822799909\nhash\n" → 822799909
def test_tiled_no_pide_tile_incompleto():                    # tree_size=1000, start=768 → [] y 0 requests
def test_tiled_filtra_desde_start():                         # start=3214213*256+10 con FIXTURE_TILE → 246 entradas, la primera con idx == start
def test_rfc_pide_bloque_alineado():                         # start=300, tree_size=10_000 → request start=300&end=511
def test_rfc_no_pasa_de_tree_size():                         # start=300, tree_size=400 → end=399
def test_rfc_respuesta_corta_devuelve_lo_recibido():         # el mock devuelve 4 entradas → len == 4, idx 300..303
def test_cargar_logs_lee_config():                           # claves {"elephant2027h1","parcelyard2027h1"} y tipos correctos
```

- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest pruebas/unit/test_logs.py -v`
- [ ] **Step 3: Implementar.**
  - `RFC6962Log.tree_size` lee `GET ct/v1/get-sth` y toma `tree_size`.
  - `TiledLog.tree_size` lee `GET checkpoint`, línea 2.
  - `TiledLog.fetch` solo pide el tile `start//256` si `start//256 < tree_size//256`.
  - Los dos levantan `httpx.HTTPStatusError` ante 4xx o 5xx; el reintento es del worker.
  - El cliente por defecto lleva el User-Agent de las Global Constraints, `timeout=30` y acepta gzip.
  - `config.yaml` define `logs:` como una lista de `{id, tipo: rfc6962|tiled, url}`.
- [ ] **Step 4: Correr y ver que pasan.**
- [ ] **Step 5: Smoke test con red (manual).** `uv run python -c "from ingesta.logs import cargar_logs; [print(k, l.tree_size()) for k,l in cargar_logs().items()]"` debe imprimir dos `tree_size` mayores a 500,000,000.
- [ ] **Step 6: Commit.** `feat: adaptadores RFC 6962 y tiled`

---

### Task 3: Cassandra de desarrollo, esquema y roles

**Files:**
- Create: `infra/cassandra/Dockerfile`, `infra/compose.dev.yml`, `infra/cql/esquema.cql`, `infra/cql/roles.cql`, `infra/init_db.py`
- Test: `pruebas/integracion/test_roles.py`

**Interfaces:**
- Produces:
  - El keyspace `ct` con las tablas de abajo.
  - Los roles `admin_huella` (superusuario), `ingestor`, `analista` y `ct_admin`, con contraseñas en `.env` bajo `CASS_ADMIN_PASS`, `CASS_INGESTOR_PASS`, `CASS_ANALISTA_PASS` y `CASS_CTADMIN_PASS`.
  - `python infra/init_db.py --rf {1|3} --host 127.0.0.1`

- [ ] **Step 1: Dockerfile.**

```dockerfile
FROM cassandra:5.0.9
RUN sed -i 's/^authenticator:.*/authenticator: PasswordAuthenticator/; s/^authorizer:.*/authorizer: CassandraAuthorizer/; s/^concurrent_compactors:.*/concurrent_compactors: 1/' /etc/cassandra/cassandra.yaml
```

  Si `concurrent_compactors` no existe en el yaml, se agrega con `echo` al final.
- [ ] **Step 2: `compose.dev.yml`.** Un servicio `cassandra` construido con ese Dockerfile, con `MAX_HEAP_SIZE=768M`, `HEAP_NEWSIZE=128M`, el puerto `127.0.0.1:9042:9042`, un healthcheck `cqlsh -u cassandra -p cassandra -e 'describe keyspaces'` y un volumen con nombre.
- [ ] **Step 3: `esquema.cql`.** El keyspace se crea en `init_db.py` con el RF del argumento. Tablas, con las opciones TTL/TWCS de las Global Constraints en las tres primeras:
  - `entries ((log_id text, bucket int), idx bigint)`, con `bucket = idx // 65536`. Columnas: el resto de los campos de `Event` (`sans list<text>`, timestamps como `timestamp`).
  - `certificates (tbs_sha256 text PRIMARY KEY)`, con `spki_sha256, issuer_cn, not_before, not_after, sans, validation_type, primer_log_id, primer_idx, visto_en`.
  - `por_dominio ((dominio_registrado text), visto_en timestamp, tbs_sha256 text)`, con `WITH CLUSTERING ORDER BY (visto_en DESC)` y columnas `fqdn, log_id, idx`.
  - Sin TTL, con UCS (`UnifiedCompactionStrategy`): `senales`, `gob_mx` y `agregados_hora`, con las claves y columnas del spec (tabla 5.2 y la fila de `senales`). En `senales`, `evidencia` es `list<text>` y `estado`/`nivel_atribucion` son `text`.
  - `checkpoints (log_id text PRIMARY KEY, next_index bigint, tree_size bigint, actualizado timestamp)`.
- [ ] **Step 4: `roles.cql` y `init_db.py`.** El script corre en este orden:
  1. Conecta como `cassandra/cassandra`.
  2. Crea `admin_huella` (SUPERUSER, LOGIN).
  3. Reconecta como `admin_huella`.
  4. `ALTER KEYSPACE system_auth` con el RF dado.
  5. Desactiva el usuario `cassandra` (`ALTER ROLE cassandra WITH SUPERUSER=false AND LOGIN=false`).
  6. Crea el keyspace y aplica `esquema.cql` y luego `roles.cql`.

  Los grants:
  - `ingestor`: MODIFY y SELECT en `ct`.
  - `analista`: SELECT.
  - `ct_admin`: ALL PERMISSIONS en `ct`.

  Debe ser idempotente: usa `IF NOT EXISTS` y tolera que `cassandra` ya esté desactivado. Si el RF es mayor a 1, al final imprime el recordatorio `nodetool repair system_auth`.
- [ ] **Step 5: Test de integración que falla** (`pruebas/integracion/test_roles.py`, `@pytest.mark.integration`):

```python
def test_analista_no_puede_escribir(sesion_analista):
    with pytest.raises(Unauthorized):
        sesion_analista.execute("INSERT INTO ct.checkpoints (log_id, next_index) VALUES ('x', 1)")

def test_ingestor_escribe_y_lee(sesion_ingestor):
    sesion_ingestor.execute("INSERT INTO ct.checkpoints (log_id, next_index) VALUES ('t', 1)")
    assert sesion_ingestor.execute("SELECT next_index FROM ct.checkpoints WHERE log_id='t'").one().next_index == 1

def test_usuario_por_defecto_desactivado():
    with pytest.raises(NoHostAvailable):
        conectar("cassandra", "cassandra")
```

- [ ] **Step 6: Levantar y aplicar.**
  1. `cp .env.example .env` (André pone las contraseñas).
  2. `docker compose -f infra/compose.dev.yml up -d --build`.
  3. Esperar a que el healthcheck esté `healthy`.
  4. `uv run python infra/init_db.py --rf 1`.
  5. `uv run pytest -m integration pruebas/integracion/test_roles.py -v` debe dar 3 passed.

  Si `import cassandra` falla en Python 3.12, se cambia la dependencia a `scylla-driver` (expone el mismo módulo `cassandra`) y se anota en el commit.
- [ ] **Step 7: Commit.** `feat: cassandra dev con esquema, roles y autenticación`

---

### Task 4: Dominios y capa de almacenamiento

**Files:**
- Create: `ingesta/dominios.py`, `datos/estaticos/psl.dat`, `ingesta/store.py`
- Test: `pruebas/unit/test_dominios.py`, `pruebas/integracion/test_store.py`

**Interfaces:**
- Consumes: `Event` (Tarea 1) y el esquema (Tarea 3).
- Produces:
  - `normalizar_san(s: str) -> str | None`: minúsculas, sin `*.` inicial ni punto final, en forma punycode ASCII. Devuelve `None` si es una IP o no es un nombre válido.
  - `dominio_registrado(fqdn: str) -> str`: usa tldextract con `psl.dat` local y sin red.
  - `Store(session, concurrencia: int = 64)` con:
    - `write_block(events: list[Event]) -> None`: escribe en `entries`, `certificates` y `por_dominio` (una fila por cada dominio registrado distinto del certificado); los eventos con `parse_error` solo van a `entries`. Espera la confirmación de **todas** las escrituras y lanza excepción ante la primera falla.
    - `get_checkpoint(log_id) -> tuple[int, int] | None`, que devuelve `(next_index, tree_size)`.
    - `save_checkpoint(log_id, next_index, tree_size) -> None`.

- [ ] **Step 1: Tests de dominios que fallan:**

```python
def test_normaliza_sans_raros():
    assert normalizar_san("*.Banorte-Pago.COM.") == "banorte-pago.com"
    assert normalizar_san("sát-devolucion.mx") == "xn--st-devolucion-6ja.mx"   # verificar el valor exacto con idna al escribir el test
    assert normalizar_san("192.168.0.1") is None
    assert normalizar_san("") is None

def test_dominio_registrado_respeta_sufijos_mx():
    assert dominio_registrado("a.b.sat.gob.mx") == "sat.gob.mx"
    assert dominio_registrado("pago.banco.com.mx") == "banco.com.mx"
    assert dominio_registrado("sat-devolucion.vercel.app") == "sat-devolucion.vercel.app"   # vercel.app está en la sección privada de la PSL
```

- [ ] **Step 2: Implementar `dominios.py`.** Descargar `https://publicsuffix.org/list/public_suffix_list.dat` a `datos/estaticos/psl.dat` (se versiona con la fecha en el mensaje del commit). Usar `tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None, fallback_to_snapshot=False)` apuntando al archivo local, con `include_psl_private_domains=True`. Correr los tests y ver que pasan.
- [ ] **Step 3: Test de integración del store que falla** (`pruebas/integracion/test_store.py`):

```python
def test_write_block_es_idempotente(store, sesion):
    evs = eventos_del_fixture()[:10]
    store.write_block(evs); store.write_block(evs)
    n = sesion.execute("SELECT count(*) FROM ct.entries WHERE log_id='parcelyard2027h1' AND bucket=%s", [evs[0].idx // 65536]).one()[0]
    assert n == 10

def test_precert_y_x509_mismo_tbs_comparten_fila(store, sesion): ...   # dos Event con el mismo tbs_sha256 → 1 fila en certificates

def test_checkpoint_roundtrip(store):
    store.save_checkpoint("t", 512, 1000)
    assert store.get_checkpoint("t") == (512, 1000)
    assert store.get_checkpoint("no-existe") is None
```

- [ ] **Step 4: Implementar `store.py`.** Usar statements preparados, `execute_concurrent_with_args(..., concurrency=self.concurrencia, raise_on_first_error=True)` y un perfil de ejecución con `ConsistencyLevel.LOCAL_QUORUM`. Nada de batches. Correr `uv run pytest pruebas/unit/test_dominios.py -v` y `uv run pytest -m integration pruebas/integracion/test_store.py -v`: todos deben pasar.
- [ ] **Step 5: Commit.** `feat: normalización de dominios y store de Cassandra`

---

### Task 5: Worker del consumidor con checkpoints

**Files:**
- Create: `ingesta/consumidor.py`, `infra/consumidor/Dockerfile`
- Modify: `infra/compose.dev.yml` (servicio `consumidor`, uno por log, con `restart: unless-stopped`)
- Test: `pruebas/unit/test_consumidor.py`

**Interfaces:**
- Consumes: `CTLog` (Tarea 2), `Store` (Tarea 4) y `to_event` (Tarea 1).
- Produces:
  - `Worker(log: CTLog, store, *, poll_seconds: float = 5, backoff_max: float = 60, inicio: int | None = None)`.
  - `Worker.run_once() -> int`: procesa como máximo un bloque y devuelve cuántas entradas confirmó.
  - `Worker.run_forever(stop: threading.Event) -> None`.
  - CLI: `python -m ingesta.consumidor --log <id> [--inicio N]`.

- [ ] **Step 1: Tests que fallan.** Usan `FakeLog`, que sirve listas de `RawEntry` sintéticas, y `FakeStore`, que guarda en memoria y puede lanzar en la llamada N:

```python
def test_avanza_checkpoint_tras_bloque(): ...                         # 256 entradas → checkpoint 256, run_once() == 256
def test_reanuda_desde_checkpoint(): ...                              # checkpoint previo 512 → el primer fetch pide start=512
def test_respuesta_parcial_avanza_solo_lo_recibido(): ...             # fetch devuelve 4 → checkpoint start+4
def test_falla_de_escritura_no_mueve_checkpoint(): ...                # write_block lanza → checkpoint igual y la siguiente corrida reescribe el mismo bloque
def test_log_sin_crecer_no_hace_trabajo(): ...                        # tree_size == next_index → run_once() == 0 y fetch no se llama
def test_sin_checkpoint_y_sin_inicio_empieza_en_la_punta(): ...        # inicio = tree_size - (tree_size % 256)
def test_indices_no_contiguos_detienen_el_bloque(): ...               # fetch devuelve idx 10,11,13 → solo confirma 10 y 11
```

- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest pruebas/unit/test_consumidor.py -v`
- [ ] **Step 3: Implementar.**
  - `run_once` hace: `tree_size()` → `fetch(next, tree_size)` → recorta en el primer índice no contiguo → `to_event` → `store.write_block` → `save_checkpoint(next + n, tree_size)`.
  - `run_forever` reintenta las excepciones de red o de Cassandra con espera exponencial (1, 2, 4… hasta `backoff_max`) más un jitter aleatorio. Cuando `run_once` devuelve 0, duerme `poll_seconds`.
  - Después de cada bloque registra una línea JSON a stdout: `{"log_id","next_index","tree_size","lag","entradas","parse_errors","segundos"}`.
- [ ] **Step 4: Correr y ver que pasan** (7 passed).
- [ ] **Step 5: Correr de verdad en dev.** Los servicios se llaman `consumidor-<log_id>`, el mismo nombre que usa `caos_consumidor.sh`. Correr `docker compose -f infra/compose.dev.yml up -d --build consumidor-elephant2027h1 consumidor-parcelyard2027h1`. Después de 10 minutos, `docker compose logs --tail 5` debe mostrar un `lag` que no crece sin límite, y `SELECT count(*) FROM ct.checkpoints` debe dar 2. Si la Mac no sostiene el ritmo, se anota el `lag`: la VM es la prueba real.
- [ ] **Step 6: Commit.** `feat: worker del consumidor con checkpoints y reintentos`

---

### Task 6: Verificador de huecos y prueba de caos

**Files:**
- Create: `pruebas/recuperacion/verificar_huecos.py`, `pruebas/recuperacion/caos_consumidor.sh`
- Test: `pruebas/integracion/test_huecos.py`

**Interfaces:**
- Consumes: el esquema de `entries` (Tarea 3) y el servicio de Compose del consumidor (Tarea 5).
- Produces:
  - `huecos(session, log_id: str, desde: int, hasta: int) -> list[int]`, sobre el rango semiabierto `[desde, hasta)`.
  - CLI: `python -m pruebas.recuperacion.verificar_huecos --log <id> --desde N --hasta M`. Imprime el conteo y sale con código 1 si hay huecos.

- [ ] **Step 1: Test que falla:**

```python
def test_detecta_hueco(sesion_ingestor):
    insertar_idx(sesion_ingestor, "t-huecos", [0,1,2,3,4,6,7,8,9])
    assert huecos(sesion_ingestor, "t-huecos", 0, 10) == [5]

def test_rango_que_cruza_buckets(sesion_ingestor):
    insertar_idx(sesion_ingestor, "t-b", list(range(65530, 65540)))
    assert huecos(sesion_ingestor, "t-b", 65530, 65540) == []
```

- [ ] **Step 2: Implementar** leyendo partición por partición (`bucket` de `desde//65536` a `(hasta-1)//65536`), solo la columna `idx`. Los tests deben pasar.
- [ ] **Step 3: `caos_consumidor.sh <log_id>`.** El script:
  1. Lee el checkpoint (A).
  2. Espera 120 s.
  3. Hace `docker kill` del consumidor de ese log.
  4. Espera 30 s y lo levanta con `docker compose start`.
  5. Espera 120 s y lee el checkpoint (B).
  6. Corre el verificador sobre `[A, B)`.
  7. Escribe `pruebas/resultados/AAAA-MM-DD-caos-<log>.md` con A, B, entradas y huecos, que deben ser 0.
- [ ] **Step 4: Correrlo en dev** para elephant2027h1 y versionar el resultado.
- [ ] **Step 5: Commit.** `test: verificador de huecos y prueba de caos del consumidor`

---

### Task 7: VM de Oracle, clúster de producción y compuerta de memoria

**Files:**
- Create: `infra/oracle.md`, `infra/compose.yml`, `infra/neo4j/verificar_gds.cypher`, `pruebas/carga/muestrear_memoria.sh`
- Result: `pruebas/resultados/AAAA-MM-DD-compuerta-memoria.md`

**Interfaces:**
- Consumes: todas las imágenes y scripts anteriores.
- Produces: un clúster de 3 nodos corriendo en la VM, y la decisión documentada de si se queda en 12 GB o se pasa a 24 GB (opción C).

- [ ] **Step 1: Claude escribe `infra/oracle.md`**, una guía paso a paso:
  - Crear la instancia `VM.Standard.A1.Flex` con la forma de D2 (4 OCPU y 24 GB con el Free Trial, o 2/12), Ubuntu 24.04 aarch64 y volumen de arranque de 200 GB, en la región de origen de la cuenta.
  - Subir la llave SSH.
  - Ingress solo al 22.
  - Instalar Docker CE desde el repo oficial.
  - Agregar el usuario al grupo `docker`.
  - Clonar el repo y copiar `.env`.
  - Qué hacer si sale "Out of host capacity": reintentar 2-3 veces al día; el miércoles 18 a las 20:00 se escala según D3, y si el viernes 20 a las 20:00 no hay VM se aplica el plan B.
- [ ] **Step 2 [André]:** la cuenta y la VM salen de la Tarea 0; aquí se le pasan a Claude la IP y el usuario SSH. Este paso bloquea los siguientes; mientras tanto, las tareas 8 y 9 avanzan.
- [ ] **Step 3: `infra/compose.yml`.**
  - `cassandra-1`, `cassandra-2` y `cassandra-3` con `CASSANDRA_SEEDS=cassandra-1`, `MAX_HEAP_SIZE=1200M`, `HEAP_NEWSIZE=200M` y `mem_limit: 2g`. Cada uno depende del anterior con `condition: service_healthy`.
  - Los dos consumidores con `restart: unless-stopped`.
  - `neo4j:5.26-community` con `profiles: ["analisis"]`, `NEO4J_PLUGINS='["graph-data-science"]'`, heap 1.5G, pagecache 512M y `mem_limit: 2.5g`.
  - Todos los puertos en `127.0.0.1`.
- [ ] **Step 4: Levantar en la VM.** `docker compose -f infra/compose.yml up -d --build`, luego `nodetool status`, que debe mostrar 3 nodos `UN`. Después:
  1. `python infra/init_db.py --rf 3`
  2. `nodetool repair system_auth`
  3. `pytest -m integration pruebas/integracion/test_roles.py` debe dar 3 passed.
- [ ] **Step 5: Verificar GDS.** `docker compose --profile analisis up -d neo4j`, y después `cypher-shell < infra/neo4j/verificar_gds.cypher`. El script crea 5 nodos en 2 grupos conectados, proyecta el grafo y corre `gds.wcc.stream`: debe devolver 2 `componentId` distintos. Si GDS no carga, se anota y se activa el plan B (NetworkX) para el Plan 3.
- [ ] **Step 6: Compuerta de memoria.** Con los 3 nodos, los 2 consumidores y Neo4j prendidos, `pruebas/carga/muestrear_memoria.sh 60` corre `docker stats --no-stream` y `free -m` una vez por minuto durante 60 minutos y escribe el resultado en un MD. Se aprueba si no hubo OOM-kill (`docker inspect` no muestra `OOMKilled: true`), no se usó swap y `MemAvailable` nunca bajó de 500 MB. Si no se aprueba, se anota y se pasa a la opción C.
- [ ] **Step 7: Prueba de caos en producción.** `caos_consumidor.sh` para los dos logs; los resultados se versionan.
- [ ] **Step 8: Commit.** `feat: clúster de producción en Oracle y compuerta de memoria`

---

### Task 8: Medición de la tasa del stream

**Files:**
- Create: `pruebas/carga/medir_tasa.py`
- Result: `pruebas/resultados/AAAA-MM-DD-tasa.csv` y `...-tasa-resumen.md`

**Interfaces:**
- Consumes: `cargar_logs` (Tarea 2).
- Produces: `medir(logs: dict[str, CTLog], minutos: int) -> list[dict]`, con filas `{minuto, log_id, tree_size, delta, eventos_por_segundo}`, y `resumen(filas) -> dict[log_id, {media, mediana, p95, minimo}]`.

- [ ] **Step 1: Test de `resumen`** con filas sintéticas: para los deltas por minuto `[60, 120, 180]` debe dar media 2.0, mediana 2.0 y mínimo 1.0 eventos por segundo.
- [ ] **Step 2: Implementar.** Muestrea `tree_size()` de cada log cada 60 s. Un log que no creció en ese minuto queda con delta 0 (no se descarta). Correr el test.
- [ ] **Step 3: Medir 60 minutos** en la VM (o en la Mac si la VM no está lista), dos veces: una en horario de mucha actividad (mediodía, día hábil) y otra de poca (madrugada). Se versionan el CSV y el resumen.
- [ ] **Step 4: Commit.** `feat: medición de eventos por segundo`

---

### Task 9: README de la etapa 1 y documentos de la etapa 2

**Files:**
- Modify: `README.md` (se reescribe; la versión GDELT/Bluesky queda en el historial de git)
- Create: `docs/arquitectura.md`

- [ ] **Step 1: Claude redacta en `README.md`** estas secciones, con los datos de la Tarea 8 y del spec:
  - Selección del stream y por qué CT, con la tabla de logs medidos.
  - Enlaces a APIs y documentación: log list, static-ct-api, RFC 6962 y los 2 logs.
  - Origen y autoría: operadores de los logs, CAs y licencias.
  - Diccionario de datos: los 17 atributos del `Event`, más tipo, origen (hoja, certificado o calculado) y ejemplo con un dominio ficticio.
  - Variables cuantitativas y cualitativas.
  - Texto no estructurado: el nombre de dominio como texto, con tokens, punycode y homoglifos.
  - Series temporales: `log_timestamp`, `not_before` e `ingest_ts`.
  - Caudal medido: media, mediana, p95 y mínimo por log.
  - Limitaciones.
- [ ] **Step 2 [André]: escribe en `README.md`:**
  - El **planteamiento**: el paraguas "La huella digital del dinero público" y los 3 entregables.
  - Las **consideraciones éticas** (base: spec, sección 7).
  - La revisión final de todo el README.

  Claude solo comenta.
- [ ] **Step 3: Claude redacta `docs/arquitectura.md`:**
  - Un diagrama mermaid del flujo: logs → workers → Cassandra (3 nodos) → jobs → Neo4j (bajo demanda) → JSON.
  - El modelo de tablas con sus claves.
  - Los roles y permisos.
  - El texto CAP del spec (secciones 5.2 y 5.4).
  - La sección "Honestidad técnica" sobre los 3 nodos en un solo servidor.
  - Enlaces a los resultados de las tareas 6 a 8.
- [ ] **Step 4: Commit.** `docs: README etapa 1 para CT y arquitectura de la etapa 2`
- [ ] **Step 5 [André]:** fusiona en `main` a más tardar el lunes 23 a las 15:00, aunque falte algo; lo que falte se queda en la rama. Crea la etiqueta `entrega-2` (la etapa 1 vieja queda en `entrega-1`, commit 329d750) y verifica en GitHub que se ven el README, `infra/` y `pruebas/resultados/`.

---

## Planes siguientes (hoja de ruta, se escriben al cerrar este)

| Plan | Contenido | Partes de André |
|---|---|---|
| 2. Detector y señales | `deteccion/` (tokens, homoglifos, distancia, plataformas de *hosting*, marcas cortas), escritura en `senales` y `gob_mx` desde el consumidor, `marcas.yaml`, validación (feeds + mutaciones sintéticas, precisión en los primeros K) | Pesos, umbral y lectura de la validación |
| 3. Datos estáticos y grafo | Descarga y limpieza de la 69-B y CompraNet (~10 columnas), mapa de dependencias a `gob.mx`, carga a Neo4j, WCC con exclusión de plataformas, ciclo de solo lectura | Mapa de dependencias y filtro de contratos de TI |
| 4. Análisis y publicación | `agregados_hora` (job horario), `nodetool repair` diario, métricas de disco y de edad del dato más viejo, las 5 consultas, mapa por estado, export de `agregados.json`, pruebas de carga y de caída de un nodo, trazabilidad, README de las etapas 2 a 5 | Las 5 consultas, los hallazgos y la presentación |
