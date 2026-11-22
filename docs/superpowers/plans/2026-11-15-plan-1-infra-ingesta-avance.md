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
- Todo corre con Docker Compose: un perfil de desarrollo para la Mac (1 nodo) y uno de producción para la VM (3 nodos, con Neo4j bajo demanda). La VM iba a ser de Oracle; quedó en Azure for Students (ver la Tarea 7).

**Tech Stack:** Python 3.12, uv, httpx, cryptography, cassandra-driver (o scylla-driver si falla en arm64), tldextract, pytest, Docker Compose, Cassandra 5.0.9, Neo4j 5.26 Community + GDS.

**Spec:** `docs/superpowers/specs/2026-11-15-huella-digital-design.md` (secciones 3, 4, 5.1, 5.2, 5.6, 5.8, 5.9 y 7).

## Global Constraints

- **Reparto del trabajo:** Claude hace la plomería y explica cada pieza al terminarla. André escribe y decide lo que tiene criterio. Las tareas o pasos marcados **[André]** no los escribe Claude.
- **Parada de revisión:** al cerrar cada tarea, Claude resume en 5 líneas o menos qué hace la pieza y cómo se probó. Según D5, la parada no bloquea (ver las reglas del encabezado).
- **Valores esperados:** si un valor esperado del plan no coincide con los datos reales, se detiene la tarea y se reporta con evidencia. Nunca se cambia el código para forzar el número.
- **Verificación:** cada paso que corre un comando dice qué salida espera. Los pasos de más de 10 minutos corren en segundo plano con un criterio de éxito. Antes del merge hay una revisión final de toda la rama con la Review Focus.
- **Decisiones de André** (detalle en `docs/investigacion/2026-11-16-revision-pre-ejecucion.md`):
  - D1-D3 (región, forma de la VM y qué hacer si no hay capacidad): sin efecto. André pospuso Oracle el 16-nov, Oracle rechazó su tarjeta el 18-nov y la VM se creó el 21-nov en Azure for Students: una `Standard_B4ps_v2` (4 vCPU ARM64 *burstable* y 16 GB) en `northcentralus`, con la guía en `infra/azure.md`.
  - D4 (correo al profesor y alcance si no contesta): pendiente.
  - D5 (ejecución): executing-plans, paradas no bloqueantes y sin worktree (recomendación aceptada el 16-nov).
  - D6 (push y merge): pendiente; hasta que André lo confirme no hay push.
  - D7-D11 (aceptadas el 16-nov):
    - D7: perfil de memoria medido (1024M de heap, 512M directa, 2304m de tope) en dev y en prod.
    - D8: `por_dominio` con una fila por certificado y dominio registrado. Se mide la partición más grande; si pasa de ~100 MB, se parte por hora.
    - D9: sin tabla `certificates`.
    - D10: lote UNLOGGED de una sola partición para `entradas`.
    - D11: `conteos_bucket` y `gob_mx` desde el Plan 1, con valores absolutos y sin `counter`.
  - D8b (aceptada el 16-nov, opción a): el umbral de ~100 MB se compara con el fragmento de la partición en cada SSTable (~1 h con TWCS), que es lo que Cassandra procesa de una vez. El tamaño de un día se documenta en el README. La alarma `partition_size_warn_threshold: 100MiB` queda encendida en el Dockerfile; si en la VM un fragmento pasa de ~100 MB o las lecturas del dominio caliente se vuelven lentas, se parte por hora (migración `002`).
  - D14 (aceptada el 16-nov, opción A): se conserva Elephant, con Monument comentado como respaldo y ya leído con nuestro código. André pidió dejar claro qué implica cambiar: el procedimiento está en el spec §5.1 y sirve también para agregar los shards 2027h2.
  - D12 (aceptada el 16-nov; **cambiada el 21-nov por André: se demuestra contra el Neo4j de la VM**, ver Tarea 7b; no hay servicio en `compose.dev.yml`). Texto original: Neo4j con control de accesos se demuestra en la Mac en una Tarea 7b nueva (2-3 h): imagen propia con GDS fijado, servicio en `compose.dev.yml` con contraseña y modo solo lectura, esquema y `test_neo4j_acceso.py`. En la Mac, Neo4j y Cassandra se prenden por turnos. La tarea se escribe en este plan al empezarla, a partir del cambio [28] de la revisión y del spike en `docs/investigacion/spikes/spike-neo4j-gds/`.
  - D13 (aceptada el 16-nov, opción c; **hecha el 21-nov en la VM**, Tarea 7 Step 4b, con `status`, `ring`, `describering`, `tablestats` y `getendpoints`): el sharding se demuestra con un keyspace `demo` de RF 2 y ~10,000 filas reales de `por_dominio`, más `status`, `ring`, `describering` y `getendpoints` (Tarea 7, Step 4b; sin VM, en la demo de 3 nodos del plan B). La caída de un nodo (~10 min con ingesta real) entra en el Plan 1 si hay VM antes del sábado 21; si no, pasa a la etapa 3. **Hecha el 22-nov en la VM** (Tarea 7 Step 6c).
  - D6 (aceptada el 17-nov, opción a): la rama `ct-infra-ingesta` se sube a GitHub al cerrar cada tarea, sin etiqueta, y tiene un PR en borrador hacia `main`. Las etiquetas marcan entregas: `entrega-1` sobre `329d750` (la etapa 1 de GDELT y Bluesky) y `entrega-2` sobre el merge. El merge es normal (sin squash) en cuanto cierre el Plan 1, a más tardar el lunes 23 a las 15:00, aunque el profesor no haya contestado.
  - D20 (decidida el 17-nov por André): el tablero de solo agregados en datosmexico.org es parte del proyecto y tiene que estar completo, con gráficas y mapa por estado, para la presentación final (~7-dic, por confirmar). D19 se replantea con el tablero adentro: no se recortan el JSON ni el mapa. Falta decidir en qué repo se construye y cómo le llega el JSON.
  - D15-D17 (supresión, divulgación y alcance de "cero contacto"): antes de la Tarea 9, Step 2. D18 (procesamiento distribuido): antes de la Tarea 9, Step 3. D19 (recortes de los Planes 2-4): al cerrar el Plan 1.
  - Los cambios pendientes de la revisión se aplican antes de la tarea que los usa (lista en cada tarea).
- **Python 3.12**, administrado con `uv` y `pyproject.toml`. Sin `sudo` en la Mac.
- **Logs:**
  - `elephant2027h1` (RFC 6962): `https://elephant2027h1.ct.sectigo.com/`
  - `parcelyard2027h1` (tiled): `https://storage.googleapis.com/parcelyard2027h1.prod.certificate.transparency.goog/`
  - Ambos se definen en `ingesta/config.yaml`.
- **User-Agent:** `huella-digital-bdnr/0.1 (proyecto academico ITAM)`.
- **Cassandra:** imagen `cassandra:5.0.9` con el snitch `GossipingPropertyFileSnitch` fijado en el Dockerfile. Keyspace `ct` con `NetworkTopologyStrategy`, `dc1` = RF (1 en dev, 3 en prod). Escrituras y lecturas con `LOCAL_QUORUM`.
- **Tablas con TTL:** `default_time_to_live = 86400`, `TimeWindowCompactionStrategy` con ventanas de 1 hora y `gc_grace_seconds = 10800`. En dev, TTL de 7200 y gc_grace de 3600.
- **Memoria (D7):** cada nodo de Cassandra con `MAX_HEAP_SIZE=1024M` (sin `HEAP_NEWSIZE`), `MAX_DIRECT_MEMORY_SIZE=512M`, `mem_limit` y `memswap_limit` de `2304m` y `concurrent_compactors: 1`, en dev y en prod. Neo4j con heap de 1.5G, pagecache de 512M, `mem_limit: 2.5g` y profile `analisis`.
- **Red:** los puertos 9042, 7474 y 7687 se publican solo en `127.0.0.1`.
- **Secretos y conexión:**
  - Un `.env` por máquina en la raíz, que no se versiona (`.env.example` sí). Lleva `COMPOSE_FILE`, `CASS_HOSTS`, `CASS_PORT`, las 4 `CASS_*_PASS` y `NEO4J_PASS`. `infra/generar_env.sh` lo crea con contraseñas de `openssl rand -hex 24`.
  - Compose corre siempre desde la raíz y sin `-f`. Python corre con `uv run --env-file .env` y lee con `os.environ[...]`.
  - Cada servicio recibe solo su secreto con `${VAR:?}`, nunca con `env_file`.
  - Ningún healthcheck, comando ni archivo versionado lleva usuario o contraseña. Nunca se versiona un `docker inspect` completo ni `docker compose config` sin `--no-interpolate`.
