# Plan 2: detector de suplantación y señales

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (ejecución en la sesión principal, como en el Plan 1) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **Reglas de André, que prevalecen sobre la skill** (las mismas del Plan 1):
> 1. Parada al cerrar cada tarea: resumen de 5 líneas o menos. La parada no bloquea; Claude sigue con la siguiente tarea y André revisa cuando puede.
> 2. Las decisiones que Claude toma solas solo valen para plomería y se reportan en la parada.
> 3. Las decisiones de André y los pasos **[André]** sí detienen la ejecución.
> 4. Sin worktree: la rama vive en el checkout principal.

**Goal:** Que el consumidor, mientras lee CT, detecte los dominios recién certificados que imitan a marcas mexicanas y los guarde en `senales` con su score y sus razones, con reglas calibradas por André a partir de la tasa base medida en datos reales.

**Architecture:**
- `deteccion/` es una librería pura (sin red ni Cassandra): parte cada nombre en etiquetas y tokens, aplica reglas de identidad (¿a qué marca imita?) y de apoyo (¿qué lo hace sospechoso?), y devuelve candidatos con su evidencia. Los pesos, el umbral y las listas viven en `datos/estaticos/`, no en el código.
- `Store.write_block` llama al detector, hace dos lecturas solo para los candidatos (¿el dominio ya se había visto?, ¿la llave pública ya salió en otra señal?) y escribe `senales` en el mismo lote de escrituras del bloque. El checkpoint sigue avanzando solo cuando todo quedó confirmado.
- Antes de desplegar, un script mide la tasa base (candidatos por marca y por día) sobre 24 h de `entradas` en la VM, sin imprimir dominios. Con eso André fija pesos y umbral.

**Tech Stack:** Python 3.12, uv, tldextract (la PSL local del Plan 1), idna, rapidfuzz (distancia de edición en C), `confusables.txt` de Unicode 18.0.0 leído directo, pyyaml, cassandra-driver, pytest.

**Spec:** `docs/superpowers/specs/2026-11-15-huella-digital-design.md` (secciones 5.2 tabla `senales`, 5.3, 5.6b, 7 y Anexo A), con las correcciones de `reports/Método como plantilla pública 2.md` (sección «Las reglas de E1…» y «La tasa base de E1…»).

## Global Constraints

- **Reparto del trabajo:** Claude hace la plomería. André decide y escribe lo que tiene criterio: qué palabras son marca y cuáles contexto, los pesos, el umbral, la lista de TLD abusados, la lectura de la validación y el «por qué» de cada regla. Los pasos **[André]** no los escribe Claude.
- **Valores esperados:** si un número del plan no coincide con los datos reales, se detiene la tarea y se reporta con evidencia. Nunca se cambia el código para forzar el número.
- **Ética (spec §7):** nunca se resuelven ni se visitan los dominios del stream. Las únicas consultas DNS permitidas son a nombres **oficiales** del catálogo (para verificar que existen o no). Ningún archivo versionado contiene dominios con señal: todo lo que va a `pruebas/resultados/` son agregados. Las muestras con nombres solo se escriben en `datos/privado/` (ya está en `.gitignore`) y solo en la VM.
- **La evidencia no lleva pedazos del dominio:** cada clave de `evidencia` es `"<regla>:<término del catálogo>"` (por ejemplo `distancia_edicion:banorte`, `engano:login`), nunca el token que apareció en el dominio. Así los conteos por regla se pueden publicar sin filtrar nombres.
- **Sin marca no hay señal:** un dominio es candidato solo si dispara al menos una regla de identidad, porque la clave de `senales` es la marca. Las reglas de apoyo solo suman.
- **Los oficiales nunca generan señal:** un FQDN igual o bajo un dominio oficial de cualquier marca, bajo `gob.mx` o en `oficiales_gobierno.txt` se descarta antes de evaluar.
- **Presupuesto de CPU:** `Detector.candidatos` debe promediar ≤ 300 µs por evento en la VM (560 ev/s × 300 µs ≈ 17 % de un núcleo). Si no, se detiene y se optimiza antes de desplegar.
- **Tiempo y escrituras:** lo mismo que el Plan 1 (UTC con zona, UNSET en vez de nulos, colecciones `frozen`, hashes en `blob`, nunca claves desde `ingest_ts`).
- **Rama y commits:** rama `detector-senales` creada desde `main`. Push al cerrar cada tarea y PR en borrador hacia `main` (como D6, a confirmar en D21). Todos los commits, pushes y PR van **solo con la firma de André** (`butronand-png`): sin `Co-Authored-By` ni ninguna atribución a Claude.
- **Modelos (memoria del 21-nov):** el código del detector y de la integración (Tareas 1-3 y 6) lo escribe Opus 5.5 high; Fable 5.2 high lo audita en un contexto aislado, sin el razonamiento del autor, después de la Tarea 3 y de la Tarea 6. Los scripts de medición y validación y la redacción, Opus 5.5 medium.

## Decisiones de André

- **D21 (antes de la Tarea 1):** rama, push y PR como D6 (push por tarea, PR en borrador, merge normal al cerrar el plan). Recomendación: sí.
- **D22 (antes de la Tarea 1):** ejecución nativa en la sesión principal con las dos auditorías de Fable 5.2 high. Recomendación: sí, igual que D5.
- **D23 (Tarea 5, después de medir la tasa base):** clasificación de palabras (marca, marca corta o contexto), pesos, umbral, lista de TLD abusados con su fuente, peso de «DV ≤ 90 días» (el reporte B recomienda 0) y si entra la regla de servicio estatal (la que alimenta el mapa por estado).
- **D24 (cuando puedas, no bloquea):** pedir el programa académico de OpenPhish desde tu correo del ITAM. Tarda en llegar, y es la única fuente de positivos reales que permite publicar agregados con cita.
- **D25 (al cerrar el plan, opcional):** rellenar señales desde el 21-nov releyendo ParcelYard. Elephant solo se puede releer ~5 días atrás, así que el relleno tendría un solo log y dejaría un escalón en la serie.

## Calendario (propuesta)

La entrega final es el **18-dic**. Este plan cierra a más tardar el **miércoles 2-dic**, para dejar ~5 días al Plan 3 y ~8 al Plan 4 y al tablero.