- **Tiempo:** UTC con zona en todo: `datetime.fromtimestamp(ms / 1000, tz=timezone.utc)`, `not_valid_*_utc` y `datetime.now(timezone.utc)`. Ninguna clave de Cassandra sale de `ingest_ts`. Nunca se escribe con `USING TIMESTAMP` tomado del log, porque rompería la limpieza por ventanas de TWCS. El driver devuelve los `timestamp` sin zona y en UTC: antes de restarlos o compararlos con un valor con zona, se usa `.replace(tzinfo=timezone.utc)`, nunca `astimezone()` sobre un valor sin zona (lo tomaría como hora local). Los atrasos se miden con `time.monotonic()`.
- **Escrituras:** las filas de `entradas` de un bloque van en un lote UNLOGGED de una sola partición; lo demás, con inserciones individuales asíncronas. Valores vacíos como UNSET, colecciones `frozen` y hashes y serial en `blob`.
- **Ética:** nunca se resuelven ni se visitan los dominios del stream. Ningún archivo versionado contiene dominios con señal.
- **Commits:** en la branch `ct-infra-ingesta`, creada desde `diseno-ct`. El push y el PR los decide André (D6); la recomendación es push al cerrar cada tarea, PR en borrador desde la Tarea 1 y merge a `main` a más tardar el lunes 23 a las 15:00. Todos los commits, pushes y PR van **solo con la firma de André** (`butronand-png`): sin `Co-Authored-By`, sin "Generated with Claude Code" y sin ninguna otra atribución a Claude.

## Calendario y ruta crítica

La Entrega 2 vence el **lunes 23-nov a las 17:30** y cuenta lo que esté en `main`.

| Día | Claude | André |
|---|---|---|
| Lun 16 (feriado) | Tareas 1 y 2 | D1-D6; Tarea 0 cuando pueda |
| Mar 17 | Tarea 8 en la Mac (con `caffeinate -i`, mediodía y madrugada) y Tarea 3 | D7-D11 antes de la Tarea 3 |
| Mié 18 | Tareas 4 y 5 | **Límite para crear la cuenta de Oracle.** A las 20:00 se decide la capacidad (D3). Ese día Oracle rechazó la tarjeta; la VM salió en Azure el sábado 21 |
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
5. **El log no crece** (STH congelado, como Nimbus o Tiger en la medición). El worker espera `poll_seconds` sin reintentar en bucle ni registrar errores, y a los 30 minutos emite un WARN `log_congelado`. Lo prueba la Tarea 5 (`test_log_sin_crecer_no_hace_trabajo` y `test_aviso_log_congelado`).
6. **El worker se atasca** (un error que se repite en el mismo bloque). Sin avance en 15 minutos con lag mayor a 0, emite un WARN `worker_atascado`. Lo prueba la Tarea 5 (`test_aviso_worker_atascado`).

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
ingesta/conexion.py        conectar(usuario, password, hosts, port)
ingesta/verificador.py     huecos, procesar_bucket y CLI --continuo (conteos_bucket)
ingesta/consumidor.py      Worker y CLI `python -m ingesta.consumidor`
ingesta/config.yaml
datos/estaticos/psl.dat    copia fija de la Public Suffix List
infra/compose.dev.yml, infra/compose.yml
infra/cassandra/Dockerfile
infra/consumidor/Dockerfile
infra/cql/001_ingesta.cql  migraciones numeradas (el keyspace y los roles los crea init_db)
infra/init_db.py           aplica keyspace, migraciones y roles con RF y TTL configurables
infra/generar_env.sh       crea .env con contraseñas aleatorias
infra/neo4j/verificar_gds.cypher
infra/azure.md             guía para crear la VM (iba a ser infra/oracle.md) y para operarla
infra/demo_sharding.py     keyspace demo de RF 2 para ver el sharding (D13)
pruebas/fixtures/          tile y get-entries reales (Tarea 1)
pruebas/unit/              tests sin red ni base
pruebas/integracion/       tests contra Cassandra dev (marcador `integration`)
pruebas/recuperacion/caos_consumidor.sh, caida_nodo.py
pruebas/carga/medir_tasa.py, muestrear_capacidad.sh, resumir_capacidad.py
pruebas/resultados/        CSV y MD con fecha
docs/arquitectura.md       diagrama mermaid + CAP + control de accesos
README.md                  etapa 1 reescrita
```

---

### Task 0: Cuenta de Oracle y correo al profesor (en paralelo con las Tareas 1 a 6)

**Resultado:** Oracle rechazó la tarjeta de André el 18-nov. La VM se creó el 21-nov en Azure for Students, y lo que pedían los Steps 1 y 2 quedó en `infra/azure.md` (cuenta, VM, puerto 22 solo para la IP de André y alertas de presupuesto al 50, 75 y 90 % del crédito de US$100). El correo del Step 3 sigue pendiente con D4.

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
- Create: `infra/cassandra/Dockerfile`, `infra/compose.dev.yml`, `infra/cql/001_ingesta.cql`, `infra/init_db.py`, `infra/generar_env.sh`, `ingesta/conexion.py`
- Modify: `.env.example`, `.gitignore`
- Test: `pruebas/integracion/conftest.py`, `pruebas/integracion/test_roles.py`, `pruebas/integracion/test_esquema.py`

**Interfaces:**
- Produces:
  - El keyspace `ct` con las tablas del Plan 1: `entradas`, `por_dominio`, `gob_mx`, `conteos_bucket`, `checkpoints` y `migraciones` (spec, tabla de 5.2). `senales` se crea en el Plan 2 con su propia migración.
  - Los roles `admin_huella` (superusuario), `ingestor`, `analista` y `ct_admin`, con contraseñas en `.env` bajo `CASS_ADMIN_PASS`, `CASS_INGESTOR_PASS`, `CASS_ANALISTA_PASS` y `CASS_CTADMIN_PASS`.
  - `conectar(usuario: str, password: str, hosts: list[str] | None = None, port: int | None = None) -> Session` en `ingesta/conexion.py`. Si no se pasan, lee `CASS_HOSTS` (separados por coma) y `CASS_PORT`. El perfil por defecto usa `LOCAL_QUORUM`. Si el único host es `127.0.0.1`, usa `WhiteListRoundRobinPolicy`, para que el driver no intente las IPs internas de los contenedores.
  - `uv run --env-file .env python infra/init_db.py --rf {1|3} [--ttl 86400] [--gc-grace 10800]`.
  - Las fixtures de integración `sesion_admin`, `sesion_ingestor` y `sesion_analista`.

- [ ] **Step 1: Dockerfile.** Es el que probó la revisión. `-E` es obligatorio, porque en BRE `#?` es literal. La guarda exige que cada línea aparezca exactamente una vez, porque 5.0.9 acepta claves duplicadas y se queda con la última.

```dockerfile
FROM cassandra:5.0.9
RUN set -eux; y=/etc/cassandra/cassandra.yaml; \
    sed -i -E \
      -e 's/^authenticator:.*/authenticator: PasswordAuthenticator/' \
      -e 's/^authorizer:.*/authorizer: CassandraAuthorizer/' \
      -e 's/^endpoint_snitch:.*/endpoint_snitch: GossipingPropertyFileSnitch/' \
      -e 's/^#?[[:space:]]*concurrent_compactors:.*/concurrent_compactors: 1/' \
      -e 's/^#?[[:space:]]*commitlog_total_space:.*/commitlog_total_space: 1024MiB/' \
      -e 's/^#?[[:space:]]*file_cache_size:.*/file_cache_size: 64MiB/' \
      -e 's/^#?[[:space:]]*networking_cache_size:.*/networking_cache_size: 64MiB/' \
      "$y"; \
    for l in 'authenticator: PasswordAuthenticator' 'authorizer: CassandraAuthorizer' \
             'endpoint_snitch: GossipingPropertyFileSnitch' 'concurrent_compactors: 1' \
             'commitlog_total_space: 1024MiB' 'file_cache_size: 64MiB' 'networking_cache_size: 64MiB'; do \
      test "$(grep -cx "$l" "$y")" -eq 1; \
    done
```

- [ ] **Step 2: Secretos y `compose.dev.yml`.**
  - `.env.example` con `COMPOSE_FILE=infra/compose.dev.yml`, `CASS_HOSTS=127.0.0.1`, `CASS_PORT=9042` y las 4 `CASS_*_PASS` vacías.
  - `infra/generar_env.sh` copia `.env.example` a `.env` y llena cada `*_PASS` vacía con `openssl rand -hex 24`. No sobrescribe un `.env` que ya exista y nunca imprime las contraseñas.
  - `.gitignore`: agregar `*.key`, `*.pem`, `id_*`, `datos/privado/` y `datos/descargas/`.
  - `compose.dev.yml` con `name: huella` y un servicio `cassandra`:
    - construido con `./cassandra` e imagen `huella-cassandra:5.0.9`;
    - `MAX_HEAP_SIZE=1024M`, `MAX_DIRECT_MEMORY_SIZE=512M`, `mem_limit` y `memswap_limit` de `2304m` y `stop_grace_period: 60s`;
    - el puerto `127.0.0.1:9042:9042` y el volumen con nombre `cassandra-datos`;
    - el healthcheck `["CMD-SHELL", "bash -c '</dev/tcp/127.0.0.1/9042' || exit 1"]`, con interval 15s, timeout 5s, retries 4, start_period 300s y start_interval 3s. Va con bash porque el `/bin/sh` de la imagen no trae `/dev/tcp`. Sin nodetool ni cqlsh con usuario.

  Run: `infra/generar_env.sh && docker compose up -d --build --wait`
  Expected: termina con código 0 y `docker compose ps` muestra el servicio `healthy`.

  Run: `docker compose exec cassandra nodetool status` y `docker compose exec cassandra sh -c "tr '\0' '\n' < /proc/1/cmdline | grep -E 'Xmx|MaxDirectMemorySize'"`
  Expected: `Datacenter: dc1` con el nodo `UN`, `-Xmx1024M` y `-XX:MaxDirectMemorySize=512M`.

- [ ] **Step 3: Tests de integración que fallan.** `pruebas/integracion/conftest.py` crea las sesiones con `conectar()` y las contraseñas de `.env`; si falta una variable, falla con un mensaje claro.

```python
# pruebas/integracion/test_roles.py
def test_analista_no_puede_escribir(sesion_analista):
    with pytest.raises(Unauthorized):
        sesion_analista.execute("INSERT INTO ct.checkpoints (log_id, next_index) VALUES ('x', 1)")

def test_ingestor_escribe_y_lee(sesion_ingestor):
    sesion_ingestor.execute("INSERT INTO ct.checkpoints (log_id, next_index) VALUES ('t', 1)")
    assert sesion_ingestor.execute("SELECT next_index FROM ct.checkpoints WHERE log_id='t'").one().next_index == 1

def test_usuario_por_defecto_desactivado():
    with pytest.raises(NoHostAvailable):
        conectar("cassandra", "cassandra")

def test_init_db_es_idempotente():   # una segunda corrida termina sin errores
    assert subprocess.run(INIT_DB_DEV).returncode == 0

# pruebas/integracion/test_esquema.py
def test_datacenter_es_dc1(sesion_admin): ...                # SELECT data_center FROM system.local == "dc1"
def test_tablas_del_plan_1(sesion_admin): ...                # {entradas, por_dominio, gob_mx, conteos_bucket, checkpoints, migraciones}
def test_sin_tabla_certificates(sesion_admin): ...           # D9
def test_tablas_con_ttl_usan_twcs(sesion_admin): ...         # entradas y por_dominio: TTL > 0, TWCS de 1 h y el gc_grace configurado
def test_tablas_permanentes_sin_ttl(sesion_admin): ...       # gob_mx y conteos_bucket: TTL 0 y UCS
def test_por_dominio_ordena_por_not_before_desc(sesion_admin): ...
```

  Run: `uv run --env-file .env pytest -m integration pruebas/integracion -v`
  Expected: fallan porque todavía no existen los roles ni el keyspace.

- [ ] **Step 4: `infra/cql/001_ingesta.cql`.** Las tablas del spec (tabla de 5.2), sin el keyspace (lo crea `init_db.py` con el RF del argumento):
  - `entradas ((log_id text, bucket int), idx bigint)`, con `bucket = idx // 65536`. Columnas: el resto de los campos de `Event`, con `tbs_sha256`, `spki_sha256` y `serial` en `blob`, `sans frozen<list<text>>` y los tiempos como `timestamp`.
  - `por_dominio ((dominio_registrado text), not_before timestamp, tbs_sha256 blob)`, con `CLUSTERING ORDER BY (not_before DESC, tbs_sha256 ASC)` y las columnas `fqdns frozen<list<text>>`, `log_id`, `idx` y `log_timestamp`.
  - `entradas` y `por_dominio` con `default_time_to_live = 86400`, TWCS de 1 hora y `gc_grace_seconds = 10800`.
  - `gob_mx ((dominio_registrado text), fqdn text, tbs_sha256 blob)` y `conteos_bucket ((log_id text), bucket int)`, sin TTL y con UCS, con las columnas del spec. `por_emisor_tipo` es `frozen<map<text, int>>`.
  - `checkpoints (log_id text PRIMARY KEY, next_index bigint, tree_size bigint, actualizado timestamp, inicio bigint)`.
  - `migraciones (nombre text PRIMARY KEY, aplicada timestamp)` la crea `init_db.py` antes de aplicar los archivos.
- [ ] **Step 5: `infra/init_db.py`.** Corre en este orden:
  1. Intenta entrar como `admin_huella`. Si entra, salta al paso 7.
  2. Entra como `cassandra/cassandra`, con reintentos cada 2 s hasta 180 s. Si responde que `cassandra` no tiene permiso de entrar, aborta con el mensaje "revisa CASS_ADMIN_PASS".
  3. Verifica que `SELECT data_center FROM system.local` dé `dc1`; si no, aborta.
  4. `ALTER KEYSPACE system_auth` con `NetworkTopologyStrategy` y el RF dado.
  5. Si el RF es mayor a 1, lee `SELECT * FROM system_auth.roles WHERE role='cassandra'` con consistencia ALL, con hasta 5 intentos. Si falla, sale pidiendo que se corra el repair y se repita `init_db`.
  6. `CREATE ROLE IF NOT EXISTS admin_huella` (SUPERUSER, LOGIN) con la contraseña como parámetro, y reconecta como `admin_huella`.
  7. `ALTER ROLE cassandra WITH SUPERUSER = false AND LOGIN = false`, sin `except` amplio (repetirlo no da error).
  8. Crea el keyspace `ct` (y le aplica el RF con `ALTER`), crea `migraciones`, aplica en orden los `NNN_*.cql` pendientes y los registra.
  9. Aplica `--ttl` y `--gc-grace` con `ALTER TABLE` a cada tabla de `ct` con TTL mayor a 0.
  10. Crea o actualiza los roles `ingestor`, `analista` y `ct_admin` con sus contraseñas como parámetro, y aplica los grants:
      - `ingestor`: MODIFY y SELECT en `ct`;
      - `analista`: SELECT en `ct`;
      - `ct_admin`: ALL PERMISSIONS en `ct`.
  11. Verifica que existan todas las tablas definidas en los archivos de migración. Si el RF es mayor a 1, imprime el recordatorio `nodetool repair -full system_auth`.
- [ ] **Step 6: Aplicar y verificar.**

  Run: `uv run --env-file .env python infra/init_db.py --rf 1 --ttl 7200 --gc-grace 3600`
  Expected: termina con código 0 e imprime las migraciones aplicadas.

  Run: `uv run --env-file .env pytest -m integration pruebas/integracion -v`
  Expected: todos pasan.

  Run (2 minutos después): `docker compose up -d` y `docker compose ps`
  Expected: código 0 y el servicio sigue `healthy`. Así se comprueba que el healthcheck no depende del usuario que `init_db` desactivó.

  Si `import cassandra` falla en Python 3.12, se cambia la dependencia a `scylla-driver` (expone el mismo módulo `cassandra`) y se anota en el commit.
- [ ] **Step 7: Commit.** `feat: cassandra dev con esquema, roles y autenticación`

---

### Task 4: Dominios y capa de almacenamiento