| Día | Claude | André |
|---|---|---|
| Jue 26 | Tarea 1 si apruebas el plan | Revisar el plan; D21, D22 y D24 |
| Vie 27 | Tareas 2 y 3; auditoría de Fable | |
| Sáb 28 | Tarea 4 (corre ~1 h en la VM) y Tarea 6 | Tarea 5 en cuanto salga la tasa base |
| Dom 29 | Tarea 6 y su auditoría | Tarea 5 a más tardar hoy |
| Lun 30 | Tarea 7 (despliegue; corre 24 h) | |
| Mar 1 | Tarea 8 | Etiquetado de los primeros K |
| Mié 2 | Tarea 9 y revisión final de la rama | Secciones [André] y merge |

La Tarea 6 no depende de la calibración (los pesos viven en archivos), pero la Tarea 7 sí: no se despliega sin D23.

## Review Focus

1. **Un SAN raro hace fallar al detector** (punycode inválido, etiqueta vacía, IP, comodín, 100+ SANs). El detector no debe lanzar. Si aun así lanza, el bloque se confirma igual, el evento llega a `entradas`, `errores_detector` cuenta y el consumidor emite un WARN con el índice. Nunca un worker atascado por una regla. Lo prueban la Tarea 3 (`test_sans_raros_no_lanzan`) y la Tarea 6 (`test_error_del_detector_no_atasca_el_bloque`).
2. **El mismo certificado llega varias veces** (precert y final, los dos logs, un bloque reprocesado). Debe quedar una sola fila en `senales`, porque `detectado_en` es el `not_before` del certificado, no la hora de ingesta. Lo prueba la Tarea 6 (`test_senal_idempotente_precert_final_y_dos_logs`).
3. **Dominios legítimos fuera de la lista oficial** (otro dominio del mismo banco, portales del gobierno en `.com.mx` o `.aero`). Darían señales falsas contra marcas del Estado y de bancos. Lo prueban la Tarea 2 (`test_portales_de_gobierno_son_oficiales`) y la Tarea 8, que cuenta señales en el top de Tranco.
4. **Marcas cortas y palabras comunes** (`nu` dentro de `nuevo`, `sat` dentro de `satelite`, `bienestar` en un spa). No deben dar señal sin token completo y contexto. Lo prueba la Tarea 3 (`test_marca_corta_no_cuenta_como_subcadena` y `test_marca_corta_sin_contexto_no_cuenta`).
5. **Un certificado con dominios de varios dueños** (CDN o multiinquilino) con un solo impostor. Solo el impostor es candidato; los demás dominios del certificado no heredan la señal. Lo prueba la Tarea 3 (`test_certificado_multi_dominio_solo_marca_al_impostor`).

---

## Estructura de archivos

```
deteccion/
  __init__.py
  tokens.py              etiquetas en Unicode, tokens, esqueleto de homoglifos, partes evaluables y plataforma
  catalogo.py            carga y valida los archivos de datos/estaticos; version del detector
  detector.py            reglas, Candidato, Senal, Detector.candidatos y Detector.finalizar
  tasa_base.py           CLI: tasa base desde entradas y resumen de senales (solo agregados) + muestra privada
  validacion.py          CLI: mutaciones sintéticas, negativos oficiales, Tranco y precisión en los primeros K
  extraer_oficiales.py   CLI de una vez: portales de gobierno fuera de gob.mx desde el directorio de gob.mx
datos/estaticos/
  marcas.yaml            marcas, oficiales, nombres, cortos, contexto, inexistentes, engaño, TLD abusados
  estados.yaml           32 entidades: clave INEGI, tokens, dominios oficiales; servicios estatales
  reglas.yaml            versión, umbral y pesos (los decide André)
  plataformas.txt        hosting gratuito y CDN (Nowak et al. 2026, apéndice B)
  oficiales_gobierno.txt portales de gobierno fuera de gob.mx (directorio de gob.mx, congelado con hash)
  confusables.txt        Unicode 18.0.0, sin editar
  FUENTES.md             origen, versión, fecha, licencia y sha256 de cada archivo de esta carpeta
infra/cql/002_senales.cql
ingesta/store.py         (modificado) detector opcional en write_block
ingesta/consumidor.py    (modificado) construye el detector; WARN errores_detector
infra/consumidor/Dockerfile (modificado) copia deteccion/ y los archivos estáticos
pruebas/fixtures/catalogo_prueba/   marcas.yaml, estados.yaml, reglas.yaml y listas chicas solo para pruebas
pruebas/unit/test_tokens.py, test_catalogo.py, test_detector.py, test_tasa_base.py, test_validacion.py
pruebas/unit/test_consumidor.py, test_store_sin_red.py   (modificados)
pruebas/integracion/test_senales.py, test_esquema.py      (nuevo y modificado)
```

Las pruebas de reglas usan `pruebas/fixtures/catalogo_prueba/`, no el catálogo real: así los cambios de André a `marcas.yaml` no rompen las pruebas. El catálogo real tiene sus propias pruebas de carga y de oficiales.

---

### Task 1: tokens, homoglifos y plataformas

Modelo: Opus 5.5, esfuerzo high.

**Files:**
- Create: `deteccion/__init__.py`, `deteccion/tokens.py`, `datos/estaticos/confusables.txt`, `datos/estaticos/plataformas.txt`, `datos/estaticos/FUENTES.md`
- Modify: `pyproject.toml` (agregar `rapidfuzz`)
- Test: `pruebas/unit/test_tokens.py`