**Files:**
- Create: `ingesta/dominios.py`, `datos/estaticos/psl.dat`, `ingesta/store.py`
- Modify: `pyproject.toml` (`idna` como dependencia explícita), `pruebas/integracion/conftest.py` (fixtures `store`, `log_prueba` y `eventos_del_fixture`)
- Test: `pruebas/unit/test_dominios.py`, `pruebas/integracion/test_store.py`

**Interfaces:**
- Consumes: `Event` (Tarea 1), `conectar` y el esquema (Tarea 3).
- Produces:
  - `normalizar_san(s: str) -> str | None`. Nunca lanza (cambio [4]):
    - aplica `strip().lower()` y quita el `*.` inicial y el punto final;
    - devuelve `None` si queda vacío o si `ipaddress` lo acepta como IP;
    - si no es ASCII, usa `idna.encode(s, uts46=True)` dentro de `try/except` y devuelve `None` si falla; si ya es ASCII, no lo pasa por idna;
    - exige 253 caracteres o menos y que cada etiqueta cumpla `^[a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?$`.
  - `dominio_registrado(fqdn: str) -> str | None`: usa tldextract con `psl.dat` local y sin red, y devuelve `None` si tldextract da `''` (por ejemplo `vercel.app`, `github.io`, `gob.mx`, `localhost` o una IP).
  - `Store(session, concurrencia: int = 64)` con:
    - `write_block(events: list[Event]) -> dict[str, int]`, que devuelve las filas escritas por tabla y el conteo `sin_dominio_registrado`:
      - escribe en `entradas` con un lote UNLOGGED por partición `(log_id, bucket)` (D10);
      - en `por_dominio`, una fila por cada dominio registrado distinto del certificado, con clave `((dominio_registrado), not_before, tbs_sha256)` (D8);
      - en `gob_mx`, una fila por cada SAN que sea `gob.mx` o termine en `.gob.mx` (D11);
      - los eventos con `parse_error` solo van a `entradas`;
      - nunca escribe una clave vacía o nula: un SAN sin dominio registrado no genera fila en `por_dominio`, pero el evento sí va a `entradas`. Si la derivación de dominios de un evento falla, solo se omiten sus filas de `por_dominio`;
      - los valores vacíos van como UNSET; los hashes hex y el serial se convierten a bytes;
      - espera la confirmación de **todas** las escrituras y lanza excepción ante la primera falla.
    - `get_checkpoint(log_id) -> tuple[int, int] | None`, que devuelve `(next_index, tree_size)`.
    - `save_checkpoint(log_id, next_index, tree_size) -> None`.

- [ ] **Step 1: Tests de dominios que fallan:**

```python
def test_normaliza_sans_raros():
    assert normalizar_san("*.Banorte-Pago.COM.") == "banorte-pago.com"
    assert normalizar_san("sát-devolucion.mx") == "xn--st-devolucion-3db.mx"
    assert normalizar_san("xn--st-devolucion-3db.mx") == "xn--st-devolucion-3db.mx"   # ASCII: no pasa por idna
    assert normalizar_san("192.168.0.1") is None
    assert normalizar_san("") is None
    assert normalizar_san("a..b.com") is None

def test_dominio_registrado_respeta_sufijos_mx():
    assert dominio_registrado("a.b.sat.gob.mx") == "sat.gob.mx"
    assert dominio_registrado("pago.banco.com.mx") == "banco.com.mx"
    assert dominio_registrado("sat-devolucion.vercel.app") == "sat-devolucion.vercel.app"   # vercel.app está en la sección privada de la PSL

def test_sufijo_publico_solo_no_tiene_dominio_registrado():
    for s in ("vercel.app", "github.io", "gob.mx", "localhost"):
        assert dominio_registrado(s) is None
```

- [ ] **Step 2: Implementar `dominios.py`.**
  - Descargar `https://publicsuffix.org/list/public_suffix_list.dat` a `datos/estaticos/psl.dat`. Se versiona sin editar (licencia MPL-2.0), y el mensaje del commit lleva `VERSION`, `COMMIT` y el sha256 del archivo.
  - A nivel de módulo (cambio [5]):
    - `PSL = Path(__file__).resolve().parents[1] / "datos" / "estaticos" / "psl.dat"`
    - `EXT = tldextract.TLDExtract(suffix_list_urls=(PSL.as_uri(),), cache_dir=None, fallback_to_snapshot=False, include_psl_private_domains=True)`
    - `EXT("ejemplo.com")`, para que una ruta mala falle al importar y no en la primera extracción.
  - `dominio_registrado` usa `.top_domain_under_public_suffix` (`registered_domain` está deprecado).
  - No se acepta como arreglo `fallback_to_snapshot=True` ni un `cache_dir`: con ellos, un error de ruta usaría en silencio el snapshot interno de abril de 2025 y ~11 % de los certificados quedarían con otro dominio registrado.

  Run: `uv run pytest pruebas/unit/test_dominios.py -v`
  Expected: todos pasan.
- [ ] **Step 3: Tests de integración del store que fallan** (`pruebas/integracion/test_store.py`). Cada test usa un `log_id` propio `test-<uuid8>` y borra sus filas al terminar (cambio [24]).

```python
def test_write_block_es_idempotente(store, sesion_ingestor, log_prueba):
    evs = eventos_del_fixture(log_prueba)[:10]
    store.write_block(evs); store.write_block(evs)
    n = sesion_ingestor.execute("SELECT count(*) FROM ct.entradas WHERE log_id=%s AND bucket=%s", [log_prueba, evs[0].idx // 65536]).one()[0]
    assert n == 10
    # por_dominio tampoco duplica: mismo conteo tras la segunda escritura

def test_precert_y_x509_mismo_tbs_comparten_fila(store, sesion_ingestor, log_prueba): ...   # mismo tbs_sha256 y not_before → 1 fila en por_dominio
def test_bloque_que_cruza_bucket_va_en_dos_lotes(store, sesion_ingestor, log_prueba): ...   # idx 65535 y 65536 → las 2 filas existen y ningún lote mezcla particiones
def test_gob_mx_guarda_solo_sans_de_gob_mx(store, sesion_ingestor, log_prueba): ...
def test_parse_error_solo_va_a_entradas(store, sesion_ingestor, log_prueba): ...
def test_san_de_sufijo_publico_no_genera_fila_ni_error(store, sesion_ingestor, log_prueba): ...   # *.web.app → 0 filas en por_dominio, 1 en entradas

def test_checkpoint_roundtrip(store, log_prueba):
    store.save_checkpoint(log_prueba, 512, 1000)
    assert store.get_checkpoint(log_prueba) == (512, 1000)
    assert store.get_checkpoint("no-existe") is None
```

- [ ] **Step 4: Implementar `store.py`.** Usar statements preparados y un perfil de ejecución con `ConsistencyLevel.LOCAL_QUORUM`. Para `entradas`, un `BatchStatement(batch_type=BatchType.UNLOGGED)` por partición. Para `por_dominio` y `gob_mx`, `execute_concurrent_with_args(..., concurrency=self.concurrencia, raise_on_first_error=True)`. Nunca lotes de varias particiones.

  Run: `uv run pytest pruebas/unit/test_dominios.py -v` y `uv run --env-file .env pytest -m integration pruebas/integracion/test_store.py -v`
  Expected: todos pasan.
- [ ] **Step 5: Partición caliente (D8), en dev y antes de la Tarea 7.** Con los consumidores en la punta al menos 1 h (para que cierre una ventana de TWCS), correr `docker compose exec -T cassandra nodetool tablehistograms ct por_dominio`. `tablehistograms` mide por SSTable: el Max es el fragmento de 1 h del dominio más caliente, y la partición de un día mide aproximadamente Max × 24. Los dos números van a `pruebas/resultados/AAAA-MM-DD-particion-por-dominio.md`. Según D8b, el umbral de ~100 MB se compara con el Max (el fragmento de 1 h) y el tamaño de un día solo se documenta. Si el Max pasa de ~100 MB, antes de la Tarea 7 va una migración `002` que parte `por_dominio` por hora de `not_before`, con sus cambios en `store.py` y `test_esquema.py`. En la Tarea 7 se repite la medición en la VM.
- [ ] **Step 6: Commit.** `feat: normalización de dominios y store de Cassandra`

---

### Task 5: Worker del consumidor con checkpoints

**Files:**
- Create: `ingesta/consumidor.py`, `infra/consumidor/Dockerfile`, `.dockerignore`
- Modify: `ingesta/store.py` (`crear_checkpoint`), `infra/compose.dev.yml` (servicios `consumidor-<log_id>`), `ingesta/config.yaml` (Monument comentado como respaldo)
- Test: `pruebas/unit/test_consumidor.py`, `pruebas/integracion/test_store.py` (checkpoint que no se pisa)

**Interfaces:**
- Consumes: `CTLog` (Tarea 2), `Store` (Tarea 4), `to_event` (Tarea 1) y `conectar` (Tarea 3).
- Produces:
  - `Store.crear_checkpoint(log_id, next_index, tree_size) -> bool`: `INSERT … IF NOT EXISTS` con `inicio = next_index`. Devuelve si se creó; nunca pisa uno existente.
  - `SinCheckpoint(Exception)`.
  - `Worker(log: CTLog, store, *, poll_seconds: float = 5, backoff_max: float = 60, aviso_congelado_s: float = 1800, aviso_atascado_s: float = 900, reloj=time.monotonic)`. Sin `inicio`: si el log no tiene checkpoint, `run_once()` lanza `SinCheckpoint` (cambio [23]).
  - `Worker.run_once() -> int`: procesa como máximo un bloque y devuelve cuántas entradas confirmó. Solo consulta `tree_size()` cuando alcanza el último conocido (cambio [25]).
  - `Worker.run_forever(stop: threading.Event) -> None`.
  - CLI: `python -m ingesta.consumidor --log <id>` (sale con código 2 si falta el checkpoint) y `--crear-checkpoint punta|N`, que se usa una sola vez: `docker compose run --rm consumidor-<id> --log <id> --crear-checkpoint punta`. `punta` alinea a 256 hacia abajo. Compose nunca pasa `--crear-checkpoint`.

- [ ] **Step 1: Tests que fallan.** Usan `FakeLog`, que sirve listas de `RawEntry` sintéticas, y `FakeStore`, que guarda en memoria y puede lanzar en la llamada N:

```python
def test_avanza_checkpoint_tras_bloque(): ...                         # 256 entradas → checkpoint 256, run_once() == 256
def test_reanuda_desde_checkpoint(): ...                              # checkpoint previo 512 → el primer fetch pide start=512
def test_respuesta_parcial_avanza_solo_lo_recibido(): ...             # fetch devuelve 4 → checkpoint start+4
def test_falla_de_escritura_no_mueve_checkpoint(): ...                # write_block lanza → checkpoint igual y la siguiente corrida reescribe el mismo bloque
def test_log_sin_crecer_no_hace_trabajo(): ...                        # tree_size == next_index → run_once() == 0 y fetch no se llama
def test_indices_no_contiguos_detienen_el_bloque(): ...               # fetch devuelve idx 10,11,13 → solo confirma 10 y 11
def test_sin_checkpoint_lanza(): ...                                  # SinCheckpoint, nunca salta a la punta
def test_tree_size_solo_se_consulta_al_alcanzar_el_conocido(): ...    # tree 1024 y checkpoint 0 → 4 bloques con una sola consulta
def test_bloque_con_entrada_corrupta_avanza_checkpoint(): ...         # DER basura → parse_error y el checkpoint avanza
def test_error_transitorio_hace_backoff_y_reintenta(): ...            # 2 errores de red → esperas 1 y 2 s (más jitter) y luego avanza
def test_error_determinista_se_registra_y_no_avanza(): ...            # InvalidRequest → ERROR con desde y hasta, espera backoff_max y no salta el bloque
def test_aviso_log_congelado(): ...                                   # tree_size igual 30 min → WARN log_congelado
def test_aviso_worker_atascado(): ...                                 # sin avance 15 min con lag > 0 → WARN worker_atascado
def test_cli_sin_checkpoint_sale_con_codigo_2(): ...
```

- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest pruebas/unit/test_consumidor.py -v`
- [ ] **Step 3: Implementar.**
  - `run_once` hace: lee el checkpoint (una vez) → `tree_size()` solo si alcanzó el último conocido → `fetch(next, tree_size)` → recorta en el primer índice no contiguo → `to_event` → `store.write_block` → `save_checkpoint(next + n, tree_size)`.
  - `run_forever` clasifica los errores (cambio [4]):
    - transitorios (red, HTTP 429/5xx, WriteTimeout, ReadTimeout, Unavailable, OperationTimedOut, NoHostAvailable): espera exponencial de 1 a `backoff_max` s con jitter y un WARN con `errores_consecutivos`;
    - deterministas (cualquier otro): ERROR con el evento, el tipo y el rango `desde`/`hasta`; espera `backoff_max` y no salta el bloque;
    - `SinCheckpoint` se propaga.
  - Cuando `run_once` devuelve 0, duerme `poll_seconds`. Responde a SIGTERM terminando el bloque en curso.
  - Después de cada bloque registra una línea JSON a stdout: `{"log_id","next_index","tree_size","lag","entradas","parse_errors","por_dominio","gob_mx","sin_dominio_registrado","segundos"}`.
- [ ] **Step 4: Correr y ver que pasan.** Expected: todos pasan, y también la suite completa.
- [ ] **Step 5: Imagen y servicios de Compose.**
  - `infra/consumidor/Dockerfile`: `python:3.12-slim`, uv 0.9.26 y `uv sync --frozen --no-install-project --no-dev`, con la raíz del repo como contexto. `.dockerignore` con `.env`, `.venv`, `.git` y `.superpowers`.
  - En `compose.dev.yml`, un servicio `consumidor-<log_id>` por log: `init: true`, `restart: unless-stopped`, `depends_on` con `cassandra` sano, `mem_limit: 384m`, `CASS_HOSTS=cassandra`, `CASS_USUARIO=ingestor` y `CASS_PASSWORD=${CASS_INGESTOR_PASS:?}`. El comando es `--log <log_id>`.
- [ ] **Step 6: Correr de verdad en dev.**
  1. `docker compose run --rm consumidor-<id> --log <id> --crear-checkpoint punta` para cada log.
  2. `docker compose up -d --build consumidor-elephant2027h1 consumidor-parcelyard2027h1`.
  3. Después de 10 minutos, `docker compose logs --tail 5` debe mostrar un `lag` que no crece sin límite, y `SELECT count(*) FROM ct.checkpoints` debe dar 2. Si la Mac no sostiene el ritmo, se anota el `lag`: la VM es la prueba real.
  4. Al terminar, `docker compose stop` de los consumidores: los de la Mac nunca corren al mismo tiempo que los de la VM.
- [ ] **Step 7: Commit.** `feat: worker del consumidor con checkpoints y reintentos`

---

### Task 6: Verificador continuo de cobertura y prueba de caos

**Files:**
- Create: `ingesta/verificador.py`, `pruebas/recuperacion/caos_consumidor.sh`
- Modify: `infra/compose.dev.yml` (servicio `verificador`, con `restart: unless-stopped`, `init: true` y el rol `ingestor`)
- Test: `pruebas/integracion/test_verificador.py`

**Interfaces:**
- Consumes: el esquema de `entradas`, `conteos_bucket` y `checkpoints` (Tarea 3) y el servicio de Compose del consumidor (Tarea 5).
- Produces:
  - `huecos(session, log_id: str, desde: int, hasta: int) -> list[int]`, sobre el rango semiabierto `[desde, hasta)`.
  - `procesar_bucket(session, log_id: str, bucket: int, *, inicio: int | None = None) -> dict`: lee la partición, cuenta sobre `[max(inicio, bucket·65536), (bucket+1)·65536)` y escribe una fila con valores absolutos en `conteos_bucket` (D11). Si el bucket no tiene ninguna fila (caducó o se perdió completo), no escribe nada y solo emite un WARN `bucket_sin_filas`: un TTL vencido no es un dato perdido.
  - `procesar_pendientes(session, log_id: str) -> list[int]`: procesa una sola vez cada bucket que ya quedó por debajo del checkpoint, desde `inicio`.
  - CLI: `python -m ingesta.verificador --log <id> [--desde N --hasta M] [--continuo]`. Sin `--continuo`, imprime el conteo de huecos y sale con código 1 si hay huecos. Con `--continuo`, procesa una sola vez cada bucket que ya quedó por debajo del checkpoint, y avisa si el pendiente más viejo pasa de 12 h.

- [ ] **Step 1: Tests que fallan:**

```python
def test_detecta_hueco(sesion_ingestor):
    insertar_idx(sesion_ingestor, "t-huecos", [0,1,2,3,4,6,7,8,9])
    assert huecos(sesion_ingestor, "t-huecos", 0, 10) == [5]