**Interfaces:**
- Consumes: `ingesta.dominios.EXT` (tldextract con la PSL local e `include_psl_private_domains=True`) y `normalizar_san`.
- Produces:
  - `etiquetas_unicode(fqdn: str) -> list[str]`: separa por puntos y decodifica cada etiqueta `xn--` con `idna.decode`; si falla, deja la etiqueta ASCII.
  - `tokens(etiqueta: str) -> list[str]`: separa por guiones, guion bajo y dígitos; sin vacíos.
  - `cargar_confusables(ruta: Path) -> dict[str, str]`: código fuente → secuencia destino.
  - `esqueleto(texto: str, tabla: dict[str, str]) -> str`: `casefold(NFD(mapear(NFD(casefold(texto)))))` (UTS #39).
  - `Partes` (dataclass congelada): `dominio: str` (el de la señal), `dominio_registrado: str | None` (el de `por_dominio`), `evaluables: tuple[str, ...]` (etiquetas en Unicode a la izquierda del sufijo público y de la plataforma), `sufijo: str` (el sufijo público que da la PSL), `plataforma: str | None` (el sufijo privado de la PSL, como `vercel.app`, o la plataforma de la lista).
  - `partes(fqdn: str, plataformas: frozenset[str]) -> Partes | None`: `None` si no hay dominio registrable. Si el FQDN termina en una plataforma de la lista que no está en la PSL, el dominio de la señal es `<etiqueta>.<plataforma>`.

- [ ] **Step 1: Archivos estáticos.** Bajar `https://www.unicode.org/Public/18.0.0/security/confusables.txt` sin editarlo. Leer el apéndice B de `docs/investigacion/pdf/nowak-mazurczyk-syta-2026-phishing-in-the-noise.pdf` (preprint CC BY) y transcribir sus dominios ápice a `plataformas.txt`, uno por línea, con un encabezado `#` que diga la fuente, la página y la licencia. `FUENTES.md` lleva una fila por archivo: origen, versión, fecha de descarga, licencia y sha256 (también para el `psl.dat` del Plan 1: `2026-11-15_20-20-54_UTC`). Si el apéndice no trae una lista legible, se detiene y se reporta.
- [ ] **Step 2: Pruebas que fallan** en `pruebas/unit/test_tokens.py`:

```python
def test_tokens_separa_por_guion_y_digitos():
    assert tokens("bbva-seguridad2024") == ["bbva", "seguridad"]

def test_etiquetas_unicode_decodifica_punycode():
    assert etiquetas_unicode(normalizar_san("bаnorte.com"))[0] == "bаnorte"   # "а" cirílica

def test_esqueleto_iguala_cirilico_y_griego():
    t = cargar_confusables(CONFUSABLES)
    assert esqueleto("bаnorte", t) == esqueleto("banorte", t)        # U+0430
    assert esqueleto("banοrte", t) == esqueleto("banorte", t)        # U+03BF

def test_confusables_es_la_version_fijada():
    assert sha256(CONFUSABLES.read_bytes()).hexdigest() == SHA_EN_FUENTES_MD

def test_partes_de_un_dominio_normal_con_subdominio():
    p = partes("bbva.mx.pagos-seguros.com", frozenset())
    assert (p.dominio, p.dominio_registrado, p.evaluables, p.sufijo) == (
        "pagos-seguros.com", "pagos-seguros.com", ("bbva", "mx", "pagos-seguros"), "com")

def test_partes_en_plataforma_de_la_psl():
    p = partes("banorte-login.vercel.app", frozenset())
    assert (p.dominio, p.evaluables, p.plataforma) == ("banorte-login.vercel.app", ("banorte-login",), "vercel.app")

def test_partes_en_plataforma_de_la_lista_que_no_esta_en_la_psl():
    p = partes("a.banorte-login.plataforma-prueba.com", frozenset({"plataforma-prueba.com"}))
    assert (p.dominio, p.dominio_registrado, p.plataforma, p.evaluables) == (
        "banorte-login.plataforma-prueba.com", "plataforma-prueba.com", "plataforma-prueba.com", ("a", "banorte-login"))

def test_partes_de_un_sufijo_solo_es_none():
    assert partes("vercel.app", frozenset()) is None
```

- [ ] **Step 3: Correr y ver que fallan.** `uv run pytest pruebas/unit/test_tokens.py -v` → `ModuleNotFoundError: deteccion`.
- [ ] **Step 4: Implementar** `deteccion/tokens.py` y `uv add rapidfuzz`. La tabla de confusables se carga una vez al importar el detector, no por evento.
- [ ] **Step 5: Correr.** `uv run pytest` → todo pasa, incluida la suite del Plan 1.
- [ ] **Step 6: Commit.** `feat: tokens, esqueleto de homoglifos y plataformas para el detector`

### Task 2: catálogo de marcas, estados y reglas

Modelo: Opus 5.5, esfuerzo high (cargador); el borrador del YAML, medium.

**Files:**
- Create: `deteccion/catalogo.py`, `deteccion/extraer_oficiales.py`, `datos/estaticos/marcas.yaml`, `datos/estaticos/estados.yaml`, `datos/estaticos/reglas.yaml`, `datos/estaticos/oficiales_gobierno.txt`, `pruebas/fixtures/catalogo_prueba/*`
- Test: `pruebas/unit/test_catalogo.py`

**Interfaces:**
- Consumes: `tokens.cargar_confusables`, `ingesta.dominios.normalizar_san`.
- Produces:
  - `Marca(id, nombre, sector, oficiales: tuple[str, ...], nombres: tuple[str, ...], cortos: tuple[str, ...], contexto: tuple[str, ...])`. `nombres` cuentan como subcadena de una etiqueta y miden ≥ 4 letras; `cortos` solo cuentan como token completo y con una palabra de `contexto` en el mismo dominio. El largo es solo el mínimo: una palabra de 4 o más letras que choca como subcadena (`meli` en `camelia`) también va en `cortos`, y eso lo decide André.
  - `Inexistente(etiqueta: str, marca: str, verificado: date)`.
  - `Estado(clave: str, nombre: str, tokens: tuple[str, ...], oficiales: tuple[str, ...])` con la clave INEGI de dos dígitos.
  - `Reglas(version: str, umbral: int, pesos: dict[str, int], engano_max: int, dv_corta_dias: int, distancia_max: int, distancia_largo_minimo: int)`.
  - `Catalogo(marcas, inexistentes, engano: frozenset[str], tlds_abusados: frozenset[str], plataformas: frozenset[str], oficiales_gobierno: frozenset[str], sufijos_oficiales: frozenset[str], estados, servicios_estatales: frozenset[str], marca_estructura_gob: str, marca_estatal: str, reglas: Reglas, confusables: dict[str, str], version: str)`.
  - `cargar_catalogo(directorio: Path = ESTATICOS) -> Catalogo`; lanza `CatalogoInvalido(ValueError)` con un mensaje que nombra el archivo y la entrada.
  - `es_oficial(fqdn: str, cat: Catalogo) -> bool`.
  - `version`: `f"{reglas.version}+{sha256 de los 7 archivos en orden fijo}[:8]"`. Cambia con cualquier edición de André y queda en cada señal.

- [ ] **Step 1: Portales oficiales.** `extraer_oficiales.py` baja el JS del directorio de gob.mx (`https://www.gob.mx/gobierno/js/chunk-59fc6dff.58d4e2bb.js`, o el que enlace `gob.mx/gobierno` ese día) a `datos/descargas/`, extrae los hosts de los enlaces de dependencias y entidades que no están bajo `gob.mx` y escribe `oficiales_gobierno.txt` (dominio registrado, uno por línea) con un encabezado de URL, fecha y sha256 del JS. Valor esperado: ~85 dominios (84 entidades más `secihti.mx`); si da menos de 70 o más de 100, se detiene. Se agregan a mano, con su comentario, los subdominios de compras: `upcp-cnetservicios`, `upcp-compranet` e `historico-compranet` bajo `buengobierno.gob.mx` (de todos modos los cubre `gob.mx`).
- [ ] **Step 2: Borrador de `marcas.yaml` (propuesta de Claude; André decide en la Tarea 5).** Las 20 marcas del Anexo A con sus oficiales. Las palabras clave se reparten así, marcadas `# propuesta`:
  - `nombres`: los nombres propios de ≥ 4 letras que no chocan como subcadena (`bbva`, `hsbc`, `banorte`, `santander`, `bancomer`, `citibanamex`, `infonavit`, `mercadopago`…).
  - `cortos`: los de menos de 4 letras y los que chocan (`sat`, `nu`, `cfe`, `bxi`, `meli`, `spei`…), cada uno con su `contexto`.
  - `contexto` o `engano`: las palabras genéricas (`tramite`, `cita`, `tarjeta`, `recibo`, `saldo`, `pension`, `beca`, `apoyo`…), nunca como marca.
  - `bienestar` y `azteca` quedan en `cortos` con contexto, porque como subcadena atrapan spas y negocios.

  Correcciones del reporte B:
  - `becasbenitojuarez.gob.mx` pasa a oficiales.
  - `inexistentes` queda con `pensionbienestar` y `mibienestar`, con `verificado: 2026-11-25` (NXDOMAIN).
  - `sufijos_oficiales: [gob.mx]`.
  - `tlds_abusados: []`, vacío hasta que André lo llene en la Tarea 5 con una fuente.
- [ ] **Step 3: Verificar los oficiales por DNS.** Solo nombres del catálogo, nunca del stream. `uv run python -m deteccion.catalogo --verificar-dns` resuelve cada oficial e inexistente y escribe `pruebas/resultados/AAAA-MM-DD-oficiales-dns.md`. Valor esperado: todos los oficiales resuelven y los dos inexistentes dan NXDOMAIN. Cualquier diferencia se reporta, no se corrige sola.
- [ ] **Step 4: `estados.yaml` y `reglas.yaml`.**
  - `estados.yaml` lleva las 32 entidades con sus tokens (`cdmx`, `edomex`, `jalisco`…; los ambiguos como `nl` o `gto` marcados `# propuesta`) y su dominio oficial verificado por DNS en el Step 3. También lleva `servicios_estatales: [predial, tenencia, placas, licencia, agua, refrendo, multas]`.
  - `reglas.yaml` lleva los pesos del spec §5.3 tal cual, con `dv_corta: 1` y el comentario «el reporte B recomienda 0; decide André (D23)»; `servicio_estatal: 3` con «propuesta (D23)»; `umbral: 4` y `version: 0.1.0`.
- [ ] **Step 5: Pruebas que fallan:**
  - `test_catalogo_real_carga_y_valida`
  - `test_portales_de_gobierno_son_oficiales`: `es_oficial("www.aifa.aero")`, `es_oficial("x.fgr.org.mx")` y `es_oficial("lo-que-sea.gob.mx")` son `True`.
  - `test_subdominio_de_oficial_es_oficial_y_el_parecido_no`: `es_oficial("www.bbva.mx")` es `True`; `es_oficial("bbva.mx.pagos.com")` es `False`.
  - `test_becasbenitojuarez_es_oficial_y_no_inexistente`.
  - `test_token_en_dos_marcas_es_invalido`, `test_corto_sin_contexto_es_invalido`, `test_nombre_de_menos_de_4_letras_es_invalido`, `test_oficial_sin_normalizar_es_invalido` y `test_peso_de_regla_desconocida_es_invalido`. Cada una con un YAML chico escrito en `tmp_path`; esperan `CatalogoInvalido` con el nombre de la entrada en el mensaje.
  - `test_version_cambia_si_cambia_un_peso`.
- [ ] **Step 6: Implementar** `catalogo.py` y el catálogo de prueba. Lleva:
  - 4 marcas: `bbva` (nombre `bbva`, oficial `bbva.mx`), `banorte` (nombre `banorte`, oficial `banorte.com`), `sat` (corto `sat`, contexto `[gob, cfdi, factura]`, oficial `sat.gob.mx`; `cfdi` nunca como nombre) y `hsbc` (oficial `hsbc.com.mx`);
  - las marcas `gobmx` y `gobierno-estatal`, y el inexistente `pensionbienestar`;
  - 2 estados (`09` CDMX y `15` México);
  - una plataforma ficticia (`plataforma-prueba.com`);
  - `engano: [login, seguridad, verifica, pago]`, `tlds_abusados: [top]`, `dv_corta: 1` y `umbral: 4`.
- [ ] **Step 7: Correr.** `uv run pytest` → todo pasa.
- [ ] **Step 8: Commit.** `feat: catálogo de marcas, estados y reglas del detector con oficiales verificados`

### Task 3: reglas, candidatos y score

Modelo: Opus 5.5, esfuerzo high. Al cerrar, **auditoría de Fable 5.2 high** de `deteccion/` en un contexto aislado, con el spec §5.3 y esta tarea, sin el razonamiento del autor.

**Files:**
- Create: `deteccion/detector.py`, `pruebas/carga/medir_detector.py`
- Test: `pruebas/unit/test_detector.py`

**Interfaces:**
- Consumes: `tokens.partes`, `tokens.esqueleto`, `catalogo.Catalogo`, `catalogo.es_oficial`, `ingesta.modelo.Event`.
- Produces:
  - `REGLAS_IDENTIDAD = ("marca_token", "distancia_edicion", "homoglifo", "estructura_gob", "oficial_inexistente", "servicio_estatal")` y `REGLAS_APOYO = ("engano", "tld_abusado", "dv_corta", "llave_repetida", "no_visto_24h")`.
  - `Candidato(marca: str, dominio: str, dominio_registrado: str | None, puntos: dict[str, int], estado: str | None, nivel_atribucion: int)` con la propiedad `score_parcial: int`.
  - `Senal(marca: str, dominio: str, score: int, evidencia: dict[str, int], estado: str | None, nivel_atribucion: int, detector_version: str)`.
  - `class Detector`: `__init__(self, cat: Catalogo)`, `version: str`, `candidatos(self, ev: Event) -> list[Candidato]` y `finalizar(self, c: Candidato, *, no_visto_24h: bool, llave_repetida: bool) -> Senal | None`.
  - `cargar_detector(directorio: Path = ESTATICOS) -> Detector`.

**Reglas** (cada clave de `puntos` es `"<regla>:<término del catálogo>"`; una regla con peso 0 no aparece):
- `marca_token`: una etiqueta evaluable contiene un `nombre` de la marca, o un token es un `corto` y otro token del mismo dominio está en su `contexto`.
- `distancia_edicion`: un token está a distancia Damerau-Levenshtein de 1 a `distancia_max` de la etiqueta registrable de un oficial con ≥ `distancia_largo_minimo` letras (`rapidfuzz.distance.DamerauLevenshtein`, con `score_cutoff`). Se elige Damerau porque cuenta la transposición como un error (`bnaorte`).
- `homoglifo`: el esqueleto de una etiqueta con algún carácter no ASCII o dígito contiene un `nombre` o una etiqueta oficial que la etiqueta original no contiene.
- `estructura_gob`: la parte evaluable unida con puntos contiene `gob[-.]?mx`. La marca es `marca_estructura_gob`.
- `oficial_inexistente`: una etiqueta sin guiones contiene la etiqueta de un inexistente.
- `servicio_estatal`: un token de estado y un token de `servicios_estatales` en el mismo dominio. La marca es `marca_estatal`.
- `engano`: un token por cada palabra de `engano`, hasta `engano_max` puntos en total.
- `tld_abusado`: el sufijo público está en `tlds_abusados`; nunca en una plataforma.
- `dv_corta`: `validation_type == "DV"` y una vigencia ≤ `dv_corta_dias`.
- `no_visto_24h` y `llave_repetida` solo se suman en `finalizar`.
- **Atribución (spec §5.6b):**
  - Nivel 1: token de estado y `estructura_gob` en el mismo dominio.
  - Nivel 2: token de estado y servicio estatal.
  - Nivel 3: lo demás, con `estado = None`.

`candidatos` normaliza cada SAN, descarta los oficiales, agrupa por `Partes.dominio`, evalúa la unión de las etiquetas evaluables de cada dominio y devuelve un candidato por cada (dominio, marca) con al menos una regla de identidad. Los eventos con `parse_error` o sin `not_before` devuelven `[]`.

- [ ] **Step 1: Pruebas que fallan** (con el catálogo de prueba y nombres sintéticos). `ev(sans, validacion="OV", dias=398)` arma un `Event` de prueba. Con el valor por omisión, `dv_corta` no dispara y los puntos esperados son exactos.

```python
def test_dv_corta_suma_solo_con_dv_y_vigencia_corta():
    assert det.candidatos(ev(["bbva-seguridad.com"], validacion="DV", dias=90))[0].puntos["dv_corta:90"] == 1
    assert "dv_corta:90" not in det.candidatos(ev(["bbva-seguridad.com"], validacion="DV", dias=200))[0].puntos

def test_marca_en_etiqueta_con_palabra_de_engano():
    [c] = det.candidatos(ev(["bbva-seguridad.com"]))
    assert (c.marca, c.dominio, c.puntos) == ("bbva", "bbva-seguridad.com", {"marca_token:bbva": 3, "engano:seguridad": 1})

def test_oficiales_y_gob_mx_nunca_son_candidatos():
    assert det.candidatos(ev(["www.bbva.mx", "x.sat.gob.mx", "otra-cosa.gob.mx"])) == []

def test_marca_corta_no_cuenta_como_subcadena():
    assert det.candidatos(ev(["satelite-cfdi.com", "nuevo-menu.com"])) == []

def test_marca_corta_sin_contexto_no_cuenta():
    assert det.candidatos(ev(["sat-noticias.com"])) == []
    assert det.candidatos(ev(["sat-cfdi.com"]))[0].puntos["marca_token:sat"] == 3

def test_distancia_de_edicion_y_transposicion():
    assert "distancia_edicion:banorte" in det.candidatos(ev(["bannorte.com"]))[0].puntos
    assert "distancia_edicion:banorte" in det.candidatos(ev(["bnaorte.com"]))[0].puntos

def test_distancia_ignora_oficiales_cortos():
    assert det.candidatos(ev(["hsbd.com"])) == []

def test_homoglifo_cirilico():
    assert "homoglifo:banorte" in det.candidatos(ev(["bаnorte.com"]))[0].puntos

def test_estructura_gob_y_oficial_inexistente():
    assert {c.marca for c in det.candidatos(ev(["sat.gob.mx.pagos.com"]))} == {"gobmx", "sat"}  # "gob" es contexto de sat
    puntos = {k for c in det.candidatos(ev(["pension-bienestar.com"])) for k in c.puntos}
    assert "oficial_inexistente:pensionbienestar" in puntos

def test_engano_topado_y_tld_abusado():
    [c] = det.candidatos(ev(["bbva-login-verifica-pago.top"]))
    assert sum(v for k, v in c.puntos.items() if k.startswith("engano:")) == 2
    assert c.puntos["tld_abusado:top"] == 1

def test_plataforma_marca_el_subdominio():
    [c] = det.candidatos(ev(["banorte-login.vercel.app"]))
    assert c.dominio == "banorte-login.vercel.app" and "tld_abusado:app" not in c.puntos

def test_certificado_multi_dominio_solo_marca_al_impostor():
    sans = [f"cliente{i}.com" for i in range(50)] + ["bbva-seguridad.com"]
    assert [c.dominio for c in det.candidatos(ev(sans))] == ["bbva-seguridad.com"]

def test_atribucion_por_estado():
    [c] = det.candidatos(ev(["predial-cdmx-pago.com"]))
    assert (c.marca, c.estado, c.nivel_atribucion) == ("gobierno-estatal", "09", 2)

def test_finalizar_aplica_umbral_y_consultas():
    [c] = det.candidatos(ev(["bbva-noticias.com"]))                 # 3 puntos, umbral 4
    assert det.finalizar(c, no_visto_24h=False, llave_repetida=False) is None
    s = det.finalizar(c, no_visto_24h=True, llave_repetida=False)
    assert (s.score, s.evidencia["no_visto_24h"], s.detector_version) == (4, 1, det.version)

def test_evidencia_sin_pedazos_del_dominio():  # Global Constraints
    for c in det.candidatos(ev(["bbva-seguridad-xq7z.com", "bannorte-xq7z.com"])):
        assert all("xq7z" not in k for k in c.puntos)

def test_sans_raros_no_lanzan():              # Review Focus 1
    raros = ["xn--zz", "", "1.2.3.4", "*.", "*.bbva-seguridad.com", "a" * 300, ".."] + [f"x{i}.com" for i in range(200)]
    det.candidatos(ev(raros))                  # no lanza

def test_parse_error_no_da_candidatos():
    assert det.candidatos(ev_parse_error()) == []
```

- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest pruebas/unit/test_detector.py -v`
- [ ] **Step 3: Implementar** `deteccion/detector.py`. Los índices (nombre → marca, corto → marca, etiquetas oficiales por largo y esqueletos de las marcas) se arman una vez en `__init__`.
- [ ] **Step 4: Correr.** `uv run pytest` → todo pasa.
- [ ] **Step 5: Medir el costo.** `uv run python -m pruebas.carga.medir_detector`, que pasa los eventos reales de `pruebas/fixtures/` (el tile de ParcelYard y las entradas de Elephant) por `cargar_detector().candidatos` 20 veces y escribe la media y el p95 en `pruebas/resultados/AAAA-MM-DD-costo-detector.md`. Valor esperado: ≤ 300 µs por evento en la Mac. Si pasa, se perfila antes de seguir.
- [ ] **Step 6: Auditoría de Fable 5.2 high.** Los hallazgos confirmados se corrigen con su prueba; los descartados se anotan en la parada con el porqué.
- [ ] **Step 7: Commit.** `feat: reglas del detector de suplantación con evidencia y atribución por estado`

### Task 4: tasa base en datos reales

Modelo: Opus 5.5, esfuerzo medium.

**Files:**
- Create: `deteccion/tasa_base.py`
- Test: `pruebas/unit/test_tasa_base.py`

**Interfaces:**
- Consumes: `cargar_detector`, `Detector.candidatos`, `Detector.finalizar`, `ingesta.conexion.conectar`, las tablas `entradas` y `conteos_bucket`.
- Produces:
  - `buckets_de_la_ventana(sesion, log_id: str, horas: int, fraccion: float) -> list[int]`: buckets completos de `conteos_bucket` cuyo `ts_max` cae en la ventana. Con `fraccion` < 1 se toma uno de cada `round(1/fraccion)`, para cubrir todo el día con menos CPU.
  - `medir(eventos: Iterable[Event], det: Detector, horas_cubiertas: float) -> Medicion`.
  - `Medicion`, con estos campos:
    - candidatos únicos por (dominio, marca);
    - por marca, cuántos llegan a cada score (3 a 8) en dos cotas: sin consultas, y con +1 de «no visto» y +2 si la llave se repite dentro de la muestra;
    - conteo por regla;
    - sufijo público de los candidatos (top 15);
    - el score con `dv_corta` en 1 y en 0;
    - la fracción de celdas marca × día con menos de 5 al umbral vigente;
    - µs por evento;
    - rangos de índices leídos y filas leídas.
  - `escribir_reporte(m: Medicion, ruta: Path) -> None`: Markdown con solo agregados.
  - `escribir_muestra_privada(m: Medicion, ruta: Path, k: int) -> None`: por marca, los `k` de mayor score y `k` al azar con semilla fija (dominio, FQDNs y puntos). Se niega a escribir fuera de `datos/privado/`.
  - CLI: `python -m deteccion.tasa_base --horas 24 --fraccion 0.25 --reporte pruebas/resultados/AAAA-MM-DD-HHMMZ-tasa-base.md --muestra datos/privado/tasa-base-AAAA-MM-DD.csv --k 20`. Se conecta como `analista` (solo `SELECT`) con `CASS_ANALISTA_PASS` del `.env`. La opción `--senales --horas 24` resume la tabla `senales` con el mismo formato (para la Tarea 7).

- [ ] **Step 1: Pruebas que fallan**, con una sesión falsa que devuelve filas de `entradas` y `conteos_bucket`:
  - `test_buckets_de_la_ventana_toma_uno_de_cada_k`
  - `test_medir_cuenta_un_dominio_una_vez_aunque_llegue_dos_veces` (precert y final)
  - `test_reporte_no_contiene_dominios`: ningún nombre sintético de las filas aparece en el Markdown.
  - `test_muestra_privada_se_niega_fuera_de_datos_privado`
  - `test_celdas_debajo_de_5`
  - `test_sensibilidad_dv_cambia_conteos` (con `dv_corta` en 1 y en 0)
- [ ] **Step 2: Implementar y correr** `uv run pytest`.
- [ ] **Step 3: Correr en la VM** en segundo plano: `git pull` de la rama, y luego `nohup uv run --env-file .env python -m deteccion.tasa_base --horas 24 --fraccion 0.25 ... > datos/privado/tasa-base.log 2>&1 &`.
  - Éxito: el reporte existe, cubre los dos logs y las 24 h, y el CPU de los nodos no pasa del p95 de la compuerta de capacidad (37 %) por más de 10 puntos.
  - Valor de alerta: si alguna marca pasa de 20,000 candidatos por día al umbral 4, se detiene. La clave `((marca), …)` de `senales` tendría que partirse por día antes de la Tarea 6.
- [ ] **Step 4: Commit** del script y del reporte de agregados. La muestra privada se queda en la VM. `feat: tasa base del detector en 24 h de CT real`

### Task 5: [André] calibración inicial (D23)

Claude explica los números con Opus 5.5 medium; si André quiere un segundo juicio sobre el umbral, Fable 5.2 high como revisor adversarial.

- [ ] **Step 1 [André]:** leer el reporte de la Tarea 4 y, en la VM, la muestra privada (solo nombres, sin abrir ningún sitio).
- [ ] **Step 2 [André]:** editar `marcas.yaml` y `reglas.yaml`:
  - qué palabras son `nombres`, `cortos`, `contexto` o `engano`;
  - pesos y umbral;
  - `dv_corta` (0 o 1);
  - `tlds_abusados` con su fuente en `FUENTES.md`;
  - si `servicio_estatal` entra.
  
  Sube `version` de `reglas.yaml` a `0.2.0`.
- [ ] **Step 3: Claude** vuelve a correr `tasa_base` con la configuración nueva sobre la misma ventana (si sigue dentro de las 24 h) o la siguiente, y reporta el cambio en agregados.
- [ ] **Step 4: Commit** con la firma de André. `feat: calibración inicial del detector (reglas 0.2.0)`

### Task 6: tabla `senales` y escritura desde el consumidor

Modelo: Opus 5.5, esfuerzo high. Al cerrar, **auditoría de Fable 5.2 high** de la integración: al menos una vez, idempotencia y que nada atasque al worker.

**Files:**
- Create: `infra/cql/002_senales.cql`, `pruebas/integracion/test_senales.py`
- Modify: `ingesta/store.py`, `ingesta/consumidor.py`, `infra/consumidor/Dockerfile`, `pruebas/integracion/test_esquema.py`, `pruebas/unit/test_consumidor.py`, `pruebas/unit/test_store_sin_red.py`

**Interfaces:**
- Consumes: `Detector.candidatos`, `Detector.finalizar`, `Candidato`, `Senal`.
- Produces:
  - `Store.__init__(self, session, concurrencia: int = 64, detector: Detector | None = None)`. Sin detector, `write_block` se comporta igual que en el Plan 1 (el verificador y las pruebas viejas no cambian).
  - `write_block` agrega a sus conteos `candidatos`, `senales` y `errores_detector`, y, si hubo errores, `primer_idx_error_detector`.
  - `Worker.run_once` emite `WARN errores_detector` con `log_id` e índice cuando el conteo es mayor que 0.

**Esquema** (`002_senales.cql`):
- `ct.senales`:
  - Clave `PRIMARY KEY ((marca), detectado_en, dominio)` con `CLUSTERING ORDER BY (detectado_en DESC, dominio ASC)`.
  - Columnas del spec §5.2: `tbs_sha256 blob`, `spki_sha256 blob`, `score int`, `evidencia frozen<map<text, int>>`, `detector_version text`, `sans frozen<list<text>>`, `issuer_cn text`, `validation_type text`, `not_before timestamp`, `not_after timestamp`, `log_id text`, `idx bigint`, `estado text`, `nivel_atribucion int`.
  - UCS y sin TTL.
  - **`detectado_en` = `not_before` del certificado**, para que el precert, el final y las copias en los dos logs caigan en la misma fila (como D8). La serie diaria cuenta por día de emisión.
- `ct.llaves_senal`: `PRIMARY KEY ((spki_sha256), dominio)`, UCS y sin TTL.

**Orden dentro de `write_block`:**
1. Correr `candidatos` por evento dentro de `try`; una excepción suma a `errores_detector` y sigue con el siguiente evento.
2. Leer, antes de escribir el bloque y con `execute_concurrent`:
   - `SELECT tbs_sha256 FROM ct.por_dominio WHERE dominio_registrado = ? LIMIT 2`, solo si `dominio == dominio_registrado`; en plataformas que no están en la PSL, `no_visto_24h` es `False`;
   - `SELECT dominio FROM ct.llaves_senal WHERE spki_sha256 = ? LIMIT 2`.
3. `no_visto_24h`: ninguna fila de `por_dominio` con otro `tbs_sha256`.
4. `llave_repetida`: otra fila de `llaves_senal` con otro dominio, u otro candidato del mismo bloque con la misma llave y otro dominio. Esto lo hace determinista sin importar el orden.
5. `finalizar`, y luego agregar las inserciones de `senales` y `llaves_senal` a las mismas `sentencias` del bloque.

- [ ] **Step 1: Pruebas que fallan.**
  - Unitarias, con una sesión falsa:
    - `test_sin_detector_no_cambia_nada`
    - `test_error_del_detector_no_atasca_el_bloque` (un detector que lanza: el bloque devuelve conteos con `errores_detector == 1` y las filas de `entradas` igual van)
    - `test_worker_avisa_errores_detector`
  - De integración (`-m integration`, Cassandra de la Mac), con el catálogo de prueba y una marca `test-<uuid8>` que se borra al terminar:
    - `test_senal_se_escribe_con_evidencia_y_detectado_en_igual_a_not_before`
    - `test_senal_idempotente_precert_final_y_dos_logs` (3 escrituras dan 1 fila)
    - `test_oficial_no_escribe_senal`
    - `test_llave_repetida_entre_dos_dominios`
    - `test_no_visto_24h_falso_si_hay_otro_certificado_del_dominio`
  - `test_esquema.py`: `TABLAS = TABLAS_PLAN_1 | {"senales", "llaves_senal"}`, y las dos nuevas en `test_tablas_permanentes_sin_ttl`.
- [ ] **Step 2: Implementar** la migración, el store, el consumidor (`_store_real` pasa `detector=cargar_detector()`) y el Dockerfile (`COPY deteccion ./deteccion` y `COPY datos/estaticos ./datos/estaticos`).
- [ ] **Step 3: Correr en la Mac.** `uv run --env-file .env python infra/init_db.py --rf 1 --ttl 7200 --gc-grace 3600` → `Migración aplicada: 002_senales.cql`. Luego `uv run pytest -m integration` y `uv run pytest` → todo pasa.
- [ ] **Step 4: Ensayo en dev.** Levantar un consumidor 15 minutos y revisar que las líneas `bloque` traigan `candidatos` y `senales` y que `errores_detector` sea 0. Al terminar, `docker compose stop`.
- [ ] **Step 5: Auditoría de Fable 5.2 high.** Se corrige lo confirmado, con su prueba.
- [ ] **Step 6: Commit.** `feat: tabla senales y escritura desde el consumidor`

### Task 7: despliegue en la VM

Modelo: Opus 5.5, esfuerzo high. Requiere D23.

- [ ] **Step 1:** en la VM, `git pull` de la rama y el `init_db.py` de producción, el mismo comando de `infra/azure.md`. Esperado: `Migración aplicada: 002_senales.cql` y ningún cambio de TTL.
- [ ] **Step 2:** `docker compose build consumidor-parcelyard2027h1 consumidor-elephant2027h1`. Luego `docker compose up -d consumidor-parcelyard2027h1`, esperar 10 minutos y revisar `docker compose logs --since 10m`: líneas `bloque` con `senales`, `errores_detector` en 0 y el lag de vuelta en menos de 2 bloques. Después, lo mismo con Elephant. El checkpoint garantiza que el reinicio no pierde entradas.
- [ ] **Step 3: Compuerta de 60 minutos** con `pruebas/carga/muestrear_capacidad.sh`. Criterio: p95 de CPU ≤ 60 %, sin `worker_atascado`, lag medio < 2 bloques y 0 OOM. El verificador sigue con 0 faltantes. Resultado: `pruebas/resultados/AAAA-MM-DD-HHMMZ-capacidad-detector.md`.
- [ ] **Step 4: A las 24 h,** `python -m deteccion.tasa_base --senales --horas 24 --reporte pruebas/resultados/AAAA-MM-DD-senales-24h.md`, con conteos por marca, regla, nivel y estado, y las celdas < 5. Se compara con la tasa base de la Tarea 5 y se explica cualquier diferencia de más del doble.
- [ ] **Step 5: Commit.** `test: detector en producción con compuerta de capacidad y primeras 24 h de señales`

### Task 8: validación

Modelo: Opus 5.5, esfuerzo medium.

**Files:**
- Create: `deteccion/validacion.py`
- Test: `pruebas/unit/test_validacion.py`

**Interfaces:**
- Consumes: `cargar_detector`, `Detector`, `Catalogo`.
- Produces:
  - `mutaciones(dominio: str, engano: Sequence[str]) -> dict[str, list[str]]`, con las clases `omision`, `repeticion`, `transposicion`, `sustitucion_teclado`, `homoglifo`, `cambio_tld`, `marca_incrustada` y `plataforma`. Es determinista.
  - `recall_sintetico(det: Detector) -> dict[str, tuple[int, int]]`: detectadas y total por clase, con `no_visto_24h=True` y `llave_repetida=False`, como un dominio nuevo y aislado.
  - `senales_en_oficiales(det: Detector) -> int`: tiene que dar 0.
  - `senales_en_tranco(det: Detector, ruta_lista: Path, top: int) -> dict[str, int]`.
  - `precision_en_k(etiquetas: Path) -> tuple[float, float, float]`: precisión con su intervalo de Wilson al 95 %.

- [ ] **Step 1: Pruebas que fallan:**
  - `test_mutaciones_deterministas_y_por_clase`
  - `test_ninguna_mutacion_es_el_oficial`
  - `test_oficiales_reales_dan_cero_senales`, con el catálogo real
  - `test_precision_en_k_con_wilson` (40 de 50 da 0.80, con un intervalo que contiene 0.80)
- [ ] **Step 2: Implementar y correr** `uv run pytest`.
- [ ] **Step 3: Tranco.** Bajar la lista con su ID fijado en `FUENTES.md` a `datos/descargas/` y contar las señales en el top 100,000. Los nombres van a `datos/privado/`, porque son sitios populares, probablemente legítimos, y sirven para encontrar oficiales que faltan. Al reporte solo va el conteo por marca.
- [ ] **Step 4 [André]: precisión en los primeros K.** `tasa_base --senales --muestra` exporta las 50 señales de mayor score y 50 al azar a `datos/privado/`. André etiqueta cada nombre como suplantación, benigno o no sé, sin visitar nada, y Claude calcula la precisión con su intervalo.
- [ ] **Step 5:** escribir `pruebas/resultados/AAAA-MM-DD-validacion-detector.md`, solo con agregados:
  - recall sintético por clase;
  - 0 en oficiales;
  - señales en Tranco;
  - precisión en los primeros K;
  - los límites declarados:
    - las mutaciones salen de los mismos oficiales que usa el score, así que miden cobertura y no el recall real;
    - una sola persona etiquetó;
    - las listas negras serán una cota inferior en la validación diferida del Plan 4.
- [ ] **Step 6: Commit.** `test: validación del detector con mutaciones, negativos y precisión en los primeros K`

### Task 9: documentación

Modelo: Opus 5.5, esfuerzo medium.

- [ ] **Step 1: Claude** agrega al README:
  - el diccionario de datos de `senales` y `llaves_senal`;
  - una sección técnica del detector: el flujo, dónde corre, el costo medido, la tasa base y la validación, con enlaces a los resultados.
- [ ] **Step 2: Claude** crea `docs/detector.md` con una ficha por regla: id, qué mide, peso actual, desde qué versión, precedente (Drichel, Tian, Nowak, Phishing Catcher), punto ciego conocido y cómo se prueba. Los campos «por qué este peso» y «punto ciego» quedan como `[André]`.
- [ ] **Step 3 [André]:** escribe esos campos y el párrafo analítico del README sobre lo que mide y lo que no mide el detector.
- [ ] **Step 4: Claude** actualiza el spec:
  - §5.3: la tabla de pesos con la versión vigente, «primera vez» renombrada a `no_visto_24h` («no visto en ~24 h en estos dos logs»), `detectado_en = not_before` y la regla `servicio_estatal`;
  - el Anexo A: `becasbenitojuarez.gob.mx` como oficial;
  - las menciones viejas de «~7-dic»: el spec, línea 34, y el Plan 1, línea 44.
- [ ] **Step 5: Revisión final de la rama** con Fable 5.2 high y el Review Focus. Después, PR listo y merge de André.
- [ ] **Step 6: Commit.** `docs: detector de suplantación en el README, fichas de reglas y spec al día`

---

## Fuera de este plan

- **Validación diferida a 7 y 30 días** con Safe Browsing v5 (`hashes.search`, que solo manda prefijos de hash): Plan 4, cuando ya hayan pasado los días.
- **Relleno desde el 21-nov:** D25.
- **WCC de campañas** con exclusión de `plataformas.txt`: Plan 3, que reutiliza este archivo.
- **Lista blanca financiera** (SIPRES de la CONDUSEF, padrón de la CNBV): limitación declarada. La Tarea 8 la ataca en parte con Tranco.