def test_rango_que_cruza_buckets(sesion_ingestor):
    insertar_idx(sesion_ingestor, "t-b", list(range(65530, 65540)))
    assert huecos(sesion_ingestor, "t-b", 65530, 65540) == []

def test_bucket_completo_produce_una_fila(sesion_ingestor): ...
def test_reprocesar_bucket_da_la_misma_fila(sesion_ingestor): ...
def test_bucket_incompleto_no_se_procesa(sesion_ingestor): ...      # el checkpoint todavía no lo cubre
```

- [ ] **Step 2: Implementar** leyendo partición por partición (`bucket` de `desde // 65536` a `(hasta - 1) // 65536`) y solo las columnas necesarias. Los tests deben pasar.
- [ ] **Step 3: `caos_consumidor.sh <log_id>`.** Demuestra recuperación automática (cambio [18] de la revisión): nadie levanta el consumidor a mano. El script:
  1. Lee el checkpoint (A) y espera 120 s.
  2. Guarda el `RestartCount` del contenedor.
  3. Mata el proceso desde dentro con SIGKILL a mitad de un bloque: `docker compose exec -T consumidor-<id> sh -c 'kill -9 -1' || true`, y anota el checkpoint de ese momento (K). (`docker kill` no sirve: Docker lo trata como una parada manual y `unless-stopped` no reinicia.)
  4. Espera hasta 60 s a que `RestartCount` suba y el contenedor vuelva a `running`; si no, falla.
  5. Espera 120 s y lee el checkpoint (B). Falla si B ≤ K + 256.
  6. Corre `huecos()` sobre `[A, B)`.
  7. Escribe `pruebas/resultados/AAAA-MM-DD-caos-<log>.md` con A, K, B, el `RestartCount` antes y después, las entradas y los huecos, que deben ser 0.

  Cambió el 22-nov para correrlo en producción (Tarea 7 Step 7). Con el consumidor al día, solo procesa bloques ~25 % del tiempo, así que matarlo a una hora fija casi siempre lo mataba dormido. Ahora espera una línea `bloque` con al menos 1,024 entradas pendientes (`CAOS_UMBRAL`), mata en ese instante con `docker exec` y lee K con una sesión ya abierta. La corrida es válida si al morir quedaba un bloque completo por escribir (`tree_size − K ≥ 256`), no hubo avisos ni errores después de la línea del disparo y K se leyó a más tardar 1 s después; si no, se repite. Si hay huecos, el resultado es "falló" aunque la corrida no sea válida. `CAOS_ENSAYO=1` hace todo igual con `true` en lugar del kill. El resultado se llama `AAAA-MM-DD-HHMMZ-caos-<log>.md`.
- [ ] **Step 4: Correrlo en dev** para elephant2027h1 y versionar el resultado. Al terminar, `docker compose stop` de los consumidores y del verificador.
- [ ] **Step 5: Commit.** `feat: verificador continuo de cobertura y prueba de caos del consumidor`

---

### Task 7: VM de producción (Azure; iba a ser Oracle), clúster de producción y compuerta de capacidad

Se escribió para una VM A1 de Oracle (D1-D3). Oracle rechazó la tarjeta de André el 18-nov y la VM se creó el 21-nov en Azure for Students: una `Standard_B4ps_v2` (ARM64, 4 vCPU *burstable* con ~40 % de base y 16 GB) en `northcentralus`, con disco de 256 GB y `vm.max_map_count = 1048576` de fábrica. Los pasos quedan como se hicieron; donde cambió algo respecto al texto original, se dice.

**Files:**
- Create: `infra/azure.md` (en lugar de `infra/oracle.md`), `infra/compose.yml`, `infra/neo4j/` (`Dockerfile`, `verificar_gds.cypher`, `verificar_gds_solo_lectura.cypher`, `carga_sintetica.cypher` y `carga_wcc.cypher`), `pruebas/carga/muestrear_capacidad.sh` y `resumir_capacidad.py` (en lugar de `muestrear_memoria.sh`), `infra/demo_sharding.py` y `pruebas/recuperacion/caida_nodo.py`
- Test: `pruebas/unit/test_resumir_capacidad.py`, `test_demo_sharding.py` y `test_caida_nodo.py`
- Result: `pruebas/resultados/2026-11-21-2146Z-capacidad-resumen.md`, `2026-11-22-0049Z-sharding.md` y `2026-11-22-0335Z-caida-nodo.md`

**Interfaces:**
- Consumes: todas las imágenes y scripts anteriores.
- Produces: un clúster de 3 nodos en la VM con la ingesta real corriendo desde el 21-nov a las 21:43 UTC, y la compuerta de capacidad aprobada con 16 GB (no hizo falta la opción C).

Cambios de la revisión aplicados en esta tarea: [6] (comandos que no existen en el host, NEO4J_AUTH, orden de arranque y repo privado), [11] (compuerta con CPU, atraso y OOM real), [17] (IPs fijas, semilla por IP y 3 puntos de contacto), [27] (evidencia de escritura, latencia, sharding y caída de un nodo), [28] (Neo4j con GDS fijado, memoria y solo lectura), [29] (disco de 200 GB o más), [34] (timeouts y reintentos en la caída de un nodo) y `vm.max_map_count`, más la medición de D8 en la VM.

- [x] **Step 1: Claude escribe `infra/azure.md`** (en lugar de `infra/oracle.md`): la cuenta de Azure for Students, la elección de la VM (con la cuota de 6 vCPU por región y la familia Epsv6 en 0), la creación con `az` (Ubuntu 24.04 ARM64, disco de 256 GB, IP fija y el puerto 22 abierto solo a la IP de André), Docker CE, el despliegue por `rsync` sin credenciales de GitHub, Neo4j bajo demanda, el sharding, la caída de un nodo y cómo apagar y borrar todo.
- [x] **Step 2 [André]:** la VM se creó el 21-nov (usuario `huella`, llave `~/.ssh/huella_azure`).
- [x] **Step 3: `infra/compose.yml`.**
  - `cassandra-1`, `cassandra-2` y `cassandra-3` con `CASSANDRA_SEEDS=cassandra-1`, el perfil de memoria de D7 (`MAX_HEAP_SIZE=1024M`, `MAX_DIRECT_MEMORY_SIZE=512M`, `mem_limit` y `memswap_limit` de `2304m`) y el healthcheck TCP de la Tarea 3. Cada uno depende del anterior con `condition: service_healthy`.
  - Los dos consumidores y el verificador, con la misma definición que en `infra/compose.dev.yml`: un solo servicio `verificador` con `--continuo --log elephant2027h1 --log parcelyard2027h1`, `restart: unless-stopped`, `init: true`, solo `${CASS_INGESTOR_PASS:?}` y `CASS_HOSTS` con los 3 nodos.
  - `neo4j:5.26-community` con `profiles: ["analisis"]`, GDS 2.13.15 fijado por checksum en una imagen propia (no con `NEO4J_PLUGINS`, que lo descarga en cada arranque), heap 1.5G, pagecache 512M y `mem_limit: 2.5g`.
  - Todos los puertos en `127.0.0.1`.
- [x] **Step 4: Levantar en la VM.** `docker compose up -d --build --wait` (el `.env` de la VM fija `COMPOSE_FILE=infra/compose.yml`), luego `nodetool status`, que debe mostrar 3 nodos `UN`. Después:
  1. `uv run --env-file .env python infra/init_db.py --rf 3`
  2. `nodetool repair system_auth`
  3. `uv run --env-file .env pytest -m integration pruebas/integracion/test_roles.py -v` debe dar 7 passed (control de accesos y permisos mínimos de cada rol).
  4. En la VM nunca se corre la carpeta `pruebas/integracion` completa ni el comando de la Mac de `init_db` (`--rf 1 --ttl 7200`): bajaría producción a una réplica y a TTL de 2 h. `init_db` ya se niega a bajar el RF, y `test_init_db.py` se salta fuera del nodo de desarrollo.
  5. Unos 15 minutos después de arrancar la ingesta (cada bucket tarda 4-6 min y el primero queda parcial), como `analista`: `SELECT bucket, esperados, faltantes FROM ct.conteos_bucket WHERE log_id = '<log>'` da filas para los dos logs con `faltantes = 0`.

  Hecho el 21-nov; la ingesta real corre desde las 21:43 UTC. El 22-nov a las 04:06 UTC, `test_roles` dio 7 passed (`pruebas/resultados/2026-11-22-0406Z-roles.txt`) y el verificador llevaba 155 buckets (~10.1 millones de entradas, incluidas las escritas durante la caída de un nodo), todos con `faltantes = 0` (`pruebas/resultados/2026-11-22-0406Z-conteos-bucket.csv`).
- [x] **Step 4b: Sharding visible (D13, cambio [27]).** `infra/demo_sharding.py` crea el keyspace `demo` con RF 2 y la misma tabla `por_dominio` (TTL de 24 h), copia 10,000 dominios reales muestreados uno por tramo en 10,000 tramos equidistantes del anillo (un `SELECT DISTINCT` simple los concentraría en una franja) y compara tres fuentes: el anillo (`describering` + Murmur3), `nodetool status demo` y `tablestats` en cada nodo después de `flush`. Resultado del 21-nov (00:49 UTC del 22): 64.7 / 59.3 / 76.0 % por nodo en el anillo y en `status`; los dominios que le tocan a cada nodo según el anillo, 64.7 / 59.4 / 76.0 %; `tablestats` estima 64.9 / 59.4 / 75.2 % (HyperLogLog, ~1 %). 10,000 de 10,000 dominios en exactamente 2 nodos y `getendpoints` igual a la predicción (`pruebas/resultados/2026-11-22-0049Z-sharding.md`). El reporte no lista dominios reales. Cada corrida muestrea antes de vaciar `demo` y borra con `clearsnapshot` el snapshot que deja el `TRUNCATE` (cambio [29]: si no, los dominios de la corrida anterior quedarían en disco sin TTL).
- [x] **Step 5: Verificar GDS.** `docker compose --profile analisis up -d neo4j`, y después `cypher-shell < infra/neo4j/verificar_gds.cypher`. El script crea 5 nodos en 2 grupos conectados, proyecta el grafo y corre `gds.wcc.stream`: debe devolver 2 `componentId` distintos. Hecho el 21-nov con GDS 2.13.15; también se corrió en el ciclo de la Tarea 7b (`pruebas/resultados/2026-11-21-2356Z-neo4j-esquema.txt`).
- [x] **Step 6: Compuerta de capacidad** (antes "de memoria"; cambio [11]). Con los 3 nodos, los 2 consumidores, el verificador y Neo4j prendidos, `pruebas/carga/muestrear_capacidad.sh 60 --neo4j` toma una muestra por minuto durante 60 minutos (memoria `anon` por contenedor, `MemAvailable`, swap, CPU, eventos `oom`, reinicios, lag y las líneas "bloque" de los consumidores) y `resumir_capacidad.py` decide. Criterios: 0 OOM y reinicios sin cambio; `anon` de cada nodo de Cassandra < 1.9 GiB; `MemAvailable` ≥ 500 MB sin swap; p95 de CPU < 75 %; el lag de cada log (cambiado el 21-nov por André: el mínimo de los últimos 10 min ≤ el mínimo de los minutos 1-10 + 1,000, porque elephant publica a saltos cada ~2 min y su lag es un serrucho); y la fracción del tiempo drenando < 0.5 (agregada el 21-nov por André, porque el lag del consumidor se mide contra un `tree_size` viejo y el mínimo puede no ver un atraso), válida solo si el consumidor reportó durante toda la ventana. **Aprobada** el 21-nov: 0 OOM y 0 reinicios, `anon` de 1.37-1.40 GiB, `MemAvailable` mínima de 9.1 GB, p95 de CPU de 37 % y fracción drenando de 0.215 y 0.198 (`pruebas/resultados/2026-11-21-2146Z-capacidad-resumen.md`). Se queda en 16 GB.
- [x] **Step 6c: Caída de un nodo** (cambios [27] y [34]). `pruebas/recuperacion/caida_nodo.py` mata `cassandra-2` con SIGKILL (una falla abrupta, como en el spike del 16-nov), lo deja 10 minutos caído con la ingesta real, lo arranca y espera a que se vacíen los hints y se cierren los buckets escritos durante la prueba. Criterio de [34]: 0 huecos y conteo completo en ALL después de los hints, reportando timeouts y reintentos sin exigir 0 errores. Claude agregó cuatro más: ningún consumidor pasa 300 s o más sin confirmar un bloque con el nodo caído (el umbral de silencio de la compuerta), los hints se guardan y se entregan, las particiones de `entradas` escritas quedan iguales en las 3 réplicas (`repair --preview`, que solo compara y va antes del conteo en ALL, que repararía) y ningún otro contenedor se reinicia. Antes de la corrida real hubo dos ensayos sin matar el nodo y dos revisiones adversariales del script, sobre todo de seguridad en producción: candado, precondiciones revisadas otra vez justo antes del SIGKILL, abortar si cae otro nodo y un vigilante aparte que arranca el nodo aunque el script muera. **Aprobada** el 22-nov a las 03:36 UTC: gossip lo marcó DOWN a los 19 s; 0 errores y 0 reintentos (el spike había dado 9 WriteTimeouts en 20,000 escrituras; aquí el driver vio el cierre de la conexión y las otras dos réplicas bastaron); los consumidores confirmaron 292,617 entradas con el nodo caído y a lo más pasaron 146 s sin confirmar un bloque; 152 MiB de hints, entregados ~4 min después de que volvió; 10 de 10 particiones en sync, 0 faltantes en el verificador y 655,360 de 655,360 índices en ALL (`pruebas/resultados/2026-11-22-0335Z-caida-nodo.md`).
- [x] **Step 6d: Medición de D8 en la VM.** La partición más grande de `por_dominio` con datos de producción (en dev midió 14.5 MB por hora; `pruebas/resultados/2026-11-18-particion-por-dominio.md`). Hecha el 22-nov a las 18:16 UTC, con ~20.5 h de ingesta real: `flush`, `tablehistograms` y `tablestats` en los 3 nodos, `toppartitions` para encontrar el dominio caliente y lecturas de su partición como `analista` con `LOCAL_QUORUM`. El fragmento más grande de 1 h midió ≤ 7.0 MB (unas 14 veces abajo del umbral de D8b) y un día serían ≤ ~168 MB. El dominio caliente lleva 344,576 filas; su primera página tarda ~7 ms (mediana) aunque la partición esté en ~22 SSTables, y la partición completa se lee en 5.7 s. **Por debajo del umbral y sin lecturas lentas**: no hace falta la migración `002` (`pruebas/resultados/2026-11-22-1816Z-particion-por-dominio.md`; el nombre del dominio no se publica).
- [x] **Step 7: Prueba de caos en producción.** `caos_consumidor.sh` para los dos logs; los resultados se versionan. Antes, el script cambió para matar a mitad de un bloque de verdad (ver la Tarea 6, Step 3); tuvo una revisión adversarial y un ensayo sin matar en la VM (`pruebas/resultados/2026-11-22-1727Z-caos-ensayo.txt`), donde el disparo tardó 70-88 ms. **Aprobada** el 22-nov entre las 17:32 y las 17:40 UTC en los dos logs: el SIGKILL llegó 64 ms después de la línea del disparo, sin que el consumidor alcanzara a confirmar otro bloque, con 10,724 (elephant) y 1,322 (parcelyard) entradas pendientes; Docker lo reinició solo (`RestartCount` 0 → 1); el checkpoint avanzó 19,200 y 25,088 entradas en los 120 s siguientes; y el verificador dio 0 huecos en 37,489 y 52,224 entradas. Los consumidores volvieron al día sin avisos ni errores y Cassandra no se tocó (`pruebas/resultados/2026-11-22-1732Z-caos-elephant2027h1.md`, `2026-11-22-1736Z-caos-parcelyard2027h1.md` y la salida completa en `2026-11-22-1732Z-caos-salida.txt`).
- [ ] **Step 8: Commit.** Va en varios: `2012f5f` (clúster de producción en Azure), `4c0a9f8` y los dos siguientes (compuerta de capacidad), `473cee3` (sharding) el de la caída de un nodo, el de la prueba de caos y el de D8.

---

### Task 7b: Neo4j con control de accesos contra la VM (D12)

Se escribió el 18-nov a partir del cambio [28] de la revisión y del spike en `docs/investigacion/spikes/spike-neo4j-gds/`, para demostrarse en la Mac. **El 21-nov André decidió hacerla contra el Neo4j de la VM:** ya existía, ahí no hay que prender Cassandra y Neo4j por turnos y la evidencia queda en el entorno que se entrega. La imagen, el servicio y la verificación de GDS ya se habían hecho en la Tarea 7.

**Files:**
- Create: `infra/neo4j/esquema.cypher`, `infra/neo4j/fixture_acceso.cypher`, `infra/neo4j/borrar_sintetica.cypher`, `pruebas/integracion_neo4j/conftest.py`, `pruebas/integracion_neo4j/test_neo4j_acceso.py`
- Modify: `pyproject.toml` (paquete `neo4j` en el grupo dev y marcador `neo4j`), `pruebas/conftest.py` (marca sola lo que vive en `integracion_neo4j/`), `infra/azure.md` (sección "Neo4j (bajo demanda)"), `README.md`
- Ya hechos en la Tarea 7: `infra/neo4j/Dockerfile`, `verificar_gds*.cypher` y el servicio `neo4j` en `infra/compose.yml`. No se agrega a `compose.dev.yml`: en la Mac no caben Cassandra y Neo4j juntos.

**Interfaces:**
- Consumes: `NEO4J_PASS` del `.env` de la VM. Los tests corren en la VM: la contraseña no sale de ahí.
- Produces: el esquema del grafo (7 restricciones de unicidad del modelo de la sección 5.4 del spec), un fixture permanente de 5 nodos `:PruebaAcceso` y los tests de acceso.

**Por qué así (del spike y de la corrida del 21-nov):**
- Community no tiene roles (`CREATE ROLE`, `GRANT` y `SHOW ROLES` dan "Unsupported administration command"). El control de accesos es del servidor: contraseña obligatoria y la base en `read_only`, que no se puede quitar en caliente.
- `SET` y `DELETE` sobre nodos que no existen no fallan en solo lectura: Neo4j rechaza la escritura al hacerla, no al planear. Y `gds.wcc.write` sobre una proyección de literales falla por otra razón ("does not support `write` execution mode"). Por eso hace falta el fixture con nodos reales, que se crea en escritura y se queda en la base.
- Los intentos de escritura van en transacciones explícitas que nunca se confirman (si la base estuviera en escritura, `close()` las deshace; `execute_query` las confirmaría), en sesiones de escritura (así lo que bloquea es la base y no el modo de la transacción). El servidor responde `Neo.ClientError.General.WriteOnReadOnlyAccessDatabase`, que el driver no reintenta; los tests fijan ese código.
- Si la base no está en solo lectura, los tests que intentan escribir fallan antes de hacerlo (`gds.wcc.write` escribe en sus propias transacciones y no se deshace).

- [x] **Step 1: Esquema, fixture y limpieza.** `esquema.cypher` con `CREATE CONSTRAINT ... IF NOT EXISTS` para `Dominio.nombre`, `Certificado.tbs_sha256`, `CA.nombre`, `Marca.nombre`, `Dependencia.clave`, `Proveedor.rfc` y `Contrato.id` (es la propuesta del spec; si el modelo cambia en el Plan 3, cambia aquí y en `RESTRICCIONES` del test). `fixture_acceso.cypher` (1-2-3 y 4-5) y `borrar_sintetica.cypher` (el grafo de la compuerta de capacidad).
- [x] **Step 2: Tests que fallan** en `pruebas/integracion_neo4j/test_neo4j_acceso.py`, marcados `neo4j` y fuera de la suite por defecto: contraseña ausente e incorrecta (`AuthError`), lectura (restricciones y fixture), `CREATE`, `MERGE`, `SET`, `DELETE` y `CREATE INDEX` rechazados, GDS en solo lectura (literales, 2 componentes), `gds.wcc.write` rechazado con `stream` y `mutate` funcionando sin tocar la base, y `SHOW ROLES` no soportado. Antes del esquema: 4 fallan y 7 pasan.
- [x] **Step 3: Ciclo en la VM.** Escritura → `borrar_sintetica`, `esquema`, `fixture_acceso` y `verificar_gds` → solo lectura (`pruebas/resultados/2026-11-21-2356Z-neo4j-esquema.txt`) → `uv run --env-file .env pytest -m neo4j pruebas/integracion_neo4j -v`: **11 de 11 pasan** (`pruebas/resultados/2026-11-22-0018Z-neo4j-acceso.txt`).
- [x] **Step 4: README.** Control de accesos con lo que se probó, GDS 2.13.15 fijado y la limitación de Community en la sección 8.
- [x] **Step 5: Commit.** `feat: control de accesos de neo4j probado contra producción`

---

### Task 8: Medición de la tasa del stream

**Files:**
- Create: `pruebas/carga/medir_tasa.py`
- Modify: `ingesta/logs.py` (método `cabeza()` en los dos adaptadores)
- Test: `pruebas/unit/test_medir_tasa.py` y tres tests nuevos en `pruebas/unit/test_logs.py`
- Result: `pruebas/resultados/AAAA-MM-DD-HHMMZ-tasa-lecturas.csv`, `...-tasa-ventanas.csv` y `...-tasa-resumen.md`

**Interfaces:**
- Consumes: `cargar_logs` (Tarea 2).
- Produces:
  - `CTLog.cabeza() -> tuple[int, int]`: `(tree_size, timestamp_ms)` firmado. En RFC 6962 sale del STH; en tiled, de la `RFC6962NoteSignature` del checkpoint (la otra firma del log, Ed25519, no trae hora).
  - `medir(logs: dict[str, CTLog], lecturas: int, intervalo_s: float = 30, dormir=time.sleep) -> list[dict]`, con lecturas crudas `{log_id, leido_en, tree_size, sth_ms}`.
  - `ventanas(lecturas, minimo_s: float = 120) -> list[dict]`, con `{log_id, desde_ms, hasta_ms, segundos, entradas, eventos_por_segundo}` entre cabezas distintas.
  - `resumen(ventanas) -> dict[log_id, {media, mediana, p95, minimo, ventanas}]`.

Por qué con la hora firmada (cambio [26] de la revisión): el STH de Elephant cambia cada ~123 s, así que leer `tree_size()` cada minuto con el reloj local da "0, 0, 550…" y el README reportaría un mínimo de 0/s.

- [ ] **Step 1: Tests que fallan:** `test_cabeza_rfc_lee_tree_size_y_timestamp`, `test_cabeza_tiled_lee_timestamp_de_la_firma_rfc6962`, `test_cabeza_tiled_sin_firma_con_timestamp_lanza`, `test_sth_repetido_no_cuenta_como_cero`, `test_ventanas_de_al_menos_120_s`, `test_ventanas_separa_por_log`, `test_resumen_media_mediana_p95_minimo` (tasas 1 a 5 → media 3.0, mediana 3.0, mínimo 1.0, 5 ventanas y p95 entre 4 y 5) y `test_medir_registra_lecturas_crudas_sin_red`.
- [ ] **Step 2: Implementar** y correr `uv run pytest`. Expected: todos pasan.
- [ ] **Step 3: Medir 60 minutos dos veces**, con `caffeinate -i uv run python -m pruebas.carga.medir_tasa --minutos 60` (la Mac no se suspende): una en horario de mucha actividad (mediodía de un día hábil) y otra de poca (madrugada). En la VM si ya existe; si no, en la Mac. Expected: un resumen con media, mediana, p95 y mínimo mayores a 0 para los dos logs. Se versionan los CSV y el resumen. Después se completa con 24 h de las líneas JSON del consumidor.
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
| 2. Detector y señales | `deteccion/` (tokens, homoglifos, distancia, plataformas de *hosting*, marcas cortas), escritura en `senales` desde el consumidor (`gob_mx` ya se escribe desde el Plan 1), `marcas.yaml`, validación (feeds + mutaciones sintéticas, precisión en los primeros K) | Pesos, umbral y lectura de la validación |
| 3. Datos estáticos y grafo | Descarga y limpieza de la 69-B y CompraNet (~10 columnas), mapa de dependencias a `gob.mx`, carga a Neo4j, WCC con exclusión de plataformas, ciclo de solo lectura | Mapa de dependencias y filtro de contratos de TI |
| 4. Análisis y publicación | Agregados desde `conteos_bucket` y `senales`, `nodetool repair` diario de `system_auth` y de las tablas sin TTL, métricas de disco y de edad del dato más viejo, las 5 consultas, mapa por estado, export de `agregados.json`, pruebas de carga y de caída de un nodo, trazabilidad, README de las etapas 2 a 5 | Las 5 consultas, los hallazgos y la presentación |
