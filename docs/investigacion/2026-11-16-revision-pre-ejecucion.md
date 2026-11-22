# Revisión previa a la ejecución: diseño y Plan 1

Fecha: 16 de noviembre de 2026. Revisa el spec `docs/superpowers/specs/2026-11-15-huella-digital-design.md` y el plan `docs/superpowers/plans/2026-11-15-plan-1-infra-ingesta-avance.md`.

Método: 6 spikes con datos reales en Docker, 7 revisores, 174 hallazgos crudos que quedaron en 105 al fusionar duplicados. 75 pasaron por verificación adversarial con 2 verificadores cada uno y sobrevivieron 75. Un crítico de completitud agregó 7 hallazgos y sobrevivieron 7. 34 de severidad baja quedaron sin verificar. En total fueron 126 agentes y unas 9 h 21 min.

Cómo leerlo: las **decisiones** (D1-D19) son de André. Los **cambios** ([1]-[34]) son correcciones verificadas al spec y al plan. Los **pospuestos** van a planes posteriores, los **descartados** se refutaron y los **no verificados** son notas de severidad baja.

## Veredicto

Revisé las 75 hallazgos H y los 7 C con sus dos verificaciones, los 6 spikes, el spec y el Plan 1, y comprobé por mi cuenta tres cosas que faltaba cerrar. (1) El Dockerfile combinado de Cassandra construye, el nodo queda healthy en ~60 s con 'Datacenter: dc1' y aplica snitch, compactadores, commitlog, cachés, heap de 1024M y MaxDirectMemorySize de 512M; en reposo usa 1,709 de 2,304 MiB de memoria anónima. (2) Un .env en la raíz con COMPOSE_FILE funciona corriendo `docker compose` desde la raíz sin -f; con -f falla con el mensaje del `:?`. (3) Con pythonpath=['.'] y addopts "-m 'not integration'", `pytest` corre solo los unitarios y `pytest -m integration` lo invierte.

VEREDICTO. La arquitectura se sostiene: CT, dos workers en Python, Cassandra 5.0.9 con 3 nodos y Neo4j 5.26 con GDS bajo demanda. Los spikes la corrieron en arm64 con datos reales: 0 parse_error en 45,824 entradas, 3 nodos UN en 3 min 31 s, y GDS más el modo solo lectura funcionan en Community.

Pero el Plan 1, tal como está escrito, falla en 6 puntos críticos. Todos se arreglan con texto:
- El test del tile espera 143 x509; el tile tiene 158 x509 y 98 precert. Además pytest corre sin pythonpath.
- `entries` es palabra reservada de CQL; la tabla pasa a llamarse `entradas`.
- El snitch deja el DC como `datacenter1`, no `dc1`.
- Una clave de partición vacía congela al worker para siempre.
- El constructor de tldextract lanza ValueError.
- La Tarea 7 usa comandos que no existen en la VM.

Hay 7 hallazgos altos:
- El healthcheck queda unhealthy después de init_db.
- La VM está en la Tarea 7, aunque es la dependencia más lenta.
- Con 1200M y 2g, cada nodo deja 145-330 MiB de margen y ya tuvo un OOM.
- La compuerta no ve el OOM, la CPU ni el atraso.
- No hay calendario ni hora de merge. La Entrega 2 es el lunes 23-nov a las 17:30 y cuenta lo que esté en main.
- El correo al profesor no tiene paso.
- Los Planes 2-4 no caben sin cortes.

Además, el Free Trial de Oracle (US$300 por 30 días) permite usar 4 OCPU y 24 GB durante todo el curso.

SUPERPOWERS 7.0.2. El encabezado del plan exige subagent-driven-development o executing-plans. Las dos skills ordenan 'continuous execution' y 'rulings, not stalls', y eso choca con las paradas de André. using-superpowers da precedencia a las instrucciones del usuario, así que basta escribir la regla en el plan. También:
- finishing-a-development-branch corre la suite completa; por eso hace falta el addopts.
- Falta la revisión final de la rama completa.
- El workspace .superpowers/sdd/ ya se ignora solo y no necesita commit.

NÚMEROS CLAVE
- Tasa: ParcelYard 241-261/s y Elephant 183-218/s, unos 444-470 eventos/s.
- Parseo: 62-91 µs por entrada. Escritura con RF1: 347-415 µs de servidor y 380-470 µs de cliente por evento, con 3.03 escrituras por evento.
- 3 nodos en la Mac: 1.73 núcleos a 1,500 escrituras/s.
- Disco: 86 GB con RF3 y 28 h de retención (56 GB con blob y frozen).
- Neo4j: con heap 1g fijo, el pico es de ~2.0 GiB. En la Mac funciona con 1.5g; con 1g muere al arrancar.

RESULTADO: 34 cambios (6 críticos, 7 altos, 19 medios y 2 bajos), 19 decisiones de André (6 son para hoy), 21 pospuestos, 24 descartados y 37 no verificados.

Orden sugerido para aplicarlos:
1. Hoy, antes de la Tarea 1: decisiones D1-D6 y cambios [1], [8], [9], [12] y [14].
2. Antes de la Tarea 3: D7-D11 y cambios [2], [3], [7], [10], [15], [16], [19], [20], [21] y [22].
3. Lo demás, antes de la tarea que lo usa.

No escribí el .md: las reglas del entorno lo prohíben a los subagentes (ver reporte_md_path).

## ¿Hay que replantear?

**Sí.**

Sí. No hay que cambiar la arquitectura, pero sí cuatro cosas de enfoque:

1) EL ORDEN. La VM y el correo al profesor pasan a una Tarea 0 hoy, lunes 16 (feriado), en paralelo con la Tarea 1.
- Hoy la VM está en el Step 2 de la Tarea 7, después de 6 paradas, y bloquea los 3 nodos, Neo4j, la compuerta y la evidencia de la etapa 2.
- La capacidad A1 puede tardar días, y la región de origen es irreversible (en México solo hay 1 AD).
- Compuertas con fecha: el miércoles 18 a las 20:00 se escala la capacidad; el viernes 20 a las 20:00, si no hay VM, plan B en la Mac.

2) EL TAMAÑO DE LA VM DURANTE EL CURSO. El Free Trial (US$300 por 30 días) paga 4 OCPU y 24 GB hasta ~16-dic, después del cierre.
- Quita el riesgo de CPU: con 2 vCPU la proyección, sin medir, da 1.2-2.9 vCPU de uso.
- Quita el margen estrecho de memoria por nodo.
- La compuerta de 12 GB pasa a ser informativa y no requisito del avance.
- Hay que bajar a 2/12 o pasar a pago antes del día 30; si no, Oracle deshabilita todas las A1.
- Si la cuenta no tiene trial, se queda la opción A, con heap de 1024M y 2304m y la compuerta corregida.

3) EL MODO DE EJECUCIÓN. Las skills que exige el encabezado del plan ordenan ejecución continua y que el ejecutor decida solo. Hay que escribir en el plan:
- qué detiene la ejecución: las paradas de André, las decisiones de criterio y los pasos [André];
- que no se usa worktree.

4) QUÉ SE GUARDA PERMANENTE DESDE EL DÍA 1. Todo lo que escribe el Plan 1 caduca a las 24 h, y los agregados y el detector empiezan en los Planes 2-4.
- Sin un registro durable (conteos y cobertura por bucket, y gob_mx), el README no podrá afirmar '0 perdidos' para todo el periodo ni tendrá semanas de tendencia.
- Elephant con más de ~5 días ya no se relee barato.
- Se decide antes de la Tarea 3 porque cambia el esquema.

Ajustes de alcance que no son de enfoque, pero conviene asumir ya:
- La etapa 2 va completa en el README, no en docs/arquitectura.md.
- Neo4j con control de acceso se demuestra en la Mac, sin depender de la VM.
- Hace falta evidencia mínima de escritura y de latencia.
- El modelo de datos se fija antes de la Tarea 3: `entradas`, claves con not_before, si se queda `certificates`, frozen/blob/UNSET y un lote por partición.

## Comprobaciones de la sesión principal (16-nov)

- **Canvas** (copia local sincronizada el 6-nov). "Proyecto Final - Entrega 2" vence el 2026-11-23 a las 23:30 UTC, es decir, el lunes 23 a las 17:30 en CDMX. La Reposición es el 27-nov a las 15:00 y el Parcial 2 el 30-nov a las 17:30; los dos están marcados como tentativos.
- **Repo `mavasbel-itam/stream-consumers`** (anuncio de Canvas del 19-oct). Su README trae la fila `ct` con 263.575 ev/s, 24 de 24 y "passes (certain)".
- **Docker.** Los spikes no dejaron contenedores. Se borraron los 131 volúmenes anónimos sin uso creados el 15 y 16-nov (~8.5 GB) y la imagen de prueba `vh07p-cassandra:5.0.9`. Los contenedores y volúmenes anteriores de André no se tocaron.

## Decisiones de André (19)

### D1. [Hoy, Tarea 0] ¿Puedes abrir la cuenta de Oracle (con tarjeta de crédito o de débito que funcione como crédito, y sin haber tenido cuenta antes)? ¿En qué región de origen? Esa elección es irreversible y las A1 gratis solo se crean ahí.

Opciones:

- (a) mx-queretaro-1 o mx-monterrey-1: están cerca, pero tienen 1 AD; si no hay capacidad, solo queda esperar o escalar
- (b) una región de 3 AD (us-ashburn-1, us-phoenix-1 o us-chicago-1): da más dominios donde reintentar, y la latencia no afecta ni a SSH ni a la lectura de los logs
- (c) si no hay tarjeta válida o ya tuviste cuenta: no hay trial; el avance se hace en la Mac y se busca otra salida

**Recomendación:** (b) si aparece en el formulario; (a) solo si prefieres México, aceptando que es más probable tener que escalar el 18.

**Por qué:** No hay datos de capacidad por región. Lo que sí está verificado es que con 1 AD no aplica el 'reintentar en otro AD' del plan.

### D2. [Hoy] ¿Con qué forma corre la VM durante el curso?

Opciones:

- (A) Free Trial con 4 OCPU/24 GB desde el día 1, por ~US$0, con los mismos límites por contenedor; 5 días antes de que termine (~16-dic) se baja a 2/12 o se pasa a pago
- (B) 2/12 con la compuerta; si falla, se sube a 4/24 con el crédito y se baja antes del día 30
- (C) pago por uso desde el alta con 4/24: irreversible, ~US$27-28 al mes

**Recomendación:** (A).

**Por qué:** Quita el riesgo de CPU (proyección de 1.2-2.9 vCPU sin medir) y el de memoria durante todo el curso, sin cambiar el diseño.

### D3. [Hoy] Si el miércoles 18 a las 20:00 sigue saliendo 'Out of host capacity', ¿qué autorizas? ¿Y aceptas el plan B si el viernes 20 a las 20:00 no hay VM?

Opciones:

- (a) pasar a pago por uso con presupuesto y alerta (la 2/12 sigue gratis; el cambio tarda 1-2 días y retiene ~US$100)
- (b) usar el crédito en la forma que sí esté disponible y bajarla antes del día 30
- (c) seguir reintentando
- Plan B: avance con 1 nodo en la Mac con los consumidores reales, más una demo de 3 nodos (heap 512M + swap, ya probada) y Neo4j en la Mac, documentado como provisional

**Recomendación:** (a), y aceptar el plan B.

**Por qué:** Según la FAQ, la capacidad puede tardar días. Sin VM no hay 3 nodos, y el plan B conserva una demostración honesta.

### D4. [Hoy] Correo al profesor: ¿lo mandas hoy o mañana? ¿Qué alcance asumimos si no contesta antes del miércoles 18?

Opciones:

- (a) Plan 1 más una etapa 3 mínima: percentiles, carga sin pérdida y caída de un nodo (~4 h, en [27])
- (b) el Plan 1 tal cual
- (c) esperar su respuesta

**Recomendación:** (a), y quitar la pregunta del Educator Program.

**Por qué:** No hay clase antes del 23 y el enunciado no dice qué cubre la Entrega 2. El `ct` del profesor ya pasa sus pruebas, así que el riesgo de rechazo es bajo.

### D5. [Hoy, antes de la Tarea 1] ¿Cómo se ejecuta el plan y cómo revisas?

Opciones:

- Ejecutor A: executing-plans en esta sesión, con una revisión final de toda la rama
- Ejecutor B: subagent-driven-development (más caro; solo ves resúmenes)
- Paradas 1: bloqueantes, una por tarea (L19)
- Paradas 2: por tarea pero no bloqueantes; Claude sigue con la siguiente tarea independiente y tú revisas en 2 ventanas al día; las decisiones y los pasos [André] sí bloquean
- Paradas 3: por bloques
- Sin worktree: rama en el checkout principal

**Recomendación:** A + 2 + sin worktree.

**Por qué:** Con ~10 paradas no cabe en 7 días. La skill manda ejecutar sin pausas, así que la regla debe quedar escrita en el plan.

### D6. [Hoy] ¿Autorizas un push diario de la rama? ¿A qué hora se fusiona a main?

Opciones:

- (a) push al cerrar cada tarea, PR en borrador desde la Tarea 1 y merge el lunes 23 a las 15:00 a más tardar, con la etiqueta entrega-2
- (b) merge el domingo 22 a las 22:00
- (c) un PR y un merge por tarea

**Recomendación:** (a); y fusionar aunque el profesor no haya contestado, porque la etapa 1 vieja queda en la etiqueta entrega-1.

**Por qué:** Lo que cuenta es main a las 17:30, y hoy el spec y el plan solo viven en tu Mac.

### D7. [Antes de la Tarea 3] ¿Cuánta memoria le damos a cada nodo de Cassandra?

Opciones:

- (a) heap 1024M, direct 512M, cachés de 64MiB y mem_limit/memswap de 2304m (medido y verificado hoy)
- (b) 1200M con 2560m (sin medir; la suma queda al ras)
- (c) 1200M/2g y confiar en la compuerta

**Recomendación:** (a), con el mismo perfil en 12 y en 24 GB. Si la memoria anónima pasa de ~1.9 GiB y al host le sobra RAM, primero se sube el mem_limit.

**Por qué:** Es la única opción medida con margen; con 1200M/2g hubo un OOM real.

### D8. [Antes de la Tarea 3] ¿Qué representa una fila de por_dominio (y, más adelante, de senales)? ¿Y qué hacemos con primer_*?

Opciones:

- (A) un certificado por dominio registrado: clave ((dominio_registrado), not_before, tbs_sha256)
- (B) una aparición en el log: visto_en = log_timestamp, con 1 a 4 filas por certificado
- (C) dejarlo sin definir
- primer_*: renombrarlo a ultimo_* o quitarlo junto con la tabla

**Recomendación:** (A), y ultimo_* si se queda certificates.

**Por qué:** Es idempotente frente a reintentos, a la pareja precert/final y a los dos logs.

### D9. [Antes de la Tarea 3] ¿Qué hacemos con la tabla certificates?

Opciones:

- (a) quitarla y agrupar por tbs_sha256 al leer y en la limpieza de la etapa 4
- (b) adelgazarla
- (c) conservarla con blob, frozen y ultimo_*

**Recomendación:** (a); con la VM de 24 GB, (c) también es aceptable.

**Por qué:** Se lleva ~1/4-1/3 de la CPU y ~40 % del disco para deduplicar 16-22 %, y nadie la lee.

### D10. [Antes de la Tarea 4] ¿Apruebas un lote UNLOGGED de una sola partición para las filas de entradas?

Opciones:

- Sí: cambia spec L103 y plan L318; ~25 % menos CPU en el servidor y ~20 % en el cliente
- No

**Recomendación:** Sí.

**Por qué:** Cada bloque cae en un solo bucket, así que el lote es una mutación sin batchlog.

### D11. [Antes de la Tarea 3] ¿Desde cuándo guardamos evidencia y conteos permanentes?

Opciones:

- (a) en el Plan 1: conteos_bucket con un verificador continuo (~3 h) y gob_mx desde la Tarea 4 (~45 min)
- (b) en la primera tarea del Plan 2: se pierden ~4-6 días
- (c) como está ahora (Plan 4)

**Recomendación:** (a).

**Por qué:** Es lo único que no se recupera barato, y con eso se puede afirmar '0 perdidos' y tener semanas de datos.

### D12. [Antes de la Tarea 7] ¿Neo4j con control de accesos se demuestra en la Mac?

Opciones:

- (a) Tarea 7b, en la Mac (2-3 h)
- (b) solo en la VM

**Recomendación:** (a).

**Por qué:** La etapa 2 pide OLAP con control de accesos, y así no depende de Oracle.

### D13. [Antes de la Tarea 7] ¿Cómo mostramos el sharding si RF = N = 3? ¿La caída de un nodo entra en el Plan 1?

Opciones:

- (a) solo con el anillo
- (b) un keyspace demo con RF 1
- (c) un keyspace demo con RF 2 y ~10,000 filas reales (~60-76 % por nodo)
- (d) bajar ct a RF 2 (no)
- Caída de un nodo: en el Plan 1 si hay VM antes del 21

**Recomendación:** (c), y la caída en el Plan 1 si hay tiempo.

**Por qué:** Con RF = N = 3, status muestra 100 % en cada nodo y el reparto no se ve.

### D14. [Antes de la Tarea 7] ¿Qué hacemos con Elephant2027h1?

Opciones:

- (A) conservarlo, con avisos y con Monument comentado como respaldo
- (B) igual, pero con PlumbersArms (Google) de respaldo
- (C) cambiar ya a Monument

**Recomendación:** (A).

**Por qué:** Hoy es usable (207-218/s), el riesgo antes del 7-dic es bajo y se conservan los dos protocolos.

### D15. [Antes de la Tarea 9 Step 2] ¿Qué plazo de supresión aplicamos a lo que no tiene TTL, y qué base legal?

Opciones:

- (a) al cierre del curso
- (b) 8-ene-2027
- (c) ~30-jun-2027, si sigue el artículo de APWG
- (d) TTL de 180 días
- Base legal: no invocar 'fuente pública'; usar minimización, disociación y fin estadístico

**Recomendación:** (c) si sigue lo de APWG; si no, (a). Y la base legal propuesta.

**Por qué:** El art. 10 de la LFPDPPP exige suprimir los datos al cumplirse la finalidad, y la de §9 incluye ese artículo.

### D16. [Antes de la Tarea 9 Step 2] ¿Qué hacemos con la divulgación responsable (L356)?

Opciones:

- (A) quitarla del curso
- (B) un solo lote al cierre: revisión manual sin visitar, enviado solo a Safe Browsing y a la marca como 'candidato no verificado', y registrado (1-2 h)
- (C) reportes semanales y al registrar

**Recomendación:** (B).

**Por qué:** Sin visitar no se confirma nada, y reportar antes del corte sesga la métrica.

### D17. [Antes de los Planes 2-4] ¿Qué alcance tiene la regla 'cero contacto' y dónde queda escrita?

Opciones:

- (A) sin DNS, HTTP, capturas, WHOIS/RDAP ni servicios de terceros; solo los feeds descargados
- (B) A más GSB por prefijo de hash
- (C) permitir reputación con el dominio en claro
- Dónde: spec §7 y memoria local, o también un CLAUDE.md versionado

**Recomendación:** (A), en §7 y en la memoria local.

**Por qué:** La lectura de papers recomienda lo prohibido, y un CLAUDE.md dejaría rastro de Claude en el repo.

### D18. [Antes de la Tarea 9 Step 3] ¿Cómo cubrimos 'procesamiento distribuido' y 'cargas simultáneas'?

Opciones:

- (A) justificarlo en §6 y en el README, mover Q2 y Q3 a Neo4j y hacer una prueba mixta en el Plan 4
- (B) igual, dejando Q2 y Q3 en Cassandra
- (C) rangos de tokens en paralelo (no)

**Recomendación:** (A); para el 23 basta la justificación.

**Por qué:** La rúbrica acepta Neo4j, pero no puede faltar la justificación.

### D19. [Al cerrar el Plan 1] ¿Qué se recorta de los Planes 2-4 y cuántas horas tienes del 24-nov al 6-dic?

Opciones:

- (a) quitar el mapa por estado y la validación a 30/90 días; JSON opcional; 2-3 gráficas; validación a 7 días con los feeds de esta semana
- (b) lo de (a), más E3 solo con CompraNet 2023-2025 y ~20 dependencias
- (c) no recortar
- Horas: ~23-27 / ~36-40 / ~49-53
- Ancla: presentación el 7-dic, por confirmar

**Recomendación:** (a), y fijar ya tus horas reales.

**Por qué:** La rúbrica no pide el JSON ni el mapa; tu parte es de 30-45 h y en medio caen la Reposición y el Parcial 2.

## Cambios verificados (34)

### [1] Tarea 1: el tile 3214213 tiene 158 x509 y 98 precert (no 143), y `uv run pytest` no encuentra `ingesta` (H01)

Severidad: **critica**

**Por qué.**

El Paso 6 ('6 passed') es imposible con un parser correcto. Bajo TDD, lo tentador es 'arreglar' el parser hasta que dé 143, y eso clasificaría mal entry_type y tbs_sha256 sin aviso. Además, sin [build-system] ni pythonpath, pytest da ModuleNotFoundError aunque el código esté bien, y la suite completa que corre finishing-a-development-branch pediría Cassandra.

**Evidencia.**

Seis revisores bajaron el tile x003/x214/213: 376,879 B, sha256 4a808e6e…36f9 y cache-control immutable. Tres métodos independientes coinciden en 158 x509 y 98 precert, con leaf_index = 3214213·256+i en las 256 entradas: OID en bytes crudos (poison 98, SCT 158), un parser estricto y cryptography. El tile.py del agente previo ya imprimía '98 precerts'; el 143 venía de otro log. Con uv 0.9.26, sin pythonpath da ModuleNotFoundError y con pythonpath da 1 passed. En esta síntesis (pytest 9.2.0), con addopts "-m 'not integration'" `pytest` da '1 passed, 1 deselected', y `pytest -m integration` lo invierte.

**Cambio en el spec.**

Sin cambio.

**Cambio en el plan.**

- L95: '[tool.pytest.ini_options] con testpaths=["pruebas"], pythonpath=["."], addopts = "-m 'not integration'" y el marcador integration'.
- L99, al final: 'verifica 376,879 B y sha256 4a808e6edcb4f7be6a36bb3214cde88dddfb4c1834bc05f64cb11efc9ca136f9; si no coincide, falla'.
- L113: cambiar a `== 158` y agregar la línea `assert sum(r.entry_type == "precert" for r in raws) == 98`.
- L109: agregar `assert all(r.idx == 3214213*256 + i for i, r in enumerate(raws))`.
- Files: agregar `pruebas/conftest.py`, que marca como integration todo lo que esté en pruebas/integracion/.
- Global Constraints, viñeta nueva: 'Si un valor esperado del plan no coincide con los datos reales, se detiene la tarea y se reporta con evidencia; nunca se cambia el código para forzar el número.'

### [2] La tabla `entries` no se puede crear porque ENTRIES es palabra reservada de CQL; se renombra a `entradas` (H02)

Severidad: **critica**

**Por qué.**

`CREATE TABLE ct.entries` da SyntaxException, así que init_db se detiene en la primera tabla. Todo `FROM ct.entries` también falla: el test de idempotencia, el verificador, el job de agregados y la consulta puntual. Con comillas dobles funcionaría, pero habría que escribirlas en cada consulta y en cada statement.

**Evidencia.**

- En cassandra:5.0.9: `SyntaxException: line 1:30 no viable alternative at input 'entries'`.
- reserved_keywords.txt del jar (57 palabras) y el Apéndice A de CQL 5.0 marcan ENTRIES como reservada.
- En el driver 3.30.1, maybe_escape_name('entries') devuelve '"entries"'.
- `ct.entradas` y las otras 6 tablas se crean bien; es el único identificador reservado del esquema.

**Cambio en el spec.**

- Cambiar la tabla `entries` por `entradas`, sin comillas, en L132, L141, L142, L149, L261, L264, L276, L278 y L364. No tocar `get-entries` (L97 y L102).
- Agregar debajo de la tabla de 5.2: 'La tabla cruda se llama entradas: ENTRIES es palabra reservada de CQL (en 5.0.9, CREATE TABLE ct.entries da SyntaxException). No se usan comillas dobles.'

**Cambio en el plan.**

- L222: `entradas ((log_id text, bucket int), idx bigint)`, con la misma nota.
- L281 (dos menciones), L307 (`FROM ct.entradas`), L368 y L385: `entradas`.
- La Tarea 9 y el README usan `entradas`.
- No tocar `get-entries` (L64 y L100) ni `data["entries"]` (L125): son del API de CT.

### [3] Dockerfile de Cassandra: snitch para que exista `dc1`, compactadores, commitlog y cachés, con guardas (H03, H30, H72 y las cachés de H07)

Severidad: **critica**

**Por qué.**

- La imagen trae SimpleSnitch, así que el DC se llama datacenter1 y NetworkTopologyStrategy con 'dc1' falla al crear ct y al alterar system_auth.
- Si el snitch se corrige después del primer arranque, el nodo ya no arranca hasta borrar el volumen.
- El sed del plan no aplica concurrent_compactors porque la clave viene comentada.
- El commitlog puede crecer hasta 8 GiB por nodo, porque checkpoints y las tablas de sistema retienen segmentos.

**Evidencia.**

- yaml de 5.0.9: L1556 `endpoint_snitch: SimpleSnitch`, L1230 `# concurrent_compactors: 1`, L883 `# commitlog_total_space: 8192MiB`, L753 `# file_cache_size` y L738 `# networking_cache_size`. El rackdc trae dc=dc1 y rack=rack1.
- Spikes: 'Unrecognized strategy option {dc1}'. Al cambiar el snitch sobre el mismo volumen: 'Cannot start node if snitch's data center (dc1) differs…', ExitCode=100. El commitlog llegó a 440 MB en 15 segmentos sin reciclar.
- Esta síntesis (16-nov): el Dockerfile de abajo construye y el nodo queda healthy en ~60 s, con 'Datacenter: dc1'. system_views.settings muestra los 7 valores. La JVM arranca con -Xmx1024M y MaxDirectMemorySize=512M, y el pool de búferes queda en 64/64 MiB. En reposo usa 1,709 de 2,304 MiB de memoria anónima con 8 CPU, sin eventos oom.
- Archivo probado: scratchpad/revision/sintesis/prueba-dockerfile/cassandra/Dockerfile

**Cambio en el spec.**

- §5.2 L120: agregar 'endpoint_snitch: GossipingPropertyFileSnitch (el DC se llama dc1 desde el primer arranque; cambiarlo después exige borrar el volumen) y commitlog_total_space: 1024MiB'.
- L152: agregar 'El Dockerfile también fija el snitch, el commitlog y las cachés, y falla al construir si algún reemplazo no se aplicó.'

**Cambio en el plan.**

L214-219: reemplazar por el Dockerfile probado y borrar la frase del echo:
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
Notas:
- -E es obligatorio, porque en BRE '#?' es literal.
- La guarda exige que cada línea aparezca exactamente una vez, porque 5.0.9 acepta claves duplicadas y se queda con la última.
- L26: agregar 'snitch GossipingPropertyFileSnitch fijado en el Dockerfile'.
- init_db aborta si `SELECT data_center FROM system.local` no da 'dc1' (ver [16]).

### [4] Una clave de partición vacía congela al worker; normalizar_san y la derivación de dominios nunca lanzan (H05, H43)

Severidad: **critica**

**Por qué.**

Con la PSL privada, un SAN que es exactamente un sufijo público (por ejemplo *.vercel.app, que queda como vercel.app, github.io o gob.mx) o una IP da '' como dominio registrado. Cassandra rechaza la clave de partición vacía, write_block lanza y run_forever reintenta el mismo bloque para siempre sin mover el checkpoint. El log deja de ingerirse sin alarma, y esto pasa aproximadamente una vez por minuto a 444 ev/s. Cualquier otro error determinista hace lo mismo.

**Evidencia.**

- tldextract 5.4.0 devuelve '' para web.app, vercel.app, github.io, appspot.com, gob.mx, 192.168.0.1 y localhost.
- En Cassandra 5.0.9, un INSERT con dominio_registrado = '' da InvalidRequest code=2200 'Key may not be empty'.
- En muestras reales aparecieron 8 SANs así en 45,824 certificados (~1 cada 52 s).
- idna.encode lanza con '*', '_' y R-LDH, aunque ningún SAN real lo provocó (0 de 87,123).

**Cambio en el spec.**

- §5.1 L106: 'Solo los errores transitorios se reintentan con espera exponencial: red, HTTP 429/5xx, WriteTimeout, ReadTimeout, Unavailable, OperationTimedOut y NoHostAvailable. Los deterministas se registran como ERROR con el rango del bloque y disparan el aviso de worker atascado; nada se pierde, porque el log se puede releer.'
- §5.2, Detalles: 'Ninguna fila se escribe con clave de partición vacía o nula. Un SAN sin dominio registrado no genera fila en por_dominio, pero el evento sí va a entradas.'

**Cambio en el plan.**

- L278, normalizar_san nunca lanza:
  - aplica strip().lower() y quita '*.' y el punto final;
  - devuelve None si queda vacío o si ipaddress lo acepta como IP;
  - si no es ASCII, usa idna.encode(s, uts46=True) dentro de try/except y devuelve None si falla;
  - si ya es ASCII, no lo pasa por idna;
  - exige 253 caracteres o menos y etiquetas que cumplan ^[a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?$.
- L279: `dominio_registrado(fqdn) -> str | None`, que devuelve None si tldextract da ''.
- L281: `write_block -> dict[str, int]`, con las filas por tabla y el conteo sin_dominio_registrado. Nunca escribe claves vacías ni nulas. La derivación de dominios de cada evento va en try/except ValueError; si falla, solo se omiten sus filas de por_dominio.
- Tests:
  - `normalizar_san('a..b.com') is None`;
  - `for s in ('vercel.app', 'github.io', 'gob.mx', 'localhost'): assert dominio_registrado(s) is None`;
  - un Event con SAN *.web.app se escribe sin error.
- L353, run_forever clasifica los errores:
  - transitorios: backoff de 1 a 60 s con jitter y un WARN con errores_consecutivos;
  - deterministas: ERROR con evento, tipo, desde y hasta; espera backoff_max y no salta el bloque (test_error_determinista_se_registra_y_no_avanza).
- Agregar `idna` como dependencia explícita.

### [5] El constructor de tldextract lanza ValueError y el arreglo obvio usa en silencio la PSL de 2025; además, el punycode del test está mal (H06)

Severidad: **critica**

**Por qué.**

`TLDExtract(suffix_list_urls=(), cache_dir=None, fallback_to_snapshot=False)` desactiva todas las fuentes y lanza ValueError: dominios.py no funciona. El arreglo obvio es dejar el fallback, pero entonces, ante cualquier error de ruta, usa sin aviso el snapshot interno del 2025-04-07. Además, una URI mala no falla al construir el objeto, sino en la primera extracción.

**Evidencia.**

- tldextract 5.4.0 con sockets bloqueados da 'ValueError: The arguments you have provided disable all ways for tldextract to obtain data'.
- Con file:///no/existe y el fallback activo devuelve sat.gob.mx con solo un WARNING.
- El snapshot interno tiene 9,753 reglas contra 10,452 de la PSL del 15-nov; con él, ~11 % de los certificados quedan con otro dominio registrado.
- La URI file:// funciona sin red: carga en 14 ms.
- Punycode: 'sát-devolucion.mx' da 'xn--st-devolucion-3db.mx'. El '-6ja' del plan decodifica a U+0098 (spikes de librerías y de parser).

**Cambio en el spec.**

§5.2 L147: '…copia local de la Public Suffix List (datos/estaticos/psl.dat, versionada sin editar, MPL-2.0), cargada como URI file:// con fallback_to_snapshot=False: si falta el archivo, el consumidor no arranca.'

**Cambio en el plan.**

- L300, a nivel de módulo en dominios.py:
  - `PSL = Path(__file__).resolve().parents[1] / 'datos' / 'estaticos' / 'psl.dat'`
  - `EXT = tldextract.TLDExtract(suffix_list_urls=(PSL.as_uri(),), cache_dir=None, fallback_to_snapshot=False, include_psl_private_domains=True)`
  - `EXT('ejemplo.com')`, para que una ruta mala falle al importar.
- dominio_registrado usa `.top_domain_under_public_suffix` (registered_domain está deprecado).
- No se acepta como arreglo `fallback_to_snapshot=True` ni un cache_dir.
- El commit de psl.dat lleva VERSION, COMMIT y el sha256.
- L290: `== 'xn--st-devolucion-3db.mx'`, más un caso xn-- en ASCII que queda igual.

### [6] Tarea 7: comandos y orden que no funcionan en la VM tal como están escritos (H08)

Severidad: **critica**

**Por qué.**

- nodetool y cypher-shell se llaman en el host, pero solo existen dentro de los contenedores.
- python y pytest se usan sin uv.
- `--profile analisis up -d neo4j` no indica el archivo de Compose.
- Sin NEO4J_AUTH, Neo4j exige cambiar neo4j/neo4j de forma interactiva.
- `up -d` regresa antes de que Neo4j acepte conexiones.
- verificar_gds.cypher hace escrituras y falla en solo lectura.
- Los consumidores arrancarían antes de init_db.
- Clonar el repo privado exige credenciales en la VM.

**Evidencia.**

- El manifiesto oficial de noble-server-cloudimg-arm64 trae python3 3.12.3, git, curl y rsync; no trae uv, cassandra ni cypher-shell.
- Sin archivo de Compose: 'no configuration file provided: not found'.
- `exec cypher-shell` justo después de `up -d` da 'Connection refused'.
- Con un healthcheck que consulta la base y --wait: healthy en 22-30 s y salida '2, "OK"'.
- En solo lectura, verificar_gds da 'No write operations are allowed'.
- Sin --wait, los 3 nodos tardan 3 min 31 s en quedar UN.

**Cambio en el spec.**

§5.8 L312: el comando de Neo4j pasa a `docker compose --profile analisis up -d --wait neo4j`, corrido desde la raíz del repo.

**Cambio en el plan.**

Step 1, sección 'Despliegue' de oracle.md:
- instalar uv sin sudo (`curl -LsSf https://astral.sh/uv/install.sh | sh`) y correr `uv sync --frozen`;
- llevar el código con `rsync -az --exclude .venv --exclude .env ./ <usuario>@<ip>:proyecto-bdnr/`, sin credenciales de GitHub en la VM; los resultados regresan por rsync y André los commitea en la Mac;
- copiar .env por scp, con chmod 600 y COMPOSE_FILE=infra/compose.yml.
Step 4, desde la raíz y en este orden:
1. `docker compose up -d --build --wait --wait-timeout 600 cassandra-1 cassandra-2 cassandra-3`
2. `docker compose exec -T cassandra-1 nodetool status`: debe mostrar 3 UN en dc1.
3. `uv run --env-file .env python infra/init_db.py --rf 3`
4. `docker compose exec -T cassandra-1 nodetool repair -full system_auth`
5. `uv run --env-file .env pytest -m integration pruebas/integracion/test_roles.py -v`: 3 passed.
6. Crear los checkpoints (ver [23]) y correr `docker compose up -d consumidor-elephant2027h1 consumidor-parcelyard2027h1`.
Step 5:
- primer arranque de Neo4j en escritura: `NEO4J_SOLO_LECTURA= docker compose --profile analisis up -d --wait neo4j`;
- `docker compose exec -T neo4j sh -c 'cypher-shell -u neo4j -p "${NEO4J_AUTH#neo4j/}" --format plain' < infra/neo4j/verificar_gds.cypher`: debe dar '2, "OK"';
- después, `up -d --wait neo4j` para volver a solo lectura, correr verificar_gds_lectura.cypher (sin escrituras) y comprobar que un CREATE falla.

### [7] El healthcheck usa cassandra/cassandra, que init_db desactiva: los nodos quedan unhealthy y `up`/`start` fallan (H04)

Severidad: **alta**

**Por qué.**

init_db desactiva el rol cassandra (L232), así que el healthcheck de L220 queda unhealthy para siempre. Con depends_on: service_healthy (L419) fallan después:
- `docker compose up -d` y `start`;
- los redeploys;
- el reinicio de la VM;
- el cambio de mem_limit.
Poner la contraseña en el healthcheck la dejaría visible en docker inspect.

**Evidencia.**

- Después de `ALTER ROLE cassandra … LOGIN=false`, el healthcheck da 'cassandra is not permitted to log in' y el nodo queda unhealthy.
- Con eso, `up -d` y `start` de un servicio dependiente dan 'dependency failed to start: … is unhealthy' (rc=1) en Compose v5.0.0.
- Con la sonda TCP más start_period, el nodo sigue healthy y el spike encadenó los 3 nodos.
- La sonda TCP tarda 0.001 s; nodetool, 0.408 s y 107-112 MiB.

**Cambio en el spec.**

§5.2 L120: 'Arrancan uno tras otro con un healthcheck sin credenciales (sonda TCP al puerto 9042).'

**Cambio en el plan.**

- L220: healthcheck con test ["CMD-SHELL", "bash -c '</dev/tcp/127.0.0.1/9042' || exit 1"], interval 15s, timeout 5s, retries 4, start_period 300s y start_interval 3s. Va con bash porque el /bin/sh de la imagen no trae /dev/tcp. Sin nodetool y sin cqlsh con usuario.
- L259-260: `docker compose up -d --build --wait`.
- Paso nuevo en el Step 6: dos minutos después de init_db, `docker compose up -d` da rc=0 y el nodo sigue healthy.
- L419: el mismo bloque en el ancla de los 3 nodos.
- Global Constraints: 'Ningún healthcheck, comando ni archivo versionado lleva usuario o contraseña.'

### [8] Tarea 0 hoy: cuenta y VM de Oracle (región irreversible) y correo al profesor, con compuertas fechadas (H09, H44, H26)

Severidad: **alta**

**Por qué.**

El spec dice que crear la VM 'es la primera tarea' (L64), pero el plan la pone en la Tarea 7 (L417), después de 6 tareas con parada. Depende de factores externos: que acepten la tarjeta, que haya capacidad A1 y la región de origen, que no se puede cambiar. Sin VM no hay 3 nodos ni Neo4j. Tampoco hay un paso para el correo al profesor (L71). Además, el 16 es feriado, no hay clase antes del 23 y no se sabe qué cubre la Entrega 2.

**Evidencia.**

- FAQ de Oracle: piden tarjeta de crédito, o de débito que funcione como crédito; solo una cuenta por persona; 'out of host capacity' puede tardar días.
- mx-queretaro-1 y mx-monterrey-1 tienen 1 AD.
- La región de origen no se puede cambiar y las A1 gratis solo se crean ahí.
- Canvas: la Entrega 2 es el lunes 23-nov a las 17:30.
- El repo de consumidores del profesor lista `ct` con 263.6 ev/s y 'passes (certain)'.

**Cambio en el spec.**

- §3 L64: 'Crearla es la Tarea 0 del Plan 1 (lunes 16-nov), en paralelo con la Tarea 1.'
- L71: 'El correo se manda el lunes 16-nov (Tarea 0).'

**Cambio en el plan.**

Insertar antes de la Tarea 1 una 'Task 0 (lunes 16-nov, en paralelo con la Tarea 1)':
- Step 1 (Claude, 30 min o menos): sección 'Cuenta y VM' de oracle.md, tomada de L409-416. Incluye:
  - requisitos de la tarjeta;
  - la región, según la decisión de André;
  - la forma de VM que decida André;
  - Ubuntu 24.04 aarch64 y volumen de arranque de 200 GB (ver [29]);
  - sin fijar fault domain, entrada solo por el 22 y sin UFW;
  - alerta de presupuesto de US$1 y la fecha de fin del trial.
- L416 se reemplaza por: 'Si sale Out of host capacity, reintentar 2-3 veces al día. El miércoles 18 a las 20:00 se escala según D3. Si el viernes 20 a las 20:00 no hay VM, se aplica el plan B en la Mac.'
- Step 2 [André]: crea la cuenta y la VM.
- Step 3 [André]: manda el correo o el mensaje de Canvas con: el aviso del cambio a CT, citando el `ct` del profesor; qué etapas y qué formato cubre la Entrega 2; si se califica main; si hay demo; las fechas finales; y el alcance que se asume si no contesta antes del miércoles 18.
- La Tarea 7 consume la VM de la Tarea 0.

### [9] Usar el Free Trial de Oracle para correr 4 OCPU y 24 GB durante el curso (C01)

Severidad: **alta**

**Por qué.**

Hoy el spec trata la opción C solo como pago por uso después de que falle la compuerta (L59 y L122). Pero una cuenta nueva trae US$300 por 30 días para crear A1 más grandes que las de Always Free. Con alta el 16-17 nov, el trial dura hasta ~16-dic, después del cierre. Así desaparecen durante el curso:
- el riesgo de CPU con 2 vCPU;
- el margen estrecho de memoria por nodo;
- la compuerta como requisito del avance.
La trampa: al día 30, si la cuenta excede Always Free, Oracle deshabilita todas las A1.

**Evidencia.**

- FAQ: 'spend free credits during a Free Trial period to create more instances or larger instances than allowed for Always Free'.
- FAQ: 'all existing Ampere A1 instances are disabled' si al terminar el trial se excede el límite.
- servicelimits: 'Pay As You Go or Trial: 16' núcleos A1.
- Costo: $0.076 por hora, unos $55 en 30 días; menos del 20 % del crédito.

**Cambio en el spec.**

- §3 L59: 'Durante el curso: A1 de 4 OCPU y 24 GB con el Free Trial (US$0). Antes de que termine el trial (~16-dic), se baja a 2/12 o se pasa a pago por uso (~US$27-28 al mes); si no, Oracle deshabilita las A1. Si la cuenta no tiene trial, se usa 2/12 con la compuerta de 5.2.'
- §6 L338-339: actualizar en ese sentido. Los límites por contenedor son los mismos con 12 y con 24 GB.

**Cambio en el plan.**

- Tarea 0: forma según D2, fecha exacta de fin del trial y un recordatorio [André] 5 días antes (stop, edit shape a 2/12, start; o pasar a pago).
- Tarea 7 Step 6: con 4/24 la compuerta es informativa; la de 12 GB se corre al bajar la forma. Se usa un solo perfil de mem_limit.

### [10] Memoria por nodo de Cassandra: con 1200M/2g el margen es de 145-330 MiB y ya hubo un OOM (H07)

Severidad: **alta**

**Por qué.**

AlwaysPreTouch compromete el heap completo, y fuera del heap la JVM usa entre 0.5 y 0.7 GiB. MaxDirectMemorySize se calcula con ¼ de la RAM del host, no del contenedor. Cada nodetool suma ~110 MiB, y en régimen hay que sumar ~50-135 MiB por nodo. La opción C 'sin cambiar nada más' deja el mismo límite de 2g.

**Evidencia.**

- Con 1200M/2g y 444 ev/s: OOMKilled a los 14.5 min (en Docker Desktop con 8 CPU; el heap estaba sano).
- Con 2 CPU, la memoria anónima fue de 1,703 a 1,810 MiB.
- En reposo, 1,867 de 2,048 MiB, con MaxDirectMemorySize=979M calculado automáticamente.
- La propuesta (1024M, 2304m y cachés de 64MiB) dio un pico de anon de 1,618 MiB sin eventos de reclamo.
- Esta síntesis: -Xmx1024M y MaxDirectMemorySize=512M aplicados; anon en reposo de 1,709 MiB.

**Cambio en el spec.**

- §5.2 L120: 'Cada nodo con MAX_HEAP_SIZE=1024M (sin HEAP_NEWSIZE, que G1 ignora), MAX_DIRECT_MEMORY_SIZE=512M, cachés de 64MiB, mem_limit = memswap_limit = 2304m y concurrent_compactors: 1.'
- L121: 'En 12 GB la suma es 3×2.25 + Neo4j 2.5 + consumidores 0.75 + jobs 0.5 ≈ 10.5 GiB, de ~11.6 visibles.'
- L122: 'Si un nodo pasa de ~1.9 GiB de anon y al host le sobra memoria, primero se sube su mem_limit; solo si falta RAM se cambia de forma.' (Según D7.)

**Cambio en el plan.**

- L28: MAX_HEAP_SIZE=1024M, MAX_DIRECT_MEMORY_SIZE=512M, mem_limit y memswap_limit de 2304m, y concurrent_compactors 1.
- L419: quitar HEAP_NEWSIZE=200M.
- L220: quitar HEAP_NEWSIZE=128M.

### [11] La compuerta de capacidad no ve el régimen, la CPU, el atraso ni un OOM real (H11, H10)

Severidad: **alta**

**Por qué.**

La compuerta (spec L122, plan L428) solo mide memoria, con docker stats, durante 60 min y con Neo4j ocioso. Por eso:
- no ve el régimen, que llega a las 28 h;
- no mide CPU ni atraso;
- con restart: unless-stopped ([17] y [18]), un OOM real ya no se ve, porque OOMKilled vuelve a false.
Además, el spec dice que 'la CPU no es el cuello de botella' (L83) mirando solo el parseo.

**Evidencia.**

- alpine reiniciado tras un OOM: 'Status=running RestartCount=1 OOMKilled=false'.
- docker stats se quedó topado en 1,024 MiB.
- Por evento con RF1: 347-415 µs de servidor y 380-470 µs de cliente, contra 51-91 µs de parseo.
- 3 nodos en la Mac: 1.73 núcleos a 1,500 escrituras/s.
- Proyección para 2 vCPU A1, sin medir: 1.2-2.9 vCPU.

**Cambio en el spec.**

- §4.5 L83: 'Parseo: 62-91 µs. Lo caro son ~3.03 escrituras por evento más el driver. La proyección para 2 OCPU es de 1.2-2.9 vCPU, sin medir; se mide en la compuerta.'
- L122: 'Compuerta en dos cortes, con los 3 nodos, los 2 consumidores al día y Neo4j con carga sintética. A los 60 min se decide si se sigue; el veredicto se da a las 28 h o más. Se mide por contenedor: eventos oom de Docker, RestartCount, anon y memory.events. Por host: vmstat (us+sy+st) y MemAvailable. Y el lag de cada worker.'

**Cambio en el plan.**

L428: crear `pruebas/carga/muestrear_capacidad.sh`, que corre con nohup. Cada minuto registra:
- docker stats con --format;
- anon y memory.events de cada contenedor;
- `docker inspect -f '{{.Name}} {{.RestartCount}} {{.State.StartedAt}}'`, nunca el inspect completo;
- vmstat y free -m;
- el último lag de cada worker.
En paralelo corre `docker events --filter event=oom`. En los minutos 20 y 40 se lanza `infra/neo4j/carga_sintetica.cypher`.
Se aprueba si:
- hay 0 eventos oom y RestartCount no cambia;
- la anon de cada nodo queda por debajo de ~1.9 GiB;
- MemAvailable no baja de 500 MB;
- el p95 de CPU es menor al 75 %;
- el lag del minuto 60 es como máximo el del minuto 10 más 1,000, sin tendencia a crecer.
Con 4/24 es informativa.

### [12] Calendario y ruta crítica del Plan 1, push diario y merge a main antes del lunes 23-nov a las 17:30 (H25, H23)

Severidad: **alta**

**Por qué.**

El plan no tiene fechas. Con el orden lineal de 1 a 9 y una parada por tarea, la VM, la medición y el README (30 % de la nota) caen al final. El plan termina en 'push y PR' sin merge, y la entrega cuenta lo que esté en main. Hoy main tiene el proyecto viejo y diseno-ct solo existe en la Mac.

**Evidencia.**

- `git ls-tree origin/main`: solo .gitignore, LICENSE y el README de GDELT.
- diseno-ct no tiene upstream y va 3 commits adelante; el merge sería fast-forward.
- El spec L63 promete semanas relativas.
- La skill SDD (L235) prohíbe implementadores en paralelo: las tareas de Claude van en serie y las de André en paralelo.

**Cambio en el spec.**

§3 L63: 'Hito: lunes 23-nov a las 17:30 (Canvas). Cuenta lo que esté en main a esa hora.'

**Cambio en el plan.**

Sección nueva 'Calendario y ruta crítica', después de Global Constraints:
- Lunes 16: Claude hace T0.1, T1 y T2. André hace T0 y toma D1-D6.
- Martes 17: T8 en la Mac con `caffeinate -i` (mediodía y madrugada) y T3, con D7-D11 decididas.
- Miércoles 18: T4 y T5. A las 20:00 se decide la capacidad.
- Jueves 19: T6 (más el verificador si D11a) y Neo4j en la Mac. Si hay VM, T7 Steps 3-5.
- Viernes 20: T7 (compuerta de 60 min) y borradores de T9. A las 20:00, plan B si no hay VM.
- Sábado 21: evidencia en la VM y T9 completa. Es la línea de corte.
- Domingo 22: revisión de André y revisión final de la rama completa.
- Lunes 23: merge a las 15:00 como máximo.
Otros cambios:
- L32: al aprobar cada tarea, push de ct-infra-ingesta. El PR en borrador se abre desde la Tarea 1.
- L481: '[André] Fusiona en main a más tardar el lunes 23 a las 15:00, aunque falte algo; lo que falte se queda en la rama. Crea la etiqueta entrega-2 y verifica en GitHub que se ven README, infra/ y pruebas/resultados/.'
- L479: enlazar los resultados que existan y decir qué falta.

### [13] Los Planes 2-4 y la presentación no tienen fechas ni cortes (H27)

Severidad: **alta**

**Por qué.**

Entre el 24-nov y el 6/7-dic caben el detector, 69-B, CompraNet, el mapa de dependencias, Neo4j/WCC, las 5 consultas, el mapa por estado, el JSON, la trazabilidad, el README y la presentación (30 %). No hay cortes, y en medio caen la Reposición (27-nov) y el Parcial 2 de esta materia (30-nov). La rúbrica no pide ni el JSON ni el mapa.

**Evidencia.**

- canvas.sqlite: la Reposición es el 27-nov a las 15:00 y el Parcial 2 el 30-nov a las 17:30 (los dos tentativos). No hay evento de entrega final.
- La parte de André se estima en 30-45 h.

**Cambio en el spec.**

- §1, §5.6b y §5.7: si André aprueba D19, el mapa por estado y el JSON quedan como opcionales (P2).
- §9: se agregan las validaciones a 30 y 90 días.

**Cambio en el plan.**

Reemplazar L485-491 por 'Planes siguientes: calendario con cortes'. D = presentación final, supuesta para el lunes 7-dic hasta que se confirme.
- 24-26 nov: detector v0.
- 26-28 nov: plomería del Plan 3 y calibración.
- 28-30 nov: solo plomería, sin decisiones de criterio.
- 1-3 dic: las 5 consultas y la trazabilidad; el 3-dic se congelan las consultas.
- 3-5 dic: hallazgos, README y presentación.
- D-3: video y capturas de respaldo, y prueba del túnel SSH desde el ITAM.
- D-1: ensayo.
Los recortes se aplican según D19.

### [14] Superpowers: las skills que exige el plan ordenan ejecución continua y chocan con las paradas de André (C02)

Severidad: **media**

**Por qué.**

La L3 exige subagent-driven-development o executing-plans. Las dos ordenan 'Continuous execution: Do not pause to check in' y 'Rulings, not stalls', lo que choca con la parada por tarea (L19), con el spec (L69) y con las decisiones de criterio pendientes. Además piden worktree y commitear .gitignore, y Compose llamaría `infra` a los dos checkouts.

**Evidencia.**

- SDD/SKILL.md L17-31 y executing-plans/SKILL.md L27-43: solo 4 motivos para detenerse.
- using-superpowers L65: 'User instructions … take precedence over skills'.
- `.worktrees/x` no está ignorado.
- sdd-workspace ya se ignora solo.
- executing-plans L193 pide una línea Expected: en cada comando.

**Cambio en el spec.**

Sin cambio: L69 ya pide las paradas.

**Cambio en el plan.**

L3: 'Se ejecuta con superpowers:<lo que elija André en D5>. Reglas de André, que prevalecen sobre la skill:
(1) parada al cerrar cada tarea, según D5;
(2) los rulings solo valen para plomería y se reportan en la parada;
(3) las decisiones de André y los pasos [André] detienen la ejecución;
(4) sin worktree.
Estas reglas se copian como primeras líneas del ledger.'
Global Constraints:
- lista de 'Decisiones de André';
- `name: huella` en los dos compose;
- Expected: en cada paso que corre un comando;
- los pasos de más de 10 min van con run_in_background y criterio de éxito;
- revisión final de la rama completa antes del merge, con la Review Focus.

### [15] Conexión y secretos: .env en la raíz con COMPOSE_FILE, un secreto por servicio, fixtures de integración y contraseña de Neo4j (H24, H57, H58)

Severidad: **media**

**Por qué.**

- uv no carga .env y, con -f infra/…, Compose no lee el .env de la raíz.
- No están definidas las variables de conexión ni conectar(), y las fixtures de integración no tienen archivo.
- Sin NEO4J_AUTH, la salida fácil es poner `none`; un '$' en la contraseña la corta.
- Un env_file con todo daría la contraseña de superusuario a cada contenedor.
- El docker inspect completo de la compuerta versionaría secretos.

**Evidencia.**

- `uv run … os.environ.get` da None; con --env-file sale el valor.
- Con -f: 'CASS_INGESTOR_PASS variable is not set'.
- Una contraseña de 7 caracteres en NEO4J_AUTH da exit 70 (Neo4j exige 8 o más); una con '$' (por ejemplo `Ab` + `$` + `cd`) queda cortada en `neo4j/Ab`.
- Esta síntesis: con un .env en la raíz que define COMPOSE_FILE, `docker compose config` resuelve `${VAR:?}` y el contexto `..`; con -f falla con el mensaje del `:?`.
- WhiteListRoundRobinPolicy desde el host: 1,000/1,000 sin avisos (spike de 3 nodos).

**Cambio en el spec.**

Sin cambio.

**Cambio en el plan.**

L30, 'Secretos y conexión':
- Un .env por máquina en la raíz (.env.example sí se versiona) con COMPOSE_FILE (dev.yml en la Mac y compose.yml en la VM), CASS_HOSTS, CASS_PORT, las 4 CASS_*_PASS y NEO4J_PASS. Las contraseñas se generan con `openssl rand -hex 24`.
- Compose siempre corre desde la raíz y sin -f.
- Python se corre con `uv run --env-file .env` y lee con `os.environ[...]`.
- Cada servicio recibe solo su secreto, con `${VAR:?}`; nunca env_file.
- Nunca se versiona un inspect completo ni la salida de config sin --no-interpolate.
- Nunca NEO4J_AUTH=none.
Tarea 3:
- Crear `ingesta/conexion.py` con `conectar(usuario, password, hosts=None, port=None)`; si el único host es 127.0.0.1, usa WhiteListRoundRobinPolicy.
- Crear `pruebas/integracion/conftest.py` con sesion_admin, sesion_ingestor, sesion_analista, store, log_prueba, insertar_idx y eventos_del_fixture.
- L258-262: los comandos con --env-file y --wait.
Consumidores:
- Variables CASS_HOSTS, CASS_USUARIO=ingestor y CASS_PASSWORD=${CASS_INGESTOR_PASS:?}.
- Dockerfile con el patrón de spike-librerias: python:3.12-slim, uv 0.9.26 y `uv sync --frozen --no-install-project --no-dev`, con la raíz como contexto.
- .dockerignore con .env, .venv y .git.
.gitignore: agregar *.key, *.pem, id_*, datos/privado/ y datos/descargas/.

### [16] init_db: orden seguro con RF 3, reintentos de login e idempotencia (H12, H29)

Severidad: **media**

**Por qué.**

Con RF 3, el orden del plan (crear el admin, luego ALTER de system_auth, luego desactivar cassandra) falla de vez en cuando: la fila del rol nació con RF1 y la autenticación lee con QUORUM. Un except amplio dejaría activo a cassandra sin aviso. Con la sonda TCP de [7], init_db llega antes de que exista el rol, y en la segunda corrida cassandra ya está desactivado.

**Evidencia.**

- Spike: '[1.9s] FAIL ALTER ROLE cassandra … Role cassandra doesn't exist'; logins 17/18 y simulación 8/9.
- Con el orden corregido: 12.2 s sin errores, 5 roles en los 3 nodos sin repair y 12/12 logins.
- superuser_setup_delay_ms es de 10,000 ms. El read repair solo copia las columnas consultadas, por eso SELECT *.
- 'Conectado como cassandra tras 10.4s'.

**Cambio en el spec.**

§5.2 L153-154: 'system_auth pasa a RF 3 y la fila de cassandra se repara con una lectura en ALL antes de crear el superusuario; al final se corre nodetool repair -full system_auth.'

**Cambio en el plan.**

Reemplazar L227-240 por esta secuencia:
1. Intentar con admin_huella; si entra, saltar al paso 7.
2. Entrar con cassandra/cassandra, con reintentos cada 2 s hasta 180 s. Si responde 'not permitted', abortar con el mensaje 'revisa CASS_ADMIN_PASS'.
3. Verificar que el DC sea dc1.
4. ALTER de system_auth.
5. Si RF > 1: `SELECT * FROM system_auth.roles WHERE role='cassandra'` en ALL, con hasta 5 intentos; si falla, salir indicando que se corra el repair y se repita init_db.
6. CREATE ROLE IF NOT EXISTS admin_huella, con la contraseña como parámetro, y reconectar.
7. ALTER ROLE cassandra … LOGIN = false, sin except amplio.
8. Keyspace, migraciones ([20]), roles y, en dev, --ttl/--gc-grace ([25]).
9. Imprimir el comando de repair.
Test nuevo: una segunda corrida termina sin errores.

### [17] compose.yml de producción: IPs fijas, semilla por IP, 3 puntos de contacto y una imagen sin etiqueta compartida (H13, H32)

Severidad: **media**

**Por qué.**

Con la semilla por nombre, si cassandra-1 está caído ningún nodo puede reiniciar y un cliente que solo conoce a cassandra-1 no conecta. Con IPs dinámicas, un nodo recreado puede recibir la IP del nodo detenido. Además, `build` con la misma `image` en 3 servicios hace fallar el primer `up --build`.

**Evidencia.**

- v1: 'The seed provider lists no seeds' (13 reinicios); UnresolvableContactPoints; IP repetida, 12 reinicios.
- v2 con IPs fijas: reinicio en 22 s y recreación en 19 s; 5,120/5,120 escrituras; los 3 nodos reiniciados a la vez en 26 s.
- 'image … already exists' en 6 de 7 corridas.

**Cambio en el spec.**

§5.8 L312: 'Los nodos tienen IP fija y la semilla se da por IP; los clientes conocen los 3 nodos.'

**Cambio en el plan.**

L419-422:
- `name: huella`.
- Red con subnet 10.77.0.0/24 e ip_range 10.77.0.128/25.
- Ancla x-cassandra con `build: ./cassandra` y sin image (prohibido pull_policy: build). Incluye: la memoria de [10], CASSANDRA_SEEDS=10.77.0.11, `restart: unless-stopped`, `stop_grace_period: 60s`, el healthcheck de [7] y logging local con max-size 20m y max-file "3".
- Nodos con ipv4 .11, .12 y .13, cada uno con depends_on healthy del anterior. Solo cassandra-1 publica 127.0.0.1:9042.
- Consumidores con CASS_HOSTS de los 3 nodos.

### [18] La prueba de caos debe demostrar recuperación automática: SIGKILL desde dentro, init y restart (H14)

Severidad: **media**

**Por qué.**

La rúbrica pide 'recuperarse automáticamente'. Pero docker kill cuenta como parada manual, así que unless-stopped no reinicia y el script levanta el consumidor a mano (L390). Si el start falla, el resultado dice '0 huecos' con el consumidor muerto.

**Evidencia.**

- Con docker kill: exited, restarts=0.
- Con --init y `kill -9 -1` desde dentro: running, restarts=1.
- Sin init, `kill -9 1` se ignora.
- Rúbrica, etapa 3: 'recuperarse automáticamente ante fallos críticos'.

**Cambio en el spec.**

- §5.1 L106: 'Los servicios permanentes llevan restart: unless-stopped y los consumidores además init: true; los CLI de una sola corrida no llevan restart.'
- §5.6.2 (L271 y L279): 'SIGKILL desde dentro a mitad de un bloque, sin intervención. Se aprueba si RestartCount sube, el checkpoint avanza más de un bloque y el verificador da 0.'

**Cambio en el plan.**

- L327 y L420: consumidores con `init: true`.
- L386-393, caos_consumidor.sh <log_id>:
  1. lee A y espera 120 s;
  2. guarda RestartCount;
  3. corre `docker compose exec -T consumidor-<id> sh -c 'kill -9 -1' || true` y anota K;
  4. espera hasta 60 s a que RestartCount suba y el consumidor esté running;
  5. espera 120 s y lee B; falla si B ≤ K + 256;
  6. corre el verificador sobre [A, B) y escribe el resultado.
  Nunca levanta el consumidor a mano.

### [19] Modelo de datos antes de la Tarea 3: claves deterministas, UTC, frozen/blob/UNSET, certificates y lote por partición (H15, C03, H31, H39, H71)

Severidad: **media**

**Por qué.**

- visto_en y detectado_en no están definidas: si salen de ingest_ts, un reintento duplica filas, y si salen de log_timestamp, el precert, el final y cada log generan filas distintas.
- primer_* guarda en realidad el último valor.
- No hay zona horaria: el driver corre 6 h un datetime sin zona creado en la Mac.
- Una list sin frozen escribe una lápida en cada INSERT, y un None, otra de celda.
- certificates nadie la lee.
- Un lote UNLOGGED de una sola partición no tiene batchlog.

**Evidencia.**

- 45 % de los certificados tienen varios FQDN por dominio; los duplicados de tbs_sha256 son ~16-22 %.
- Lápidas en 30,000 de 30,000 filas con lista, contra 0 con frozen. Con None: 13 avisos por bucket; con UNSET: 0.
- datetime sin zona: −6.0 h.
- CPU servidor/cliente por evento: 592/386 µs → 439/309 con el lote, y 281/205 sin certificates.
- Bytes por fila en LZ4: 272.7/312.5/124.9 → 180.7/204.7/99.3 con blob y frozen.

**Cambio en el spec.**

- Tabla de 5.2: por_dominio con clave ((dominio_registrado), not_before, tbs_sha256) (según D8).
- Detalles: 'Ninguna clave sale de ingest_ts. dia/hora/mes en UTC. Las métricas por certificado cuentan tbs_sha256 distintos. Colecciones frozen y UNSET, sin lápidas.'
- certificates según D9.
- §5.1 L103: 'Las filas de entradas de cada bloque van en un lote UNLOGGED por partición (log_id, bucket): una sola mutación. Nunca logged batches.' (según D10)

**Cambio en el plan.**

Global Constraints, 'Tiempo':
- UTC con zona: `fromtimestamp(ms/1000, tz=timezone.utc)`, not_valid_*_utc y `now(timezone.utc)`.
- Al leer, `utc(ts)` en modelo.py.
- NOW de los tests en UTC.
Tarea 3:
- entradas con hashes y serial en blob y `sans frozen<list<text>>`.
- por_dominio `((dominio_registrado), not_before, tbs_sha256) CLUSTERING ORDER BY (not_before DESC)`, con fqdns frozen, log_id, idx y log_timestamp.
- certificates según D9 (si se queda, ultimo_*).
Tarea 4:
- UNSET_VALUE en lugar de None.
- BatchStatement UNLOGGED agrupado por (log_id, bucket).
- test_store cuenta también por_dominio.

### [20] Migraciones numeradas: IF NOT EXISTS ignora los cambios; la Tarea 3 solo crea las tablas del Plan 1 (C05)

Severidad: **media**

**Por qué.**

CREATE TABLE IF NOT EXISTS no hace nada si la tabla ya existe, aunque cambie su definición, y la Tarea 3 crea ya senales, gob_mx y agregados_hora, cuyas claves todavía van a cambiar. Dev y prod divergirían sin aviso.

**Evidencia.**

Nodo 5.0.9: con otra clave, otro TTL y frozen, el resultado fue 'ok': true, 'warnings': [] y system_schema quedó sin cambios.

**Cambio en el spec.**

§5.9: `infra/cql/NNN_*.cql` en lugar de esquema.cql.

**Cambio en el plan.**

- L60 y L203: renombrar a `001_ingesta.cql`.
- Tarea 3: solo las tablas del Plan 1 (y las de D11 si se adelantan). Quitar L225.
- init_db aplica en orden los NNN pendientes y los registra en `ct.migraciones`.
- Los cambios de opciones se hacen con ALTER en un archivo nuevo.
- Al final, init_db compara system_schema con lo esperado y falla si hay diferencias.

### [21] gob_mx se particiona por dependencia, que no se conoce al ingerir (H67)

Severidad: **media**

**Por qué.**

La dependencia sale del mapa curado del Plan 3, pero el consumidor escribe antes. Todo caería en un valor de relleno, y una clave de partición no se corrige sin borrar y reinsertar las filas.

**Evidencia.**

Spec L136, frente a L215 y plan L489-490. La parte 'le faltan campos' se descartó. Las cifras de crt.sh no se verificaron.

**Cambio en el spec.**

L136: clave ((dominio_registrado), fqdn, tbs_sha256). fqdn conserva el '*.'. El ápice gob.mx va con la partición 'gob.mx'. No guarda la dependencia: se resuelve al cargar a Neo4j. Columnas: sans frozen, not_before, not_after, issuer_dn, issuer_cn, validation_type, spki_sha256, log_id, idx y log_timestamp.

**Cambio en el plan.**

Si D11a: la tabla va en 001_ingesta.cql y write_block agrega un filtro `.gob.mx`. Si no: sin cambio.

### [22] Evidencia durable desde el día 1: conteos y cobertura por bucket (H19; esquema de H18; texto de H66)

Severidad: **media**

**Por qué.**

Todo el Plan 1 caduca a las 24 h, el verificador corre a mano y no guarda nada, y los agregados llegan hasta el Plan 4. Pasado un día, un hueco ya no se distingue de una fila caducada, así que el README no podrá afirmar '0 perdidos'. Además, la 'hora cerrada desde entries' no tiene ruta de acceso.

**Evidencia.**

- Leer un bucket por su partición tarda 0.79 s; se completa un bucket por log cada ~4.4-6.4 min.
- Reescribir una fila deja 1 fila.
- Desorden de timestamps: 19 s o menos.
- Releer: ParcelYard, 24 días o más; Elephant, más de 5 días cuesta 13-32 s por bloque.

**Cambio en el spec.**

- L137: conteos_bucket ((log_id), bucket), sin TTL. Columnas: esperados, presentes, faltantes, ts_min, ts_max, x509, precert, parse_errors, por_emisor_tipo frozen<map> (O del issuer|tipo) y procesado_en.
- L138: agregar `inicio` a checkpoints.
- L142-143: 'Cada bucket completo se procesa una sola vez, leyendo por su partición. El aviso salta si el pendiente más viejo pasa de 12 h. Si se pierde: ParcelYard se relee; Elephant, hasta ~5 días. senales_* se calculan desde senales.'
- L276: el verificador es este job.

**Cambio en el plan.**

Según D11. Opción (a), Tarea 6b:
- `ingesta/verificador.py` con huecos(), procesar_bucket() y un CLI con --continuo.
- Servicio `verificador` con restart, init y el rol ingestor.
- Tests: un bucket completo produce 1 fila; reprocesarlo da la misma fila; un bucket incompleto no se procesa.
- caos_consumidor.sh usa huecos().

### [23] Worker: checkpoint explícito sin salto silencioso a la punta, y avisos de log congelado y de worker atascado (H54, H45)

Severidad: **media**

**Por qué.**

- Sin checkpoint, el worker salta a la punta sin aviso y deja huecos invisibles.
- No está definida la precedencia de --inicio.
- Un log congelado deja lag 0, y un worker atascado no escribe nada: ninguno de los dos casos dispara una alarma.
- Elephant va de salida: los logs RFC 6962 pueden rechazar certificados finales.

**Evidencia.**

- Simulación: checkpoint perdido → 8,784 entradas sin escribir y 0 huecos detectados. --inicio adelantado que pisa el checkpoint → 2,560 huecos.
- Elephant2026h1 tuvo HTTP 500 durante 3 días.
- Monument crece a ~161/s y PlumbersArms a ~256/s.

**Cambio en el spec.**

- §5.1 L104: 'Sin checkpoint no arranca; se crea explícitamente.'
- §5.6 L278: agregar los avisos log_congelado (30 min) y worker_atascado (15 min).

**Cambio en el plan.**

- L333: Worker sin `inicio`; si no hay checkpoint, lanza SinCheckpoint.
- L336: CLI con --log (sale con código 2 si falta el checkpoint) y --crear-checkpoint punta|N, que se usa una vez y nunca pisa: `docker compose run --rm consumidor-<id> --log <id> --crear-checkpoint punta`.
- Compose nunca pasa --inicio.
- L346: cuatro tests nuevos.
- Review Focus 5: WARN log_congelado y su test.
- Review Focus 6: WARN worker_atascado.
- Monument comentado en config.yaml.

### [24] Tests: par real precert/final, entrada corrupta y logs de prueba aislados (H55, H56)

Severidad: **media**

**Por qué.**

- test_tbs_de_x509 repite la fórmula y pasa aunque el lado del precert esté roto.
- Review Focus 2 no tiene test.
- Los tests dejan la fila 't' en checkpoints, y el conteo 'count = 2' daría 3.

**Evidencia.**

- Pares reales: Elephant 906539669 ↔ ParcelYard 822838544 (posición 16) y 907223844 ↔ 822838545 (posición 17).
- Mutación: los 6 tests pasan con el precert roto.
- count = 3 en 5.0.9.

**Cambio en el spec.**

Sin cambio.

**Cambio en el plan.**

- Tarea 1: agregar el fixture `elephant2027h1_precerts_par.json` y el test test_precert_y_final_reales_mismo_tbs.
- Tareas 4 y 5: test_parse_error_solo_va_a_entradas y test_bloque_con_entrada_corrupta_avanza_checkpoint.
- log_id `test-<uuid8>` con limpieza al terminar, TTL 60 y conteo solo del rango de prueba.
- L356: verificar que existen las 2 filas reales.

### [25] Mac: consumidores dev detenidos, menos peticiones, TTL corto y disco (H59, H75)

Severidad: **media**

**Por qué.**

- Los consumidores dev nunca se detienen y duplican la ingesta de la VM.
- Descargan unos 66-81 GB al día.
- Con TTL de 24 h y commitlog de 8 GiB, la base dev llega a ~38 GB, cuando la Mac tiene ~50 GiB libres.

**Evidencia.**

- Ancho de banda medido: 526-631 KB por bloque con gzip y 355-377 KB por tile.
- 664 B por evento y réplica.
- La carga sobre los logs no es problema: ~1 petición/s.

**Cambio en el spec.**

§5.8 L313: 'TTL de 2 h en dev; los consumidores de la Mac nunca corren al mismo tiempo que los de la VM.'

**Cambio en el plan.**

- L27 y L210: init_db en dev con --ttl 7200 y --gc-grace 3600.
- L352: tree_size solo se consulta al alcanzar el último conocido.
- Al final de las Tareas 5 y 6: `docker compose stop` de los consumidores.
- Tarea 7: verificar que la Mac no está ingiriendo.
- Detener el perfil dev antes de usar los labs del curso.

### [26] La tasa por minuto de Elephant sale cuantizada: medirla con el timestamp del STH (H40)

Severidad: **media**

**Por qué.**

El STH de Elephant cambia cada ~123 s, así que muestrear por minuto da 0, 0, 550… y el README reportaría un mínimo de 0/s. Además, la Mac se suspende.

**Evidencia.**

- Tasas por minuto: [0,0,550,0,454,0,431,0,392,0].
- 291.7/s por STH contra 244.3/s por reloj.
- `pmset`: sleep 1.

**Cambio en el spec.**

§4.2 L80: 'Se mide con timestamps de STH, o con el checkpoint y el reloj, en ventanas de 2 min o más.'

**Cambio en el plan.**

Tarea 8:
- `cabeza() -> (tree_size, ts_ms)`, con test de MockTransport.
- medir() da lecturas crudas, ventanas() arma ventanas de 120 s o más (un STH repetido no cuenta como 0) y resumen() da media, mediana, p95 y mínimo.
- Correr con `caffeinate -i` y completar con 24 h de los logs del consumidor.

### [27] Evidencia de escritura, latencia, sharding y caída de un nodo en el Plan 1 (H48, H34; regla de lectura de H42)

Severidad: **media**

**Por qué.**

Las etapas 2 y 3 piden escritura rápida, latencia mínima, carga sin pérdida y alta disponibilidad con sharding. El Plan 1 no mide nada de eso, y con RF = N = 3 cada nodo muestra 100 %. Además, leer por_dominio sin rango falla.

**Evidencia.**

- `status ct`: 100 % en los 3 nodos.
- Con un nodo caído: 19,991/20,000 y luego 20,000/20,000; los hints tardaron 57 s.
- por_dominio con LIMIT: 4.7-6 ms; sin rango ni LIMIT: READ_TOO_MANY_TOMBSTONES a los 0.6 s.

**Cambio en el spec.**

- §2 L38: 'No-meta: la caída del servidor físico. Sí se demuestra alta disponibilidad a nivel de nodo y de proceso.'
- §5.2: sharding con el anillo y un keyspace demo (D13); toda lectura de por_dominio con rango de 24 h o menos y LIMIT.
- §5.6.1: la carga se mide con eventos sintéticos.

**Cambio en el plan.**

Tarea 7:
- Step 6b: `carga_escritura.py` con Events sintéticos (*.invalid) a 0.5× y 1× la tasa durante 10 min, más 5 min sin límite, y un recuento final (0 perdidos).
- `latencia_consultas.py`: 1,000 ejecuciones por consulta en LOCAL_QUORUM, p50/p95/p99; la consulta de por_dominio con `not_before >= ? LIMIT ?`.
- L354: agregar seg_lectura y seg_escritura.
- Step 4b: status, ring, describering y getendpoints, más el keyspace demo.
- Step 6c: detener cassandra-2 unos 10 min y reportar WriteTimeouts, hints y el verificador.

### [28] Neo4j: imagen con GDS fijado, memoria correcta, contraseña y modo solo lectura demostrado en la Mac (H22, H36, H38, H57, reglas de H35, texto de H37)

Severidad: **media**

**Por qué.**

- El Plan 1 solo prende Neo4j en la VM para un WCC de 5 nodos: sin autenticación, sin esquema, sin modo solo lectura y sin test de acceso.
- Si la VM se atrasa, el avance se queda sin OLAP.
- La Mac tiene 3.83 GiB, no 4.5, y 'Neo4j con 1 GB' muere.
- Con heap de 1.5G sin Xms, Neo4j llega al límite.
- NEO4J_PLUGINS descarga GDS en cada arranque; si falla, Neo4j arranca sin GDS.

**Evidencia.**

- Spike Neo4j: read_only funciona en Community.
- Un volumen nuevo arrancado en solo lectura queda offline, y un GET a 7474 no lo detecta.
- El apagado tarda 10.4 s, y Compose mata a los 10 s.
- Mac con 1g: OOM a los 26 s; con 1.5g: pico de 1,462 MiB.
- Prod literal: anon de 2,391-2,503 MiB; con heap de 1g fijo: ~2.0 GiB.
- Con ADD --checksum, gds.version() da 2.13.15 sin descargas.

**Cambio en el spec.**

- L60: 3.83 GiB.
- §5.4 L205: imagen propia con neo4j:5.26.33-community y el jar 2.13.15 fijado por checksum; heap de 1g fijo, pagecache de 512m, ExitOnOutOfMemoryError, límite de 2.5g, stop_grace_period de 2m y healthcheck con consulta.
- L217: el primer arranque va en escritura, con el procedimiento de recuperación.
- L313: Mac con 1.5g, heap 512m y pagecache 128m.
- §5.9: agregar neo4j/Dockerfile y quitar neo4j.conf.

**Cambio en el plan.**

- L12 y L28: los valores de arriba.
- Tarea 7b nueva, en la Mac, de 2-3 h:
  - `infra/neo4j/Dockerfile` (spike-neo4j-gds/build_neo4j/Dockerfile);
  - servicio neo4j en compose.dev.yml, copiado de spike-neo4j-gds/compose.recomendado.yml: AUTH con `:?`, `read__only=${NEO4J_SOLO_LECTURA-neo4j}` y healthcheck por wget con la contraseña tomada de NEO4J_AUTH;
  - esquema.cypher, verificar_gds y su variante de lectura;
  - test_neo4j_acceso.py;
  - el paquete `neo4j` en el grupo dev.
- L421: lo mismo en prod.

### [29] Disco: el spec cuenta solo entries; volumen de 200 GB y cifras completas (H20)

Severidad: **media**

**Por qué.**

El '~45 GB' cuenta solo entries. Le faltan certificates, por_dominio, la retención de 28 h, el commitlog, los hints y el SO. Con 150 GB se desperdician 50 GB gratis y se pierde rendimiento de disco.

**Evidencia.**

- tablestats: 272.7, 312.5 y 124.9 B por fila.
- 86 GB con RF3 y 28 h (56 GB con blob y frozen).
- 150 GB dan 9k IOPS y 72 MB/s; 200 GB dan 12k IOPS y 96 MB/s.

**Cambio en el spec.**

§4.6 L84 y §5.2 L149: '~660 B por evento y réplica (~430 con blob y frozen); 55-95 GB más commitlog, SO y reserva: 60 % o menos de 200 GB.'

**Cambio en el plan.**

- L410: 200 GB.
- oracle.md: comprobar `df -h /`; si hace falta, growpart y resize2fs.
- Al recrear la VM, borrar el volumen viejo.
- auto_snapshot sigue en true; después de un DROP o TRUNCATE, correr clearsnapshot.

### [30] README: etapa 2 completa, Resumen y 'Cómo correrlo'; CAP con LOCAL_QUORUM y justificación del OLAP (H21, H49, H47, H51)

Severidad: **media**

**Por qué.**

La etapa 2 se exige en el README.md, pero la Tarea 9 la manda a docs/arquitectura.md. Faltan el Resumen, el propósito, 'Cómo correrlo', la escritura rápida y el sharding. El CAP dice AP, pero se usa LOCAL_QUORUM. Tampoco se justifica la ausencia de procesamiento distribuido.

**Evidencia.**

- Rúbrica: p. 2 'Resumen'; p. 3 'escritura rápida… en el README.md'; p. 1 'procesamiento distribuido… cargas simultáneas'.
- Plan L70-71 y L457-479.
- Spec L126 y L162.

**Cambio en el spec.**

- L160-164, CAP nuevo: AP con consistencia ajustable; RF 3 con LOCAL_QUORUM y W+R > RF. Con 1 nodo caído se sigue (con timeouts transitorios y reintentos); con 2 caídos da Unavailable y se prefiere C, sin pérdida porque se relee el log. Neo4j es CP. Las tablas con TTL no se reparan.
- §6, fila 'Motor OLAP y procesamiento': Neo4j + GDS y jobs por lote; Cassandra es la parte distribuida; Spark no cabe; GDS Community usa 4 hilos o menos.

**Cambio en el plan.**

- L5: README con la etapa 1, la etapa 2 completa y 'Cómo correrlo'.
- L70-71: quitar docs/arquitectura.md.
- Tarea 9 Step 1, con los encabezados de la rúbrica: Enlaces; Resumen; Origen y propósito; Diccionario (17 atributos y la entrada cruda); Cuantitativas (derivadas sin tocar código); Cualitativas; Texto; Series; Ética; Caudal; Limitaciones (2 de 20 logs; 4-13 % va a 2026h2). Conservar el encabezado y la tabla de integrantes.
- Step 3 → 'Etapa 2': mermaid; modelo; sharding ([27]); escritura rápida; accesos (MODIFY incluye TRUNCATE; Neo4j en solo lectura); CAP; resultados.
- Paso nuevo: 'Cómo correrlo'.

### [31] Ética (§7): sesgos, datos personales, cero contacto y divulgación (H50, H60, C07, H63)

Severidad: **media**

**Por qué.**

La rúbrica pregunta por sesgos y datos sensibles. §7 no trata:
- los sesgos;
- los datos personales de CT ni su base legal;
- un plazo de supresión.
'Nunca visitar' no cubre DNS ni terceros, y la lectura de papers recomienda resolver, visitar y consultar a VirusTotal o GSB. La divulgación se promete sin protocolo.

**Evidencia.**

- Rúbrica p. 3.
- 0 menciones de 'sesgo'.
- LFPDPPP 2025: artículos 2-V, 2-IX, 2-X, 9-II, 10, 17 y 18.
- 20.6 % de los certificados traen un SAN bajo sufijo privado, 0.03 % con forma de nombre y apellido, y O= en 0.7 %.
- Papers L171, 241, 380, 389, 681 y 686.

**Cambio en el spec.**

- L350: 'pueden incluir datos personales'.
- L352: 'Cero contacto, ni directo ni por terceros: sin DNS, HTTP, capturas, WHOIS/RDAP, VirusTotal, urlscan ni GSB con URL; solo comparación sin conexión; los casos sin decidir quedan indeterminados.'
- L356: según D16.
- 7.1 'Sesgos y cobertura'.
- 7.2 'Datos personales': minimización, 24 h, fin estadístico, solo agregados, medidas de seguridad, sin invocar 'fuente pública' y fecha de supresión (D15).
- Logs y fixtures sin dominios con señal; tests con .example o .invalid; salidas con dominio[.]mx.
- En los papers, marcar esas recomendaciones como 'no aplica'.

**Cambio en el plan.**

- L31: '…ni WHOIS/RDAP ni terceros'.
- Tarea 9 Step 2: la base incluye 7, 7.1 y 7.2, con los datos medidos que prepara Claude.

### [32] Validación diferida solo a 7 días, con fotos de los feeds desde esta semana (H65)

Severidad: **media**

**Por qué.**

Con el detector entre el 24 y el 28-nov, la revisión a 30 días cae después del cierre. Para medir cuántos días antes se detectó, hace falta la fecha de entrada al feed, y PhishTank borra lo que ya está offline.

**Evidencia.**

- 24-nov + 30 días = 24-dic.
- OpenPhish publica su historial en github.com/openphish/public_feed (cada 12 h).

**Cambio en el spec.**

- L198: 'Solo a 7 días, con las señales hasta C−9; se reporta la cota inferior y la mediana; si cubre menos de 3 días, se presenta como piloto; las de 30 y 90 días pasan a §9.'
- Después de L199: 'Historial de feeds desde la semana 1 en datos/privado/.'

**Cambio en el plan.**

Tarea 7, paso nuevo: crontab diario en la VM que guarda OpenPhish y PhishTank (con llave y User-Agent) en datos/privado/, que nunca se versiona.

### [33] Parser estricto: un tile truncado no debe convertirse en parse_error (H41)

Severidad: **baja**

**Por qué.**

'Cualquier excepción → parse_error' no distingue un DER malo de un tile truncado: en el segundo caso, el checkpoint avanza y el verificador da 0 huecos. El índice no se verifica contra leaf_index.

**Evidencia.**

- tile.py con el tile cortado a la mitad: 128 entradas sin error; con −100 B: 256 sin error.
- leaf_index coincide en 30,464 entradas.

**Cambio en el spec.**

§5.1 L105: 'parse_error solo cuando falla el DER; un error de encuadre es un error del bloque y se reintenta.'

**Cambio en el plan.**

- L143: parse_tile estricto: longitudes, entry_type ∈ {0,1}, consumo exacto, 256 entradas y leaf_index buscado por tipo. Si algo falla, ValueError.
- parse_rfc6962 valida versión y leaf_type.
- L150: en un precert, tbs = sha256(raw.tbs) aunque falle el DER.
- Tests de tile truncado y de leaf_index malo.
- Fijar cryptography en uv.lock.

### [34] Caída de un nodo: no exigir 0 errores; reportar timeouts y reintentos (H33)

Severidad: **baja**

**Por qué.**

Con 2 réplicas vivas, una pausa de más de 2 s da WriteTimeout aunque la fila sí se escriba. El reintento es correcto, pero los timeouts y reintentos no se ven en ningún lado.

**Evidencia.**

- write_request_timeout es de 2000 ms.
- 9 WriteTimeout en 20,000 escrituras, con todas las filas confirmadas en ALL; 2 en 180,000.
- Con WriteType.SIMPLE, el driver hace RETHROW.

**Cambio en el spec.**

- §5.6.3 L272: 'Criterio: 0 huecos y conteo completo en ALL tras hints y repair; se reportan timeouts y reintentos, no se exige 0 errores.'
- L278: agregar los reintentos por tipo.

**Cambio en el plan.**

- Tarea 5: WriteTimeout se trata como transitorio y el JSON lleva los reintentos por tipo.
- Tarea 7 Step 6c usa este criterio.

## Pospuestos (21)

### H16: el score lee el estado que escribe el mismo bloque

**Plan.** 2

**Por qué.** El Plan 1 no implementa el score. En el Plan 2 el score debe ser una función pura del certificado; 'llave ya vista' y 'primera vez' se calculan en lote o salen del score. Lo decide André (recomendado: sacarlas).

### H17: la regla 'distancia ≤ 2' marca casi un cuarto del stream

**Plan.** 2

**Por qué.** Dispara en el 28-29 % de los certificados; ~8.7 M al día llegarían a score ≥ 4. Hace falta una distancia escalada por longitud y una compuerta en sombra antes de escribir en senales. Hoy solo se marca L182 como 'pendiente'.

### H18: el detector y los agregados arrancan tarde

**Plan.** 2

**Por qué.** El esquema y el job por bucket ya están en [22] (D11). Para el Plan 2 queda el detector v0 desde ~24-nov y decidir si la consulta 2 va por día.

### H28: la trazabilidad de la etapa 5

**Plan.** 4

**Por qué.** trazar.py vuelve a pedir la entrada al log y recalcula tbs_sha256. Las tablas con TTL se capturan dentro de las primeras 24 h. 'Dominio caducado' no sirve como ejemplo, porque nada de estos logs vence antes de 2027. André decide el caso (recomendado: un *.gob.mx benigno).

### H35: ciclo escritura → solo lectura de Neo4j

**Plan.** 3

**Por qué.** Las reglas ya están en [28]. El ciclo diario es del Plan 3.

### H37: Neo4j y Cassandra a la vez en la Mac

**Plan.** 3

**Por qué.** El texto del spec ya se corrige en [28]. Cómo conviven se resuelve al cargar.

### H42: partición caliente en por_dominio

**Plan.** 4

**Por qué.** La clave no cambia (0.6-1.0 M filas al día en el dominio más frecuente). La regla 'rango + LIMIT' ya está en [27].

### H46: respaldo fuera de la VM

**Plan.** 2

**Por qué.** Aplica cuando haya tablas sin TTL con datos: COPY nocturno cifrado y copia en la Mac, fuera del repo. André decide dónde.

### H52: el entregable 3 no usa el stream

**Plan.** 3

**Por qué.** El cruce de la etapa 4 lo cumplen E2 y E1, así que E2 mínimo pasa a ser obligatorio. Corregir L27 antes de la Tarea 9 Step 2.

### H53: la etapa 5 pide gráficas

**Plan.** 4

**Por qué.** analisis/graficas.py, solo con agregados y suprimiendo las celdas con menos de 5.

### H61: consulta 5 sobre la 69-B

**Plan.** 3

**Por qué.** Solo 'Definitivo', separando antes y después de la publicación. Se suprimen las celdas con menos de 5 proveedores. André decide el nivel de detalle.

### H62: exposición en demos y capturas

**Plan.** 4

**Por qué.** Reglas de 5.7 para el README y las capturas. En Neo4j, rfc_hmac en lugar del RFC (lo decide André).

### H64: términos de OpenPhish y PhishTank

**Plan.** 2

**Por qué.** Los feeds solo van en datos/privado/, que ya queda ignorado en [15]. PhishTank requiere llave y User-Agent.

### H66: reproceso y re-puntuación

**Plan.** 2

**Por qué.** Agregar --solo-derivados con su propio checkpoint y detector_version. André decide cómo maneja la consulta 2 los cambios de reglas.

### H68: la consulta 4 mide renovaciones

**Plan.** 3

**Por qué.** Recomendado renombrarla a 'FQDN con certificado emitido en la ventana'.

### H69: la consulta 3 mezcla unidades

**Plan.** 4

**Por qué.** Contar entradas por log, tipo y O del emisor; conteos_bucket de [22] ya lo soporta.

### H70: mapa por estado

**Plan.** 4

**Por qué.** En el nivel 1, solo señales que imitan dominios estatales, y el estado se calcula en lote. Puede recortarse (D19).

### H73: lápidas al leer entradas viejas

**Plan.** 4

**Por qué.** Regla corregida: leer por partición y con rango de idx. Ya se aplica al verificador en [22].

### H74: repair diario de las tablas con TTL

**Plan.** 4

**Por qué.** El repair diario va solo sobre system_auth y las tablas sin TTL, con gc_grace de 4 h.

### C04: quién corre los jobs programados

**Plan.** 2

**Por qué.** Un crontab en la VM con `compose run --rm jobs` y `exec nodetool` (JMX solo es local), con registro y latido. En el Plan 1 el verificador corre como servicio.

### C06: cargas operacionales y analíticas al mismo tiempo

**Plan.** 4

**Por qué.** Una corrida mixta de 60 min y una sección de 'Escalabilidad'.

## Descartados (24)

- **H73: '~1 M lápidas por bucket; leer buckets de 24-28 h falla'.** Se refutó: la evidencia usaba un TTL de 20 s, menor que gc_grace. Con un TTL de 86,400 s, leer un bucket viejo solo produce avisos; lo que falla es un recorrido que cruza 2 o más buckets expirados.
- **H51: jobs paralelos por rangos de tokens.** Gastan la misma CPU por fila, leen entre 24 y 28 veces más filas y compiten con la ingesta; con RF = N = 3 no reparten el trabajo.
- **Agregar el día a la clave de partición de por_dominio (spike de librerías).** Con un TTL de 24 h casi no acota nada y TWCS ya reparte las escrituras. El riesgo real son las lecturas sin rango, que se resuelven en [27].
- **H20: auto_snapshot: false.** Se queda en true, y después de un DROP o TRUNCATE intencional se corre clearsnapshot.
- **H20: el disco al 97 %.** Es el extremo pesimista. Con 200 GB y blob/frozen queda en ~60 %.
- **H32: build + pull_policy: build en cassandra-1.** pull_policy: build reconstruye y recrea los 3 nodos en cada `up -d`.
- **H58: activar MFA en Oracle.** Oracle ya lo exige por defecto.
- **H59: max_rps y la carga sobre los logs.** Es ~1 petición por segundo por log, y Sectigo permite 30 rps. Lo que sí importa es la red y el disco de la Mac.
- **H48 y spec 5.6.1: carga máxima releyendo el log.** Mide la lectura del log, no la base. Se reemplaza por la carga sintética de [27].
- **Título de H43.** Ningún SAN real hizo lanzar a normalizar_san (0 de 87,123). Queda como regla de robustez.
- **Primera mitad de H29.** No pasa con el healthcheck original; solo aparece con el de [7], y se cubre en [16].
- **H33: 'una prueba que exija 0 errores fallaría'.** No existe una prueba así.
- **H07: severidad crítica y el OOM como prueba para la VM.** El entorno tenía 8 CPU; queda como alta.
- **H11, puntos 2 y 5.** Exagerados. Con el compose literal, OOMKilled funciona; deja de servir cuando se agrega restart.
- **H67: 'a gob_mx le faltan campos'.** El spec ya le da los campos de senales.
- **H19: el MMD y el desorden de timestamps.** Pesan poco: el desorden es de 19 s o menos. El problema real es que falta un registro durable.
- **H26: preguntar en clase y lo del Educator Program.** No hay clase antes del 23, y Community en solo lectura ya está decidido.
- **H49: agregar campos al Event.** Se usan variables derivadas sin tocar el código.
- **C07: CLAUDE.md versionado.** Choca con la regla de no dejar rastro de Claude en el repo.
- **H65: 'OpenPhish no tiene fecha de entrada'.** El historial de su repositorio público da esa fecha.
- **H66: 'releer cuesta ~1-2 h por día'.** Solo aplica a ParcelYard. En Elephant, más allá de 5 días cuesta 13-32 s por bloque.
- **H71: 'baja 30-39 % la CPU'.** Está inflado: es ~25 % en el servidor y ~20 % en el cliente.
- **H54: 'dos procesos se pisan' y 'el --inicio retrocede'.** Si el checkpoint va primero, no hay regresión; con dos procesos hay retrabajo, pero no huecos.
- **H09: 'la Mac no sustituye la VM'.** Matizado: con 512M y swap, los 3 nodos quedaron UN en la Mac. Sirve como plan B de demostración.

## No verificados (37)

- **HEAP_NEWSIZE se ignora con G1.** Los dos spikes lo confirmaron. Se quita en [10].
- **scylla-driver como salida de emergencia.** Lo que falla es `import cassandra.cluster`, no `import cassandra`; en la Mac necesita AddressTranslator. Quitar L12 y L264 del plan y L317 del spec. Salida de emergencia: pyasyncore.
- **vm.max_map_count bajo.** Agregar a oracle.md el valor 1048575 en sysctl.d. No se probó en la VM.
- **MODIFY incluye TRUNCATE y DELETE.** Documentarlo en el control de accesos ([30]).
- **listpendinghints vacío con el nodo caído.** Confirmado en el spike de 3 nodos. Medir con du -sh y buscar 'Finished hinted handoff' ([27]).
- **docker stop manda SIGKILL en la Mac.** Confirmado: StopTimeout es de 1 s. Poner stop_grace_period de 60 s ([17]).
- **WhiteListRoundRobinPolicy desde el host.** Confirmado; va en conectar() ([15]).
- **repair -full al subir el RF.** Lo pide el propio servidor; va en [6] y [16].
- **`up -d` sin --wait.** Los 3 nodos tardan 3 min 31 s; usar --wait ([6]).
- **NEO4J_PLUGINS con comillas simples.** Deja de importar con el jar fijado ([28]).
- **En Community, un segundo usuario es otro admin.** Confirmado: cambió la contraseña de neo4j. No crear un 'analista' en Neo4j.
- **Montar neo4j.conf borra la configuración.** Confirmado; configurar con variables y quitar el archivo del 5.9.
- **Reporte de uso de Neo4j.** usage_report=false en el Dockerfile ([28]).
- **Las proyecciones de GDS se pierden y la agregación omite los nodos aislados.** Para el Plan 3.
- **Punycode del test.** Verificado por dos spikes; ya está en [5].
- **El OID .2.3 es IV, no OV, y hay APIs deprecadas.** Mapear a 'IV' (0 casos en 45,824). Las APIs nuevas ya están en [19] y [5].
- **El parseo cuesta 62-91 µs, no 30-50.** Medido; se corrige en [11].
- **cmurmur3 roto en macOS.** Sin efecto. No hay que hacer nada.
- **No hay librería de confusables mantenida.** Plan 2: skeleton propio con confusables.txt.
- **Licencias de terceros.** Agregar una sección al README; psl.dat va sin editar.
- **Costo de la opción C y trampa del trial.** Cubierto por [9].
- **Firewall: UFW e iptables.** oracle.md ([8]): sin UFW, solo 127.0.0.1, comprobar con `nc -vz` desde fuera. Verificar `iptables -S`.
- **2027h1 no recibe todo lo nuevo.** Entre 4 y 13 % va a 2026h2, y desde el 13-dic los certificados de 198-200 días van a 2027h2. Va en Limitaciones ([30]).
- **El User-Agent no tiene contacto.** Agregar el URL del repo, y que todo script use el cliente de ingesta.logs.
- **Desalineaciones entre spec y plan.** L109 debe decir x509/precert; copiar la estructura al 5.9; save_checkpoint con log_id en L352.
- **Fixtures con dominios reales y S variable.** Fijar S y verificar el sha256 y la ausencia de correos o marcas. El repo es privado.
- **Reglas para gob.mx, dominios de ejemplo y logs.** Están en [31].
- **Campos del grafo de campañas.** Plan 3: el nodo es el dominio registrado.
- **Los logs de Docker no tienen tope.** Usar logging local de 20m×3 ([17]).
- **Supuestos de E2/E3.** Plan 3; datos/descargas ya queda ignorado ([15]).
- **La contingencia GDELT no es real.** Casi todo es específico de CT. André decide si la quita (L70-73).
- **Integrantes y participación.** Conservar la tabla ([30]). André decide quién expone.
- **Choque con los labs del curso.** Detener el perfil dev antes, o usar el puerto 19042 ([25]).
- **CPU en A1 (H10).** Las cifras 1.2-2.9 vCPU con 2 vCPU y 43-56 % con 4 son proyecciones; se miden en [11].
- **A1 'administratively disabled' (H46).** No verificado.
- **Cifras de crt.sh para gob.mx (H67, H68).** No se contactó crt.sh.
- **VM lista el 19-20 nov con el plan actual (H09).** Es una estimación.

## Spikes (6)

### spike-cassandra-1-nodo

**Resumen.**

Prueba con 1 nodo de Cassandra 5.0.9 en la Mac (Apple M2, 8 GB; Docker Desktop 29.1.3 con 8 vCPU y 3.83 GiB). La imagen es arm64 v8 con Java Temurin 17.0.21 y G1GC. Drivers: cassandra-driver 3.30.1 y scylla-driver 3.29.13.

NO SE ESCRIBIÓ REPORTE.md: el entorno bloquea archivos de reporte desde subagentes. Todo el contenido va en esta salida. La evidencia cruda está en .../revision/spike-cassandra-1-nodo/ (logs/, scripts/, cql/, compose-*.yml, *-dockerfile/).

TRES PUNTOS EN LOS QUE EL PLAN FALLA TAL COMO ESTÁ ESCRITO (críticos):
(1) ENTRIES es palabra reservada de CQL. `CREATE TABLE ct.entries` da SyntaxException, y lo mismo cualquier `FROM ct.entries` (test de la Tarea 4, línea 307; verificador de huecos; job horario). Hay que renombrar la tabla a `entradas`, también en el spec.
(2) El yaml trae SimpleSnitch, así que el DC se llama `datacenter1`. `NetworkTopologyStrategy` con 'dc1' falla al crear `ct` y al alterar `system_auth` (`Unrecognized strategy option {dc1}`). Si después se cambia el snitch sobre el mismo volumen, el nodo no arranca (exit 100). Se arregla con GossipingPropertyFileSnitch en el Dockerfile; el archivo rackdc ya trae dc=dc1.
(3) El healthcheck `cqlsh -u cassandra -p cassandra` queda `unhealthy` para siempre en cuanto `init_db` desactiva ese rol. Verifiqué que `docker compose up -d` y `docker compose start` de un servicio con `depends_on: service_healthy` fallan con `dependency failed to start ... is unhealthy`. Eso rompe la prueba de caos de la Tarea 6 y el arranque encadenado de la Tarea 7. Se arregla con `bash -c '</dev/tcp/127.0.0.1/9042'`, que tarda 1 ms, más `start_period`.

DOS RIESGOS ALTOS PARA LA VM:
- Memoria: con heap de 1200M y `mem_limit: 2g` el nodo queda al límite. En reposo usa 1,867 de 2,048 MiB. Bajo carga, la memoria anónima llegó a 1.69-1.89 GiB, y en una corrida el cgroup tocó el límite 2,977 veces. No hubo OOM-kill.
- CPU: extrapolando, la ingesta estable a ~1,500 escrituras/s con RF 3 necesitaría entre 1.1 y 2.2 vCPU de los 2 que tiene la VM (confirmado en la documentación de OCI: 1 OCPU A1 = 1 vCPU). La compuerta de la semana 1 solo mide memoria.

PROBLEMAS MEDIOS:
- `concurrent_compactors` viene comentado en el yaml, así que el `sed` del plan no lo cambia.
- `init_db` necesita reintentos: el rol `cassandra` aparece ~10 s después de que abre el puerto. Se midieron 10.4 s.
- Lápidas en cada INSERT: las listas no congeladas escriben una lápida de colección (30,000 de 30,000 filas), y enlazar `None` escribe una lápida de celda (13 avisos "Read 5000 live rows and 5000 tombstone cells"). Se arregla con `frozen<list<text>>` y `UNSET_VALUE`.

PROBLEMAS BAJOS:
- `HEAP_NEWSIZE` se ignora con G1.
- `scylla-driver` no funciona como reemplazo en la Mac sin un `AddressTranslator`.
- `vm.max_map_count` está bajo para Cassandra (aplica a la VM).
- El permiso `MODIFY` incluye `TRUNCATE`.

LO QUE SÍ FUNCIONA:
- El `sed` del plan activa `PasswordAuthenticator` y `CassandraAuthorizer`: en 5.0.9 son líneas simples, y `role_manager` ya es `CassandraRoleManager`.
- Cassandra acepta TWCS de 1 h, `default_time_to_live=86400`, `gc_grace_seconds=10800`, UCS y el `CLUSTERING ORDER BY` parcial.
- `ALTER ROLE cassandra WITH SUPERUSER = false AND LOGIN = false` se permite como `admin_huella`.
- Los roles y GRANT funcionan, y los 3 tests de roles del plan pasan copiados tal cual (3 passed, dos veces).
- `cassandra-driver` 3.30.1 importa y conecta en Python 3.12, en macOS y en Linux arm64 (`LibevConnection`, protocolo v5). No aparece "Unable to load a default connection class".
- Con prepared statements y `execute_concurrent_with_args` (concurrencia 64, `raise_on_first_error=True`) a `LOCAL_QUORUM`: 5,800-8,300 escrituras/s y 0 escrituras perdidas en 21 corridas.

CAMBIOS PROPUESTOS ANTES DE EMPEZAR:
- Tarea 3: usar el Dockerfile corregido, el healthcheck por TCP, quitar `HEAP_NEWSIZE`, el esquema corregido y el `init_db` con reintentos.
- Tarea 4: enlazar `UNSET_VALUE` en lugar de `None` y consultar `entradas`.
- Tarea 7: decidir heap y `mem_limit`, fijar `MAX_DIRECT_MEMORY_SIZE`, subir `vm.max_map_count` en `oracle.md` y medir CPU y lag en la compuerta, además de la memoria.

LIMPIEZA: se eliminaron todos los contenedores, volúmenes, redes e imágenes construidas con prefijo spike-. Se conservaron las imágenes descargadas `cassandra:5.0.9` y `python:3.12-slim`. No se tocó el contenedor ajeno `oficio-cassandra-1`, que apareció a las ~23:05 y compitió por CPU en la última corrida. No se modificó el repositorio.

**Números.**

Entorno: Mac M2 (4 núcleos de rendimiento + 4 de eficiencia), Docker Desktop con 8 vCPU y 3.83 GiB.

Arranque y login:
- Puerto 9042 abierto a los 59-61 s.
- Login de cassandra/cassandra a los 69.1-70.8 s; antes hay ~10 s de 'Bad credentials'.
- init_db lanzado justo tras healthy: 10.4 s de reintentos; terminó con 18 OK a los 71 s.
- Reinicio con datos: 13.2 s.

Healthchecks (mediana de 5 corridas):
- /dev/tcp: 0.001 s y 0.001 s de CPU.
- nodetool statusbinary: 0.408 s, 1.035 s de CPU y 107-112 MiB de pico.
- cqlsh del plan: 0.480 s y 0.295 s de CPU.

Carga (filas de 492 B con 2 SANs, LOCAL_QUORUM, prepared, execute_concurrent_with_args, 100,000 filas):
- Cliente macOS: concurrencia 64 → 6,374 y 5,804 escrituras/s; concurrencia 128 → 6,905 y 6,457.
- Cliente Linux arm64: concurrencia 64 → 6,528 y 8,287; concurrencia 128 → 8,064 y 8,139.
- Nodo con config de producción (heap 1200M): 6,968-7,688 escrituras/s.
- CPU del cliente por escritura: 100-138 µs (proceso); 137-165 µs (cgroup del contenedor).
- CPU del servidor por escritura (RF 1): 165-252 µs, mediana ~190. Con listas frozen: 168-194 µs (≈ −15 %).
- Núcleos del servidor: 1.26-1.64 a 6,000-8,000 escrituras/s.
- docker stats durante la carga: CPU 34-325 % (472 % en el calentamiento); memoria 1.53-1.90 GiB.
- Bloque de 256 escrituras: p50 26-35 ms, p95 66-110 ms, máximo 106-544 ms.
- Pérdidas: 0 en 21 corridas (65,536 filas por bucket).

Lápidas:
- Lista no congelada: 30,000 de 30,000 filas con deletion_info.
- None enlazado: 13 avisos por bucket leído y 'Average tombstones per slice' de 3,348.7. Con UNSET_VALUE: 0 avisos.

Memoria:
- Heap 768M: 1,540 MiB en reposo; pico residente de la JVM 1.77 GiB tras la carga.
- Heap 1200M con mem_limit 2g: 1,867 MiB en reposo; memoria anónima de 1,691-1,893 MiB bajo carga; memory.current hasta 2,047 MiB; memory.events max = 2,977 en una corrida y 0 en la otra; 0 OOM.
- NMT: 1,676 MiB comprometidos (heap 1,200 + Other 194 + GC 95 + Thread 61 + Metaspace 49 + Code 35 + resto). Unos 217 MiB más de malloc quedan fuera de NMT.
- MaxDirectMemorySize automático: 979M. En la VM de 12 GB serían ~3 GB por nodo (cálculo).

Presupuesto de CPU (extrapolación):
- OCI: 1 OCPU A1 = 1 vCPU, así que la VM tiene 2.
- A 1,500 escrituras/s con RF 3: servidor 0.66-0.86 núcleos de M2 + cliente 0.21-0.25 = 0.87-1.11 núcleos de M2.
- Con un factor de 1.3-2× entre M2 y Neoverse N1: ~1.1-2.2 vCPU de 2.

**Fragmentos probados.**

{
 "nombre": "infra/cassandra/Dockerfile (probado; el build falla si algún sed no aplica)",
 "contenido": "FROM cassandra:5.0.9\n# authenticator/authorizer son lineas simples en 5.0.9; concurrent_compactors viene COMENTADO y el snitch es SimpleSnitch (DC=datacenter1).\n# GossipingPropertyFileSnitch toma dc=dc1 / rack=rack1 de cassandra-rackdc.properties (valores por defecto de la imagen).\nRUN set -eux; \\\n    y=/etc/cassandra/cassandra.yaml; \\\n    sed -i -E \\\n      -e 's/^authenticator:.*/authenticator: PasswordAuthenticator/' \\\n      -e 's/^authorizer:.*/authorizer: CassandraAuthorizer/' \\\n      -e 's/^#?[[:space:]]*concurrent_compactors:.*/concurrent_compactors: 1/' \\\n      -e 's/^endpoint_snitch:.*/endpoint_snitch: GossipingPropertyFileSnitch/' \\\n      \"$y\"; \\\n    grep -qx 'authenticator: PasswordAuthenticator' \"$y\"; \\\n    grep -qx 'authorizer: CassandraAuthorizer' \"$y\"; \\\n    grep -qx 'role_manager: CassandraRoleManager' \"$y\"; \\\n    grep -qx 'concurrent_compactors: 1' \"$y\"; \\\n    grep -qx 'endpoint_snitch: GossipingPropertyFileSnitch' \"$y\"; \\\n    grep -qx 'dc=dc1' /etc/cassandra/cassandra-rackdc.properties\n# Resultado verificado: nodetool status -> 'Datacenter: dc1'; nodetool compactionstats -> 'concurrent compactors 1'."
}

{
 "nombre": "Servicio cassandra para infra/compose.dev.yml con healthcheck sin credenciales (probado como compose-b-corregido.yml en el puerto 19042)",
 "contenido": "services:\n  cassandra:\n    build: ./cassandra            # Dockerfile corregido\n    environment:\n      MAX_HEAP_SIZE: 768M          # sin HEAP_NEWSIZE: con G1 se ignora\n    ports:\n      - \"127.0.0.1:9042:9042\"\n    healthcheck:\n      # Sin credenciales y sin JVM. El puerto CQL abre al final del arranque (\"Startup complete\").\n      # Sigue healthy después de desactivar el rol cassandra. Detecta `nodetool disablebinary`. Tarda ~1 ms.\n      test: [\"CMD-SHELL\", \"bash -c '</dev/tcp/127.0.0.1/9042' || exit 1\"]\n      interval: 15s\n      timeout: 5s\n      retries: 4\n      start_period: 180s           # primer arranque ~60 s en la Mac; en la VM de 2 vCPU usar 180-300s\n      start_interval: 3s           # requiere Docker Engine >= 25 (probado en 29.1.3)\n    volumes:\n      - cassandra-datos:/var/lib/cassandra\nvolumes:\n  cassandra-datos:\n# Uso: docker compose -f infra/compose.dev.yml up -d --build --wait\n# Medido: healthy a 59-62 s en el primer arranque y a 13.2 s en un reinicio con datos. Un servicio con depends_on: service_healthy arrancó en ambos casos.\n# En prod (Tarea 7): el mismo bloque en cassandra-1..3 y depends_on: {cassandra-N: {condition: service_healthy}} (con 3 nodos no se probó)."
}

{
 "nombre": "Healthcheck alternativo con nodetool (probado; no recomendado)",
 "contenido": "test: [\"CMD-SHELL\", \"nodetool statusbinary | grep -qx running\"]\n# Hace falta grep -qx: statusbinary devuelve rc=0 también cuando imprime 'not running'. Con `grep -q running` da falso positivo.\n# Costo medido por chequeo: 0.408 s de tiempo real, ~1.0 s de CPU y 107-112 MiB de pico en el MISMO cgroup del nodo (arranca una JVM que hereda MAX_HEAP_SIZE como -Xmx)."
}

{
 "nombre": "Secuencia CQL de init_db que funcionó (RF 1 en dev; en prod 3 y después nodetool repair system_auth)",
 "contenido": "-- 1. Como cassandra/cassandra, reintentando: el rol aparece ~10 s después de que abre 9042 (se midieron 10.4 s)\nCREATE ROLE IF NOT EXISTS admin_huella WITH SUPERUSER = true AND LOGIN = true AND PASSWORD = '<CASS_ADMIN_PASS>';\n-- 2. Reconectar como admin_huella\nALTER KEYSPACE system_auth WITH replication = {'class': 'NetworkTopologyStrategy', 'dc1': 1};\nALTER ROLE cassandra WITH SUPERUSER = false AND LOGIN = false;\nCREATE KEYSPACE IF NOT EXISTS ct WITH replication = {'class': 'NetworkTopologyStrategy', 'dc1': 1};\n-- 3. Después, esquema.cql y roles.cql (fragmentos siguientes). Probado 3 veces desde cero (rc=0, 18 OK).\n--    La segunda corrida es idempotente: solo devuelve avisos 'already granted'."
}

{
 "nombre": "esquema.cql corregido (entries→entradas, listas frozen, clustering explícito)",
 "contenido": "CREATE TABLE IF NOT EXISTS ct.entradas (\n    log_id text, bucket int, idx bigint, log_timestamp timestamp, entry_type text,\n    tbs_sha256 text, spki_sha256 text, serial text, issuer_dn text, issuer_cn text,\n    not_before timestamp, not_after timestamp, subject_cn text, sans frozen<list<text>>,\n    key_type text, validation_type text, parse_error boolean, ingest_ts timestamp, raw_b64 text,\n    PRIMARY KEY ((log_id, bucket), idx)\n) WITH default_time_to_live = 86400 AND gc_grace_seconds = 10800\n  AND compaction = {'class': 'TimeWindowCompactionStrategy', 'compaction_window_unit': 'HOURS', 'compaction_window_size': 1};\n\nCREATE TABLE IF NOT EXISTS ct.certificates (\n    tbs_sha256 text PRIMARY KEY, spki_sha256 text, issuer_cn text, not_before timestamp, not_after timestamp,\n    sans frozen<list<text>>, validation_type text, primer_log_id text, primer_idx bigint, visto_en timestamp\n) WITH default_time_to_live = 86400 AND gc_grace_seconds = 10800\n  AND compaction = {'class': 'TimeWindowCompactionStrategy', 'compaction_window_unit': 'HOURS', 'compaction_window_size': 1};\n\nCREATE TABLE IF NOT EXISTS ct.por_dominio (\n    dominio_registrado text, visto_en timestamp, tbs_sha256 text, fqdn text, log_id text, idx bigint,\n    PRIMARY KEY ((dominio_registrado), visto_en, tbs_sha256)\n) WITH CLUSTERING ORDER BY (visto_en DESC, tbs_sha256 ASC)\n  AND default_time_to_live = 86400 AND gc_grace_seconds = 10800\n  AND compaction = {'class': 'TimeWindowCompactionStrategy', 'compaction_window_unit': 'HOURS', 'compaction_window_size': 1};\n\nCREATE TABLE IF NOT EXISTS ct.senales (\n    marca text, detectado_en timestamp, dominio text, tbs_sha256 text, spki_sha256 text, score int,\n    evidencia frozen<list<text>>, detector_version text, sans frozen<list<text>>, issuer_cn text,\n    validation_type text, not_before timestamp, not_after timestamp, log_id text, idx bigint,\n    estado text, nivel_atribucion text,\n    PRIMARY KEY ((marca), detectado_en, dominio)\n) WITH compaction = {'class': 'UnifiedCompactionStrategy'};\n\nCREATE TABLE IF NOT EXISTS ct.gob_mx (\n    dependencia text, visto_en timestamp, dominio text, tbs_sha256 text, spki_sha256 text,\n    evidencia frozen<list<text>>, detector_version text, sans frozen<list<text>>, issuer_cn text,\n    validation_type text, not_before timestamp, not_after timestamp, log_id text, idx bigint,\n    estado text, nivel_atribucion text,\n    PRIMARY KEY ((dependencia), visto_en, dominio)\n) WITH compaction = {'class': 'UnifiedCompactionStrategy'};\n\nCREATE TABLE IF NOT EXISTS ct.agregados_hora (\n    metrica text, dia date, hora int, clave text, valor bigint,\n    PRIMARY KEY ((metrica, dia), hora, clave)\n) WITH compaction = {'class': 'UnifiedCompactionStrategy'};\n\nCREATE TABLE IF NOT EXISTS ct.checkpoints (\n    log_id text PRIMARY KEY, next_index bigint, tree_size bigint, actualizado timestamp\n);"
}

{
 "nombre": "roles.cql (las contraseñas las interpola el driver como parámetros; probado, idempotente)",
 "contenido": "CREATE ROLE IF NOT EXISTS ingestor WITH PASSWORD = %(CASS_INGESTOR_PASS)s AND LOGIN = true;\nCREATE ROLE IF NOT EXISTS analista WITH PASSWORD = %(CASS_ANALISTA_PASS)s AND LOGIN = true;\nCREATE ROLE IF NOT EXISTS ct_admin WITH PASSWORD = %(CASS_CTADMIN_PASS)s AND LOGIN = true;\nGRANT MODIFY ON KEYSPACE ct TO ingestor;\nGRANT SELECT ON KEYSPACE ct TO ingestor;\nGRANT SELECT ON KEYSPACE ct TO analista;\nGRANT ALL PERMISSIONS ON KEYSPACE ct TO ct_admin;\n-- Cómo se ejecuta: session.execute(sentencia, {'CASS_INGESTOR_PASS': ..., ...}). Los parámetros con nombre se interpolan del lado del cliente,\n-- así que no hay que escapar comillas a mano. Nota: MODIFY también permite DELETE y TRUNCATE (verificado)."
}

{
 "nombre": "Patrón de conexión idempotente con reintentos para infra/init_db.py (probado: 10.4 s de reintentos tras healthy)",
 "contenido": "import time\nfrom cassandra import AuthenticationFailed, ConsistencyLevel\nfrom cassandra.auth import PlainTextAuthProvider\nfrom cassandra.cluster import EXEC_PROFILE_DEFAULT, Cluster, ExecutionProfile, NoHostAvailable\nfrom cassandra.policies import DCAwareRoundRobinPolicy, TokenAwarePolicy\n\ndef es_error_de_credenciales(e):\n    return isinstance(e, NoHostAvailable) and any(isinstance(x, AuthenticationFailed) for x in e.errors.values())\n\ndef conectar(usuario, password, host, port, dc=\"dc1\", plazo=0.0):\n    fin = time.time() + plazo\n    while True:\n        perfil = ExecutionProfile(load_balancing_policy=TokenAwarePolicy(DCAwareRoundRobinPolicy(local_dc=dc)),\n                                  consistency_level=ConsistencyLevel.LOCAL_QUORUM, request_timeout=30)\n        cluster = Cluster([host], port=port, auth_provider=PlainTextAuthProvider(usuario, password),\n                          execution_profiles={EXEC_PROFILE_DEFAULT: perfil}, connect_timeout=5)\n        try:\n            return cluster, cluster.connect()\n        except NoHostAvailable:\n            cluster.shutdown()\n            if time.time() >= fin:\n                raise\n            time.sleep(2)\n\n# Primero admin_huella (así una segunda corrida funciona aunque cassandra ya esté desactivado)\ntry:\n    cluster, s = conectar(\"admin_huella\", PASS[\"CASS_ADMIN_PASS\"], host, port)\nexcept NoHostAvailable as e:\n    if not es_error_de_credenciales(e):\n        raise\n    c0, s0 = conectar(\"cassandra\", \"cassandra\", host, port, plazo=120)   # el rol por defecto aparece ~10 s después del puerto\n    s0.execute(\"CREATE ROLE IF NOT EXISTS admin_huella WITH SUPERUSER = true AND LOGIN = true AND PASSWORD = %(p)s\",\n               {\"p\": PASS[\"CASS_ADMIN_PASS\"]})\n    c0.shutdown()\n    cluster, s = conectar(\"admin_huella\", PASS[\"CASS_ADMIN_PASS\"], host, port, plazo=30)\ns.execute(f\"ALTER KEYSPACE system_auth WITH replication = {{'class': 'NetworkTopologyStrategy', 'dc1': {rf}}}\")\ns.execute(\"ALTER ROLE cassandra WITH SUPERUSER = false AND LOGIN = false\")\ns.execute(f\"CREATE KEYSPACE IF NOT EXISTS ct WITH replication = {{'class': 'NetworkTopologyStrategy', 'dc1': {rf}}}\")\n# Después: cada sentencia de esquema.cql; las de roles.cql con session.execute(q, PASS)"
}

{
 "nombre": "Escritura del Store sin lápidas (probado: 0 avisos de tombstones; ~6,500-8,300 escrituras/s; 0 pérdidas)",
 "contenido": "from cassandra.concurrent import execute_concurrent_with_args\nfrom cassandra.query import UNSET_VALUE\n\nCOLS = (\"log_id, bucket, idx, log_timestamp, entry_type, tbs_sha256, spki_sha256, serial, issuer_dn, issuer_cn, \"\n        \"not_before, not_after, subject_cn, sans, key_type, validation_type, parse_error, ingest_ts, raw_b64\")\ninsert = session.prepare(f\"INSERT INTO ct.entradas ({COLS}) VALUES ({', '.join(['?'] * 19)})\")\n# Enlazar None escribe una lápida de celda (13 avisos 'Read 5000 live rows and 5000 tombstone cells' al leer un bucket).\n# UNSET_VALUE no escribe nada.\nfilas = [tuple(UNSET_VALUE if v is None else v for v in valores) for valores in lote]\nexecute_concurrent_with_args(session, insert, filas, concurrency=64, raise_on_first_error=True)\n# Perfil por defecto de la sesión: ExecutionProfile(consistency_level=LOCAL_QUORUM, load_balancing_policy=TokenAwarePolicy(DCAwareRoundRobinPolicy(local_dc='dc1')))\n# Latencia medida de un bloque de 256 escrituras: p50 26-35 ms, p95 66-110 ms."
}

**Reporte completo.**

scratchpad/revision/spike-cassandra-1-nodo/ — REPORTE.md NO se escribió: el entorno rechazó la escritura ("Subagents should return findings as text, not write report files"). El reporte completo va en esta salida estructurada. La evidencia cruda está en logs/ (b-carga.jsonl, c-carga.jsonl, c-memoria-muestras.txt, c-nmt-crudo.txt, c2-nodetool-bucle.txt, b2-init-tras-healthy.txt, a2-caos-start.txt, c-init-1.txt y c-init-2.txt), scripts/, cql/ (esquema_plan.cql, esquema.cql y roles.cql), compose-a-plan.yml, compose-b-corregido.yml, compose-c-prod-memoria.yml, plan-dockerfile/ y fixed-dockerfile/.

### spike-cassandra-3-nodos

**Resumen.**

Spike del clúster de 3 nodos de la Tarea 7, corrido en Docker Desktop de la Mac (8 vCPU; MemTotal 4,109,217,792 B = 3.83 GiB, por encima del umbral de 3.5 GB, así que usé 3 nodos). La VM de Docker tiene 1 GiB de swap y THP=always. Usé cassandra:5.0.9 con el Dockerfile corregido del spike de 1 nodo (GossipingPropertyFileSnitch → dc1), MAX_HEAP_SIZE=512M y mem_limit 1g. El cliente Python (cassandra-driver 3.30.1) corrió dentro de la red de Docker, y para la prueba desde el host usé el venv del spike anterior.

NO ESCRIBÍ REPORTE.md: las instrucciones del entorno prohíben que los subagentes escriban archivos .md de reporte (le pasó lo mismo al spike de 1 nodo). Todo va en esta salida. La evidencia cruda está en .../revision/spike-cassandra-3-nodos/ (logs/, scripts/, compose.yml v2, compose-v1-semilla-por-nombre.yml).

QUÉ FUNCIONA:
- Arranque secuencial con depends_on: service_healthy y healthcheck TCP sin credenciales: 3 nodos UN en "Datacenter: dc1" en 3 min 31 s, en dos corridas.
- Keyspace ct con NTS {'dc1': 3}: nodetool status ct da 100% a cada nodo.
- Repair de system_auth: 3.0-3.8 s. Los 3 tests de roles pasan.
- Con un nodo detenido, LOCAL_QUORUM sigue escribiendo y ALL falla con Unavailable (2,560 de 2,560).
- Los hints se entregan unos 57 s después de que vuelve el nodo. El repair de ct tarda 4-5 s con datos pequeños, y el conteo con ALL cuadra (60,000 y 180,000).
- Desde la Mac, con solo 127.0.0.1:19042 publicado, cassandra-driver 3.30.1 escribe aun con la política por defecto (1,000 de 1,000), pero con avisos de pools fallidos. WhiteListRoundRobinPolicy queda limpio.
- Un reinicio simultáneo de los 3 nodos (simula reiniciar la VM) se recupera en 26 s.

LO QUE HAY QUE REPLANTEAR ANTES DE EMPEZAR (4 altas):
1) init_db en el orden del plan falla de forma intermitente con RF 3. En la corrida real dio `ALTER ROLE cassandra` → "Role cassandra doesn't exist", y falló 1 de 9 veces en la simulación. La causa: la fila del rol se escribió con RF 1 y se lee con LOCAL_QUORUM antes del repair. El spec (5.2) ya pone el repair antes; el plan cambió el orden. El arreglo es este orden: ALTER system_auth → SELECT del rol con CL ALL (read repair) → crear admin → desactivar cassandra. Quedó verificado de punta a punta sin nodetool repair.
2) La semilla por nombre y las IPs dinámicas rompen la recuperación:
   - Con cassandra-1 detenido, ningún otro nodo puede reiniciar ("The seed provider lists no seeds"), y un consumidor que solo lista cassandra-1 no conecta (UnresolvableContactPoints).
   - Al recrear un nodo, Docker le dio la IP del nodo detenido ("A node with address ... already exists").
   - Lo arreglan las IPs fijas, la semilla por IP y los 3 puntos de contacto. Verificado.
3) La compuerta de memoria no detecta OOM: `OOMKilled` vuelve a false cuando la política de reinicio levanta el contenedor (verificado), y docker stats se queda topado en el límite y no muestra el swap. Hay que usar `docker events --filter event=oom`, RestartCount y el anon del cgroup.
4) CPU: el clúster gastó 1.73 núcleos de la Mac a 1,500 escrituras/s (1,172 µs de CPU por escritura lógica). La VM tiene 2 vCPU A1, más lentas por núcleo, y la compuerta solo mide memoria. André debe decidir de antemano un plan B: 1 log o la opción C.

MEMORIA:
- Por nodo hay ~0.6-0.7 GiB fuera del heap, casi constante.
- Heap 512M con mem_limit 1g no cabe: anon+swap fue de 1.11 a 1.23 GiB, y sin swap el nodo entró en un bucle de OOM (19 kills en ~200 s, nunca quedó healthy).
- Heap 1200M con 2g y sin swap, en 1 nodo: aguantó 1,500/s durante 180 s, una ráfaga de 9,643/s y una compactación. El pico de anon fue 1,903 MiB, 145 MiB por debajo del límite.
- En 12 GB, la suma estimada de 9.0-9.2 GiB cabe. El riesgo está en el margen de cada contenedor, no en el total.

MEDIAS:
- `up --build` con la misma etiqueta de imagen en los 3 servicios falla ("already exists").
- Hay WriteTimeouts transitorios (9 de 20,000 al detener un nodo; 2 de 180,000 con los 3 arriba). El reintento los cubre, pero un test que exija 0 errores fallaría.
- Con RF=N=3, cada nodo guarda el 100% de los datos; el sharding hay que explicarlo con rangos de tokens.

BAJAS:
- `listpendinghints` no muestra los hints mientras el nodo está caído.
- El stop timeout de Docker Desktop es de 1 s y mata a Cassandra con SIGKILL: conviene `stop_grace_period: 60s`.
- El servidor pide `repair -full` al subir el RF.
- Conviene usar `up --wait`.

LIMPIEZA:
- Borré todos los contenedores, volúmenes, redes e imágenes construidas con prefijo spike-c3.
- Conservé cassandra:5.0.9, python:3.12-slim y alpine:3.20.
- No hay procesos en segundo plano. No toqué otros contenedores ni el repositorio.

**Números.**

Docker Desktop: 8 vCPU, MemTotal 4,109,217,792 B (3.83 GiB), con 3 nodos. Swap de la VM: 1 GiB. THP=always. Stop timeout por defecto: 1 s.

Arranque secuencial de 3 nodos:
- Total: 3 min 31.7 s (v1) y 3 min 31.1 s (v2).
- Por nodo: cassandra-1, 59 s; cassandra-2, 72 s; cassandra-3, 71 s (los que se unen esperan 30 s de ring delay).
- Reinicio de un nodo con datos: 17-23 s. Reinicio simultáneo de los 3: 26 s.

init_db:
- Orden del plan: falla a los 1.9 s ("Role cassandra doesn't exist"). En la simulación falló 1 de 9.
- Orden corregido: 12.2 s, sin errores. Simulación: 9 de 9.

Repair:
- system_auth: incremental 3.8 s; -full 3.0 s.
- ct: incremental 4.1 s y -full 4.0 s (~9 MB por nodo); -full 5.2 s (28.5 MB por nodo, 18 s de CPU sumando los 3).

Escrituras (cliente en la red de Docker, LOCAL_QUORUM, bloques de 256, concurrencia 64):
- 3 nodos arriba: 20,000 en 11.1 s (1,800/s) sin fallas.
- Nodo 3 detenido: 19,991 de 20,000 (9 WriteTimeout en la transición), luego 20,000 de 20,000 a 3,601/s.
- ALL: 0 de 2,560 (Unavailable).
- Conteos con ALL: 20,000, luego 60,000 (después de hints y repair).

Hints:
- 26 MB en 1 archivo en cassandra-1, con listpendinghints vacío.
- Entregados unos 57 s después de que el nodo quedó healthy.

Carga sostenida a 1,500/s durante 120 s:
- 179,998 de 180,000 (2 WriteTimeout).
- Bloque: p50 47 ms, p95 300 ms, máximo 2.08 s.
- CPU: 0.49 + 0.63 + 0.61 = 1.73 núcleos, o 1,172 µs por escritura lógica. En reposo: 0.04 núcleos por nodo.

Memoria con heap 512M y mem_limit 1g:
- docker stats: 973-1,024 MiB (topado).
- anon 957-1,011 MiB más swap 116-226 MiB: anon+swap de 1,110 a 1,230 MiB.
- NMT: 978 MB comprometidos (heap 512, Other 227, GC 68, Thread 52, Metaspace 51, Code 29).
- Sin swap: 19 OOM-kills en ~200 s.

Memoria con heap 1200M y mem_limit 2g, sin swap (1 nodo):
- anon en reposo: 1,799 MiB; pico: 1,903 MiB; memory.events max 2,616; 0 OOM.
- 1,500/s durante 180 s sin fallas (p95 90 ms); ráfaga de 9,643/s.

Desde el host (Mac):
- Política por defecto: 1,000 de 1,000 (pools fallidos a 172.25.0.3 y .4:9042; shutdown 4.5 s).
- Whitelist: 1,000 de 1,000 (shutdown 0.0 s).

Presupuesto de 12 GB (extrapolado): 3 × 1.86 + Neo4j ≤2.5 + consumidores ~0.3 + SO ~0.65 ≈ 9.0-9.2 GiB de ~11.6 GiB. Margen por contenedor de Cassandra: ~145 MiB.

**Fragmentos probados.**

{
 "nombre": "compose.yml v2 (el que funcionó; heap y límites reducidos para la Mac: en producción van 1200M y 2g)",
 "contenido": "name: spike-c3\n\nx-cassandra: &cassandra\n  image: spike-c3-cassandra:5.0.9\n  pull_policy: never            # la imagen la construye cassandra-1; evita el 'pull access denied' de los otros dos\n  mem_limit: 1g\n  environment: &cass-env\n    CASSANDRA_SEEDS: \"10.77.0.11\"   # semilla por IP: no depende del DNS de Docker\n    MAX_HEAP_SIZE: 512M\n  healthcheck:\n    # Sin credenciales: el puerto CQL abre solo cuando el nodo termino de unirse al anillo\n    test: [\"CMD-SHELL\", \"bash -c '</dev/tcp/127.0.0.1/9042' || exit 1\"]\n    interval: 15s\n    timeout: 5s\n    retries: 4\n    start_period: 300s\n    start_interval: 3s\n  restart: unless-stopped\n\nservices:\n  cassandra-1:\n    <<: *cassandra\n    build: ./cassandra            # solo aqui: con build en los 3 y la misma etiqueta, `up --build` falla ('already exists')\n    pull_policy: build\n    container_name: spike-c3-cassandra-1\n    hostname: cassandra-1\n    ports:\n      - \"127.0.0.1:19042:9042\"\n    networks:\n      ct: {ipv4_address: 10.77.0.11}\n    volumes:\n      - datos1:/var/lib/cassandra\n  cassandra-2:\n    <<: *cassandra\n    container_name: spike-c3-cassandra-2\n    hostname: cassandra-2\n    environment:\n      <<: *cass-env\n      JVM_EXTRA_OPTS: \"-XX:NativeMemoryTracking=summary\"   # solo para medir el desglose de memoria\n    networks:\n      ct: {ipv4_address: 10.77.0.12}\n    volumes:\n      - datos2:/var/lib/cassandra\n    depends_on:\n      cassandra-1: {condition: service_healthy}\n  cassandra-3:\n    <<: *cassandra\n    container_name: spike-c3-cassandra-3\n    hostname: cassandra-3\n    networks:\n      ct: {ipv4_address: 10.77.0.13}\n    volumes:\n      - datos3:/var/lib/cassandra\n    depends_on:\n      cassandra-2: {condition: service_healthy}\n  cliente:\n    build: ./cliente\n    image: spike-c3-cliente:latest\n    container_name: spike-c3-cliente\n    profiles: [\"cliente\"]\n    entrypoint: [\"sleep\", \"infinity\"]\n    mem_limit: 512m\n    networks:\n      ct: {ipv4_address: 10.77.0.50}\n    volumes:\n      - ./scripts:/scripts:ro\n      - ./cql:/cql:ro\n\nnetworks:\n  ct:\n    ipam:\n      config:\n        - subnet: 10.77.0.0/24\n\nvolumes:\n  datos1:\n  datos2:\n  datos3:"
}

{
 "nombre": "cassandra/Dockerfile usado (el corregido del spike de 1 nodo; da Datacenter dc1)",
 "contenido": "FROM cassandra:5.0.9\nRUN set -eux; \\\n    y=/etc/cassandra/cassandra.yaml; \\\n    sed -i -E \\\n      -e 's/^authenticator:.*/authenticator: PasswordAuthenticator/' \\\n      -e 's/^authorizer:.*/authorizer: CassandraAuthorizer/' \\\n      -e 's/^#?[[:space:]]*concurrent_compactors:.*/concurrent_compactors: 1/' \\\n      -e 's/^endpoint_snitch:.*/endpoint_snitch: GossipingPropertyFileSnitch/' \\\n      \"$y\"; \\\n    grep -qx 'authenticator: PasswordAuthenticator' \"$y\"; \\\n    grep -qx 'authorizer: CassandraAuthorizer' \"$y\"; \\\n    grep -qx 'role_manager: CassandraRoleManager' \"$y\"; \\\n    grep -qx 'concurrent_compactors: 1' \"$y\"; \\\n    grep -qx 'endpoint_snitch: GossipingPropertyFileSnitch' \"$y\"; \\\n    grep -qx 'dc=dc1' /etc/cassandra/cassandra-rackdc.properties"
}

{
 "nombre": "Agregados a producción verificados por separado (no estaban en el compose v2)",
 "contenido": "  # en x-cassandra:\n  stop_grace_period: 60s   # verificado: docker stop -t 60 -> 'Cassandra shutdown complete' en 4.98 s, exit 143.\n                           # Sin esto, en la Mac (StopTimeout=1) es SIGKILL, exit 137.\n  memswap_limit: 2g        # igual a mem_limit: sin swap, como la VM. Verificado con --memory-swap igual a --memory:\n                           # 1200M/2g aguanta (pico de anon 1,903 MiB); 512M/1g entra en bucle de OOM."
}

{
 "nombre": "Orden de init_db que funciona con RF 3 (verificado sin nodetool repair)",
 "contenido": "c0, s0 = conectar(\"cassandra\", \"cassandra\", hosts, plazo=120)   # con reintentos: el rol aparece ~10 s después de abrir el puerto\ns0.execute(\"ALTER KEYSPACE system_auth WITH replication = {'class': 'NetworkTopologyStrategy', 'dc1': 3}\")\n# El rol 'cassandra' se escribió con RF 1 (una sola réplica). Una lectura con CL ALL hace read repair\n# bloqueante y lo copia a las 3 réplicas; si no, ALTER ROLE puede responder \"Role cassandra doesn't exist\".\ns0.execute(SimpleStatement(\"SELECT role FROM system_auth.roles WHERE role = 'cassandra'\",\n                           consistency_level=ConsistencyLevel.ALL))\ns0.execute(\"CREATE ROLE IF NOT EXISTS admin_huella WITH SUPERUSER = true AND LOGIN = true AND PASSWORD = %(CASS_ADMIN_PASS)s\", PASS)\nc0.shutdown()\nc, s = conectar(\"admin_huella\", PASS[\"CASS_ADMIN_PASS\"], hosts, plazo=30)\ns.execute(\"ALTER ROLE cassandra WITH SUPERUSER = false AND LOGIN = false\")\ns.execute(\"CREATE KEYSPACE IF NOT EXISTS ct WITH replication = {'class': 'NetworkTopologyStrategy', 'dc1': 3}\")\n# ... esquema.cql y roles.cql; al final: nodetool repair -full system_auth (lo pide el aviso del servidor)"
}

{
 "nombre": "Cliente desde el host o por túnel SSH (init_db, pytest, consultas ad hoc)",
 "contenido": "from cassandra.policies import WhiteListRoundRobinPolicy\nperfil = ExecutionProfile(load_balancing_policy=WhiteListRoundRobinPolicy([\"127.0.0.1\"]),\n                          consistency_level=ConsistencyLevel.LOCAL_QUORUM)\ncluster = Cluster([\"127.0.0.1\"], port=9042, protocol_version=5,\n                  auth_provider=PlainTextAuthProvider(usuario, password),\n                  execution_profiles={EXEC_PROFILE_DEFAULT: perfil})\n# Verificado: 1,000 de 1,000 escrituras LOCAL_QUORUM, sin pools fallidos, shutdown 0.0 s.\n# Sin la whitelist también escribe, pero con 'Failed to create connection pool' y shutdown de 4.5 s."
}

{
 "nombre": "Consumidor dentro de la red de Docker: los 3 puntos de contacto",
 "contenido": "cluster = Cluster([\"cassandra-1\", \"cassandra-2\", \"cassandra-3\"], port=9042, protocol_version=5,\n                  auth_provider=PlainTextAuthProvider(\"ingestor\", pw),\n                  execution_profiles={EXEC_PROFILE_DEFAULT: ExecutionProfile(\n                      load_balancing_policy=TokenAwarePolicy(DCAwareRoundRobinPolicy(local_dc=\"dc1\")),\n                      consistency_level=ConsistencyLevel.LOCAL_QUORUM)})\n# Verificado: con cassandra-1 detenido conecta y escribe (2,560 de 2,560 y 5,120 de 5,120).\n# Con Cluster([\"cassandra-1\"]) da cassandra.UnresolvableContactPoints: {}"
}

{
 "nombre": "Compuerta de memoria: cómo detectar OOM de verdad",
 "contenido": "INICIO=$(date -u +%Y-%m-%dT%H:%M:%SZ)\n# ... 60 min de ingesta con Neo4j prendido ...\ndocker events --since \"$INICIO\" --until \"$(date -u +%Y-%m-%dT%H:%M:%SZ)\" --filter event=oom --format '{{.Time}} {{.Actor.Attributes.name}}'   # debe salir vacío\ndocker inspect -f '{{.Name}} RestartCount={{.RestartCount}} StartedAt={{.State.StartedAt}}' $(docker compose -f infra/compose.yml ps -q)   # sin reinicios\n# Por minuto y por nodo, el anon real del cgroup (docker stats se queda topado en el límite):\ndocker exec <nodo> awk '/^anon /{print $2/1048576}' /sys/fs/cgroup/memory.stat\n# OOMKilled no sirve: vuelve a false cuando la política de reinicio levanta el contenedor (verificado)."
}

**Reporte completo.**

NO ESCRITO: las instrucciones del entorno prohíben que los subagentes escriban archivos .md de reporte, igual que en el spike de 1 nodo. El contenido completo va en esta salida. La evidencia cruda está en scratchpad/revision/spike-cassandra-3-nodos/ (logs/, scripts/, compose.yml v2, compose-v1-semilla-por-nombre.yml, compose.semillas.yml, cassandra/Dockerfile, cliente/Dockerfile, cql/).

### spike-neo4j-gds

**Resumen.**

Probé las 6 preguntas en Docker de la Mac (arm64, VM de Docker de 3.83 GiB). No hay hallazgos críticos: hay 5 de severidad media y 6 baja. No hace falta replantear el diseño, porque GDS y el modo solo lectura funcionan en Community; sí hay que corregir el Step 5, los parámetros de memoria y documentar el ciclo.

1. **Tag.** Hay que usar `neo4j:5.26.33-community` (digest `sha256:577eb43120e8...`, arm64/v8, publicado el 12-nov-2026). `5.26-community` es un tag flotante que hoy apunta a 5.26.33. La versión de GDS se elige por el patch exacto de Neo4j, y 5.26.21 no tiene entrada en el índice de GDS.
2. **GDS en arm64.** Con `NEO4J_PLUGINS='["graph-data-science"]'` se descarga GDS 2.13.15 y `RETURN gds.version()` devuelve `"2.13.15"`. El heap `1.5G` se acepta (la JVM recibe `-Xmx1572864k`).
   - La imagen Community no trae GDS: lo descarga (65 MB) cada vez que se crea el contenedor, y si la descarga falla, Neo4j arranca sin GDS y sin avisar.
   - Para fijarlo, un Dockerfile con `ADD --checksum` funciona (probado con build y run).
3. **`verificar_gds.cypher`.** El Cypher exacto devuelve 2 componentes, es idempotente y sale con exit 1 si el conteo falla. Hay una variante sin escrituras para usarla en solo lectura.
4. **Solo lectura.** `server.databases.read_only=neo4j` funciona en Community.
   - Las escrituras fallan con el mensaje "No write operations are allowed on this database. The database is in read-only mode on this Neo4j instance."
   - Funcionan `gds.graph.project`, `gds.wcc.stream`, `gds.wcc.mutate` y `gds.wcc.stats`; falla `gds.wcc.write`.
   - No se puede salir del modo desde Cypher: `ALTER DATABASE` no está soportado y `dbms.setConfigValue` no existe.
   - `dbms.databases.default_to_read_only` solo existe como alias obsoleto (con WARN) de `server.databases.default_to_read_only`.
   - Trampas: un volumen nuevo arrancado en solo lectura deja la base `offline`, y el healthcheck HTTP no lo detecta. Neo4j tarda ~10.5 s en apagarse y Compose lo mata a los 10 s. `db.checkpoint()` no existe en Community.
   - El ciclo carga → solo lectura → apagado → reparación quedó probado de punta a punta con el compose recomendado.
5. **Usuarios y roles.** `CREATE ROLE`, `GRANT`, `DENY` y `SHOW PRIVILEGES` dan "Unsupported administration command". `CREATE USER` sí existe, pero el segundo usuario pudo cambiar la contraseña del admin `neo4j`: no hay separación de privilegios.
6. **Memoria y tiempo (50,000 nodos y 100,000 relaciones).** La carga tardó 5.8 s, el WCC 9-66 ms y la proyección 43-879 ms.
   - Con la configuración literal del plan (heap 1.5G sin Xms, pagecache 512M, límite 2.5g), el contenedor reposa en ~1.0 GiB pero llega al límite de 2.5 GiB con una consulta legítima: memoria anónima de 2391-2503 MiB y 129 MiB de swap.
   - Con heap 1g (initial = max), el pico baja a ~2.0 GiB.
   - "Neo4j con 1 GB" en la Mac muere por OOM al arrancar; el mínimo que funcionó es 1.5g.

Limpieza: borré todo lo que creé en Docker; solo queda la imagen descargada `neo4j:5.26.33-community`.

`REPORTE.md` no se escribió: el harness rechazó la escritura ("Subagents should return findings as text, not write report files"). El reporte completo va en esta salida. La evidencia cruda (compose, Cypher, salidas, muestras de memoria y el entrypoint extraído) está en `scratchpad/revision/spike-neo4j-gds/`.

**Números.**

**Entorno.** Docker Desktop 29.1.3 en aarch64, con 8 CPU y 3.83 GiB en la VM de Docker (4,109,217,792 B).

**Imagen.** `neo4j:5.26.33-community`: 336 MB, arm64/v8, pull de 22 s, Java 21.0.13.

**GDS 2.13.15.** Jar de 65,771,848 B, sha256 `30e5e573425e6884bb84b34222add22bda3b3ff5f821778619e21a5d24dbb3f4`. El índice de GDS asigna 5.26.33 → 2.13.15 y 5.26.32 → 2.13.14; 5.26.21 no tiene entrada. Community limita `concurrency` a 4.

**Arranque y apagado.**
- Con `NEO4J_PLUGINS`: ~18 s hasta "Started."; con `--wait` queda healthy en 22-30 s.
- Recreación al pasar a solo lectura: 28-43 s, incluidos ~11 s de apagado limpio.
- Imagen con el jar fijado: 14-17 s.
- Apagado limpio de Neo4j: 10.37-10.46 s (el default de Compose es 10 s).

**Carga.** 50,000 nodos y 100,000 relaciones en 5.8 s.

**WCC con GDS.**
- Proyección: 43-95 ms en caliente; 492-879 ms en frío.
- Cómputo: 9-15 ms en caliente; 66 ms en frío; 20-242 ms con heap de 512m.
- Resultado: 2,051 componentes, el mayor de 50 nodos.
- Grafo en memoria: 8,187 KiB. Estimación del WCC: 390 KiB.
- Reloj por script de 8 sentencias (casi todo es el arranque de cypher-shell): 1.4-3.2 s.

**Memoria** (docker stats / memoria anónima máxima, en MiB):

| Configuración | Momento | docker stats | Anónima máx. | Notas |
|---|---|---|---|---|
| Literal (heap máx 1.5G sin Xms, PC 512M, límite 2.5g) | Reposo | 1000-1013 | 989 | |
| Literal | Carga | 1915 | 1886 | |
| Literal | WCC | 1825 | 1792 | |
| Literal, con swap | Estrés | 2560 (= límite) | 2503 | Swap de 129 MiB |
| Literal, sin swap | Estrés | 2433 | 2391 | `memory.current` 2560; heap comprometido 1536; no-heap 405; sin OOM-kill |
| Recomendada (heap 1g = Xms, PC 512m, sin swap) | Reposo | 1688-1730 | 1711 | |
| Recomendada | WCC | 1985 | 1962 | |
| Recomendada | Estrés | 1993 | 1971 | |
| Recomendada, solo lectura | Reposo | 1706 | — | |
| Recomendada, solo lectura | WCC | 2026 | 2008 | |
| Mac, límite 1g | Arranque | — | — | OOMKilled, exit 137 |
| Mac, límite 1.5g (heap 512m, PC 128m) | Reposo | 1172 | — | |
| Mac, límite 1.5g | Máximo | 1462 | 1381 | |

**Guarda de transacciones** (`dbms.memory.transaction.total.max`): 1.05 GiB con heap 1.5G, 716.8 MiB con 1g y 358.4 MiB con 512m.

**Recomendación oficial** (`neo4j-admin server memory-recommendation --docker`): para 2.5g, heap 896m y pagecache 512m; para 3g, heap 1300m.

**Disco.** Store de 9.1 MB; log de transacciones de 258 MB (preasignado).

**Fragmentos probados.**

{
 "nombre": "Servicio neo4j para infra/compose.yml (probado: carga, solo lectura, healthcheck y --wait)",
 "contenido": "services:\n  neo4j:\n    image: neo4j:5.26.33-community\n    profiles: [\"analisis\"]\n    mem_limit: 2.5g\n    memswap_limit: 2.5g              # sin swap: igual que la VM, el OOM se ve y no se esconde\n    ports:\n      - \"127.0.0.1:7474:7474\"\n      - \"127.0.0.1:7687:7687\"\n    environment:\n      NEO4J_AUTH: neo4j/${NEO4J_PASS:?falta NEO4J_PASS en .env}\n      NEO4J_PLUGINS: '[\"graph-data-science\"]'\n      NEO4J_server_memory_heap_initial__size: 1g\n      NEO4J_server_memory_heap_max__size: 1g\n      NEO4J_server_memory_pagecache_size: 512m\n      NEO4J_server_jvm_additional: -XX:+ExitOnOutOfMemoryError\n      NEO4J_dbms_usage__report_enabled: \"false\"\n      # Vacio = escritura (el entrypoint ignora variables vacias); sin definir = solo lectura.\n      NEO4J_server_databases_read__only: ${NEO4J_SOLO_LECTURA-neo4j}\n    volumes:\n      - neo4j-data:/data\n    stop_grace_period: 2m            # Neo4j tarda ~10.5 s en apagarse; el default de Compose (10 s) lo mata\n    healthcheck:                     # sano = la base neo4j responde (no basta con que el puerto 7474 conteste)\n      test:\n        - CMD-SHELL\n        - >-\n          wget -qO- --auth-no-challenge --http-user=neo4j\n          --http-password=\"$${NEO4J_AUTH#neo4j/}\"\n          --header='Content-Type: application/json'\n          --post-data='{\"statements\":[{\"statement\":\"RETURN 1\"}]}'\n          http://localhost:7474/db/neo4j/tx/commit | grep -q '\"errors\":\\[\\]'\n      interval: 5s\n      timeout: 5s\n      retries: 30\n      start_period: 30s\nvolumes:\n  neo4j-data:\n\n# No definir NEO4J_SOLO_LECTURA en .env: si se define vacía, el modo por defecto pasaría a escritura.\n# NEO4J_PASS: mínimo 8 caracteres (con 7 el contenedor sale con código 70).\n# Si se escribe en forma de lista: - NEO4J_PLUGINS=[\"graph-data-science\"] (sin comillas simples)."
}

{
 "nombre": "infra/neo4j/Dockerfile con GDS fijado (sin descarga al arrancar; probado con docker build y docker run)",
 "contenido": "# infra/neo4j/Dockerfile: Neo4j 5.26 Community con GDS fijado (sin descarga al arrancar)\nFROM neo4j:5.26.33-community\nADD --checksum=sha256:30e5e573425e6884bb84b34222add22bda3b3ff5f821778619e21a5d24dbb3f4 --chmod=644 \\\n    https://graphdatascience.ninja/neo4j-graph-data-science-2.13.15.jar \\\n    /var/lib/neo4j/plugins/neo4j-graph-data-science-2.13.15.jar\nENV NEO4J_dbms_security_procedures_unrestricted=gds.*\n\n# En el compose: cambiar 'image: neo4j:5.26.33-community' por 'build: ./neo4j' y quitar NEO4J_PLUGINS.\n# --chmod=644 es necesario: ADD desde URL deja el archivo en 600 con dueño root y Neo4j corre como el usuario neo4j.\n# La combinación build: dentro de Compose no se corrió; sí docker build (19 s) y docker run (Started en 14-17 s, gds.version() = \"2.13.15\")."
}

{
 "nombre": "infra/neo4j/verificar_gds.cypher (requiere modo escritura; idempotente; exit 1 si no hay 2 componentes)",
 "contenido": "// infra/neo4j/verificar_gds.cypher\n// Verifica que GDS carga y que WCC separa 5 nodos en 2 componentes.\n// Requiere la base en modo ESCRITURA (crea y borra 5 nodos :VerifGDS).\n// Idempotente: limpia antes y despues. Si no salen 2 componentes, la ultima\n// consulta lanza \"/ by zero\" y cypher-shell sale con codigo distinto de 0.\n\nRETURN gds.version() AS gds_version;\n\nMATCH (n:VerifGDS) DETACH DELETE n;\n\nCALL gds.graph.drop('verif_gds', false) YIELD graphName\nRETURN graphName AS proyeccion_previa_borrada;\n\nCREATE (a:VerifGDS {id: 1}), (b:VerifGDS {id: 2}), (c:VerifGDS {id: 3}),\n       (d:VerifGDS {id: 4}), (e:VerifGDS {id: 5}),\n       (a)-[:VERIF_LIGA]->(b), (b)-[:VERIF_LIGA]->(c),\n       (d)-[:VERIF_LIGA]->(e);\n\nCALL gds.graph.project('verif_gds', 'VerifGDS', {VERIF_LIGA: {orientation: 'UNDIRECTED'}})\nYIELD graphName, nodeCount, relationshipCount\nRETURN graphName, nodeCount, relationshipCount;\n\nCALL gds.wcc.stream('verif_gds') YIELD nodeId, componentId\nRETURN gds.util.asNode(nodeId).id AS id, componentId\nORDER BY id;\n\nCALL gds.wcc.stream('verif_gds') YIELD componentId\nWITH count(DISTINCT componentId) AS componentes\nRETURN componentes,\n       CASE WHEN componentes = 2 THEN 'OK' ELSE toString(1 / 0) END AS resultado;\n\nCALL gds.graph.drop('verif_gds') YIELD graphName\nRETURN graphName AS proyeccion_borrada;\n\nMATCH (n:VerifGDS) DETACH DELETE n;\n\n// Salida real: \"verif_gds\", 5, 6 | ids 1, 2 y 3 -> componentId 0; ids 4 y 5 -> 3 | 2, \"OK\" | exit 0"
}

{
 "nombre": "verificar_gds_solo_lectura.cypher (no escribe; funciona con la base en solo lectura)",
 "contenido": "// Variante que NO escribe en la base: sirve con la base en solo lectura.\n// Proyecta 5 nodos (ids 1..5) en 2 grupos (1-2-3 y 4-5) desde literales.\nRETURN gds.version() AS gds_version;\n\nCALL gds.graph.drop('verif_gds_ro', false) YIELD graphName\nRETURN graphName AS proyeccion_previa_borrada;\n\nUNWIND [[1, 2], [2, 3], [4, 5]] AS arista\nWITH gds.graph.project('verif_gds_ro', arista[0], arista[1], {},\n                       {undirectedRelationshipTypes: ['*']}) AS g\nRETURN g.graphName AS graphName, g.nodeCount AS nodeCount,\n       g.relationshipCount AS relationshipCount;\n\nCALL gds.wcc.stream('verif_gds_ro') YIELD componentId\nWITH count(DISTINCT componentId) AS componentes\nRETURN componentes,\n       CASE WHEN componentes = 2 THEN 'OK' ELSE toString(1 / 0) END AS resultado;\n\nCALL gds.graph.drop('verif_gds_ro') YIELD graphName\nRETURN graphName AS proyeccion_borrada;\n\n// Salida real en solo lectura: \"verif_gds_ro\", 5, 6 | 2, \"OK\" | exit 0"
}

{
 "nombre": "Comandos del ciclo carga → solo lectura → apagado → reparación (probados)",
 "contenido": "# 0) El PRIMER arranque de un volumen nuevo SIEMPRE va en escritura (en solo lectura la base queda offline).\n# 1) Carga (escritura)\nNEO4J_SOLO_LECTURA= docker compose -f infra/compose.yml --profile analisis up -d --wait neo4j\ndocker compose -f infra/compose.yml --profile analisis exec -T neo4j \\\n  cypher-shell -u neo4j -p \"$NEO4J_PASS\" --format plain < infra/neo4j/verificar_gds.cypher   # exit 0 = OK\n#    ... aquí corre el loader del Plan 3 ...\n# 2) Análisis (solo lectura): Compose detecta el cambio de variable, apaga limpio (stop_grace_period 2m) y recrea; /data se conserva\ndocker compose -f infra/compose.yml --profile analisis up -d --wait neo4j\ndocker compose -f infra/compose.yml --profile analisis exec -T neo4j \\\n  cypher-shell -u neo4j -p \"$NEO4J_PASS\" -d system \"SHOW DATABASE neo4j YIELD access, currentStatus\"   # \"read-only\", \"online\"\n#    Proyectar de nuevo en cada sesión (el catálogo de GDS se pierde al reiniciar) y usar stream/mutate/stats, nunca write.\n# 3) Apagar (limpio, ~11 s)\ndocker compose -f infra/compose.yml --profile analisis stop neo4j\n# 4) Reparación: si 'up --wait' sale con 'container ... is unhealthy' y SHOW DATABASE dice offline,\n#    repetir el paso 1, luego el paso 3 (stop limpio) y luego el paso 2."
}

{
 "nombre": "Variante para la Mac (override de compose.dev.yml), probada",
 "contenido": "services:\n  neo4j:\n    mem_limit: 1.5g\n    memswap_limit: 1.5g\n    environment:\n      NEO4J_server_memory_heap_initial__size: 512m\n      NEO4J_server_memory_heap_max__size: 512m\n      NEO4J_server_memory_pagecache_size: 128m\n# Resultado: healthy en 30 s; reposo 1.145 GiB; WCC más estrés con pico de 1462 MiB en docker stats (1381 MiB de memoria anónima); sin OOM.\n# Con mem_limit 1g: OOMKilled=true, exit 137, durante el arranque."
}

{
 "nombre": "Carga sintética y WCC de 50k nodos (útil para la compuerta de memoria del Step 6)",
 "contenido": "// carga_sintetica.cypher: 50,000 nodos :Dom en 1,000 bloques de 50; 100,000 aristas dentro de cada bloque (5.8 s)\nCREATE CONSTRAINT dom_id IF NOT EXISTS FOR (d:Dom) REQUIRE d.id IS UNIQUE;\nUNWIND range(0, 49999) AS i CREATE (:Dom {id: i, bloque: i / 50});\nUNWIND range(1, 100000) AS j\nCALL (j) {\n  WITH toInteger(rand() * 1000) AS bloque\n  MATCH (a:Dom {id: bloque * 50 + toInteger(rand() * 50)})\n  MATCH (b:Dom {id: bloque * 50 + toInteger(rand() * 50)})\n  CREATE (a)-[:COMPARTE]->(b)\n} IN TRANSACTIONS OF 10000 ROWS;\n\n// wcc_50k.cypher (funciona en escritura y en solo lectura)\nCALL gds.graph.drop('dom', false) YIELD graphName RETURN graphName AS previa;\nCALL gds.graph.project('dom', 'Dom', {COMPARTE: {orientation: 'UNDIRECTED'}})\nYIELD nodeCount, relationshipCount, projectMillis RETURN nodeCount, relationshipCount, projectMillis;\nCALL gds.wcc.stats('dom') YIELD componentCount, componentDistribution, preProcessingMillis, computeMillis\nRETURN componentCount, componentDistribution.max AS mayor, componentDistribution.p50 AS mediana, preProcessingMillis, computeMillis;\nCALL gds.wcc.mutate('dom', {mutateProperty: 'campana'}) YIELD componentCount, nodePropertiesWritten, computeMillis, mutateMillis\nRETURN componentCount, nodePropertiesWritten, computeMillis, mutateMillis;\nCALL gds.graph.list('dom') YIELD memoryUsage, sizeInBytes RETURN memoryUsage, sizeInBytes;\n// Resultado: 50000, 200000, 43-95 ms | 2051 componentes, mayor 50, cómputo 9-15 ms en caliente | 8187 KiB"
}

{
 "nombre": "Pruebas de control de accesos en Community (Cypher y resultado)",
 "contenido": "// como neo4j, en la base system\nCREATE ROLE analista_rol;                      // Unsupported administration command\nGRANT ROLE reader TO analista;                 // Unsupported administration command\nDENY WRITE ON GRAPH neo4j TO analista;         // Unsupported administration command\nCREATE USER analista SET PASSWORD '<contraseña-de-prueba>' CHANGE NOT REQUIRED;   // OK (también con neo4j en solo lectura)\nALTER DATABASE neo4j SET ACCESS READ WRITE;    // Unsupported administration command\nCALL dbms.setConfigValue('server.databases.read_only', '');   // There is no procedure with the name dbms.setConfigValue\n// como analista\nCREATE (n:Prueba) RETURN n;                    // No write operations are allowed... (base en solo lectura)\nALTER USER neo4j SET PASSWORD '<contraseña-de-prueba>' CHANGE NOT REQUIRED;   // OK: el segundo usuario deja fuera al admin"
}

**Reporte completo.**

scratchpad/revision/spike-neo4j-gds/ (es la carpeta de evidencia; REPORTE.md NO se escribió porque el harness bloquea los archivos de reporte en subagentes, y su contenido completo va en esta salida estructurada)

### spike-parser-datos

**Resumen.**

REPORTE.md no se escribió: el entorno bloquea que un subagente escriba archivos de reporte. El reporte completo va en esta salida; los scripts, las salidas crudas y los fragmentos probados están en scratchpad/revision/spike-parser-datos/ (carpetas scripts/, out/ y snippets/).

**Conclusión.** Los supuestos de formato del parser se sostienen con datos reales. Antes de ejecutar el Plan 1 hay que corregir siete cosas:
1. **H1.** El test espera 143 x509 en el tile 3214213 y en realidad tiene **158 x509 y 98 precert**.
2. **H2 (el problema de fondo).** Con la PSL privada, `dominio_registrado` devuelve `''` para los SANs que son exactamente un sufijo privado de la PSL; pasa en ~1 de cada 22,900 certificados, del orden de minutos. Cassandra 5.0.9 rechaza una clave de partición vacía ("Key may not be empty"), y `por_dominio` tiene clave de una sola columna. Como `write_block` y `run_forever` reintentan toda excepción sin mover el checkpoint, el worker se atoraría para siempre en ese bloque.
3. **H3.** El presupuesto de disco del spec (~45 GB) cuenta solo `entries`. Con las 3 tablas con TTL son 101–107 GB con RF3 antes de comprimir, 118–125 GB con la retención efectiva de 28 h y ~70–86 GB con LZ4.
4. **H4 (decide André).** `certificates` deduplica poco (16–22 %) y ocupa ~40 % del disco. Además `primer_*`, con upsert, en realidad guarda el último avistamiento.
5. **H5.** `visto_en` debe ser determinista (por ejemplo `log_timestamp`); si no, reprocesar un bloque duplica filas.
6. **H6.** La llamada a tldextract de la Tarea 4 lanza `ValueError` tal como está escrita.
7. **Detalles menores:** el valor esperado de punycode en el test es `xn--st-devolucion-3db.mx`; el OID de IV debe mapear a "IV", no a OV; y la tasa de Elephant en la Tarea 8 hay que calcularla con el timestamp del STH.

Sobre las severidades: H1 y H6 son críticas solo por la definición literal (el paso falla tal como está escrito) y se arreglan en una línea. H2 es la crítica de fondo.

**Punto 1. Tile 3214213.**
- Tiene 256 entradas y los índices van de 822,838,528 a 822,838,783 (3214213*256 a +255). La extensión `leaf_index` coincide en las 256.
- Son **158 x509 y 98 precert**. El script del agente previo, sobre el mismo archivo, imprime "types 98 precerts". El tile es inmutable: 376,879 B y ETag bc6c75e0d0519707da95224daf6cc066.
- Los otros 5 tests de la Tarea 1 pasarían: la entrada [0] es un x509 con SCT y el primer x509 trae lista de SCT.
- Ética: el fixture no tiene ningún dominio .mx ni tokens de marca en sus 528 SANs.

**Punto 2. Layouts.**
- **Tiled:** TimestampedEntry, luego CTExtensions (siempre 8 B: 00 00 05 + uint40 `leaf_index`), luego `pre_certificate` (solo en precert, **después** de las extensiones) y al final las huellas de la cadena.
  - Se consumen al byte exacto 119 tiles (30,464 entradas).
  - El TBS de la hoja es igual al TBS del `pre_certificate` sin poison en 9,612 de 9,612.
  - `issuer_key_hash` es igual a `sha256(SPKI del emisor)` en 98 de 98.
  - Los tiles se sirven sin gzip (identity).
- **RFC 6962 (Elephant):** `leaf_input` es `version=0`, `leaf_type=0`, ts, `entry_type`, cuerpo y extensiones (siempre de longitud 0). `extra_data` es la cadena (x509), o u24 + `pre_certificate` + cadena (precert). Las 18,944 entradas se consumen exacto.
- **get-entries:** corta en múltiplos de 256 ([+10,+300] devuelve 246; [+300,+1000] devuelve 212). Tarda ~0.07 s por bloque y va con gzip (0.54 MB en el cable, 1.58 MB de JSON). **Sirve entradas más allá del `tree_size` del STH**; el plan recorta a `tree_size`, que es lo correcto.
- El STH de Elephant se actualiza cada ~125 s y va unos 2 min atrás de ParcelYard.

**Punto 3. `tbs_sha256` y duplicados.**
- Los 27,331 x509 traen lista de SCT: `tbs_precertificate_bytes` siempre funcionó y es igual a quitar la extensión SCT con un parser DER propio (25,313 de 25,313). El *fallback* nunca se usó.
- En un precert, `cryptography` NO quita la extensión poison (`ValueError: Could not find pre-certificate SCT list extension`), así que hay que usar el TBS de la hoja, como dice el plan.
- Hay **2,638 pares precert/final con el mismo hash**, y en el 100 % coinciden serial, issuer, SANs, SPKI y not_after. Agrupar por `(issuer, serial)` da los mismos 33,457 grupos que agrupar por tbs.
- **Ventana alineada:** núcleo de 15.6 s con 7,188 eventos, buscando repeticiones hasta 30 s atrás en ambos logs.
  - El 15.96 % de los eventos repite un tbs ya visto.
  - Por log y tipo: Elephant precert 6.2 %, Elephant x509 22.6 %, ParcelYard precert 8.4 %, ParcelYard x509 21.5 %.
  - Dentro de cada log por separado: ParcelYard 0.8 % (el mismo x509 enviado dos veces con otra cadena, casi todo Let's Encrypt) y Elephant 2.1 % (pares precert/final).
- **La cola, vista con los SCT embebidos:** si precert y final están en el mismo log, la mediana entre ambos es 193 s y el 12 % pasa de 1 h; el 93.6–94.8 % cae dentro de 24 h.
- **Extrapolado a 24 h, la duplicación es ~22 %**, así que `certificates` tiene de 0.78 a 0.84 filas por evento.

**Punto 4. SANs y dominios.**
- **SANs por certificado:** media 1.90, mediana 1, p95 8, p99 8, máximo 100. El 54 % tiene 1 y el 37 % tiene 2.
- **Dominios registrados distintos por certificado** (PSL con privados): media 1.03, mediana 1, p95 1, p99 2, máximo 60.
- **Comodines:** 35.6 % de los SANs, presentes en el 49.9 % de los certificados.
- **IP, rfc822Name, emailAddress, givenName/surname: 0. No hay correos.**
- 231 SANs `xn--`, 13 con mayúsculas y 0 con punto final. Ninguno falla con IDNA2008.
- **`por_dominio`:** 1.0298 filas por evento. El dominio más frecuente (una plataforma) concentra el 9.9 % de las filas.
- El 45 % de los certificados tiene varios FQDN bajo un mismo dominio, así que la columna `fqdn` es ambigua.

**Punto 5. `validation_type` y `key_type`.**
- **validation_type:** DV 99.53 %, OV 0.47 %; EV, IV y desconocido, 0.
- **key_type:** ec 71.5 % (P-256), rsa 28.5 % (mayoría de 2048).
- Vigencia: mediana 90 días, máximo 200. Todo vence en 2027h1.

**Punto 6. Tamaño de fila.** Estimado con un modelo del formato `nb` de Cassandra y LZ4 real en trozos de 16 KiB:

| Tabla | hex + `list<text>` (plan) | blob + frozen |
|---|---|---|
| `entries` (sin comprimir / LZ4) | 416 / 268 B | 309 / 169 B |
| `certificates` | 397 / 300 B | 274 / 185 B |
| `por_dominio` | 176 / 118 B (hex) | 144 / 89 B (blob) |

Los hashes ocupan 64 B en hex o 32 en blob, el serial 32.8 o 16.9, y los SANs 60.6 B de texto en promedio.

**Punto 7. CPU, en la Mac M2.**
- `to_event` completo: 51 µs.
- Dominios: 7.8 µs por certificado.
- Contenedor: 3.5 µs por entrada en el tile; 25.3 µs de JSON/base64 más 7.4 de gunzip en RFC 6962.
- **Total: 62 µs por entrada en ParcelYard y 91 en Elephant.** Es el 3.3 % de un núcleo a 444/s; en el A1, ~7 %.
- `cassandra-driver` 3.30.1 importa en Python 3.12 arm64, con libev y Cython.

**Punto 8. Errores de parseo.** 0 `parse_error` en 45,824 entradas reales. En el fuzzing de 60,000 mutaciones, todos los errores fueron `ValueError`, sin `BaseException` ni `PanicException`.

**Punto 9. Escrituras y disco.**
- Tasa medida el domingo: ParcelYard 261/s y Elephant 183/s, 444/s en total.
- **Escrituras a 420 eventos/s:** `entries` 420, `certificates` 420 y `por_dominio` 433, en total 1,273/s (3,818/s con RF3). A 444/s son 1,345/s (4,036/s).
- **GB por día y réplica**, esquema del plan a 420/s:

| | entries | certificates | por_dominio | Total | Con RF3 | Con RF3 y retención de 28 h |
|---|---|---|---|---|---|---|
| Sin comprimir | 15.1 | 12.1 | 6.6 | 33.8 | 101 | 118 |
| LZ4 | 9.7 | 9.2 | 4.4 | 23.3 | 70 | 82 |

- Con blob + frozen a 444/s: 56 GB con LZ4, RF3 y retención.
- Red de entrada: ~65 GB/día.

**Qué replantear antes de ejecutar:**
- (a) Cambiar 143 por 158 en el test.
- (b) Filtrar los dominios registrados vacíos y separar en el worker los errores permanentes de los transitorios (spec §5.1 y Tareas 4–5).
- (c) En la Tarea 3, hashes como blob y `sans frozen<list<text>>`; volumen de arranque de 200 GB en la Tarea 7; corregir la cifra de disco en el spec.
- (d) André decide si deja, adelgaza o quita `certificates`.
- (e) Definir `visto_en` y `fqdn`.
- (f) Corregir la llamada a tldextract y el valor de punycode.
- (g) En la Tarea 8, calcular la tasa de Elephant con el timestamp del STH.

**Números.**

**Tile 3214213:** 256 entradas (idx 822,838,528–822,838,783), 158 x509 y 98 precert (el plan dice 143).

**Muestra:** 45,824 entradas (26,880 de ParcelYard y 18,944 de Elephant), 0 parse_error.

**Tasa** (dom. 15-nov, 16:32–16:42):
- ParcelYard 261/s, Elephant 183/s, total 444/s.
- El STH de Elephant se actualiza cada ~125 s y tiene 15–135 s de antigüedad al leerlo.

**Duplicados de tbs_sha256:**
- Núcleo alineado ±30 s: 15.96 % (EL-pre 6.2 %, EL-x509 22.6 %, PY-pre 8.4 %, PY-x509 21.5 %).
- Dentro de cada log: ParcelYard 0.8 %, Elephant 2.1 %.
- Extrapolado a 24 h: ~22 %, así que las filas de certificates son 0.78–0.84 por evento.
- 2,638 pares precert/final verificados al 100 %.

**SANs por certificado:** media 1.90, mediana 1, p95 8, p99 8, máximo 100.

**Dominios registrados por certificado:** media 1.03, mediana 1, p95 1, p99 2, máximo 60.

**Tipos de SAN:**
- Comodines: 35.6 % de los SANs (49.9 % de los certificados).
- IP, rfc822Name, emailAddress, givenName/surname: 0.
- Dominio registrado vacío: 8 SANs en 2 certificados (~1 por 22,900 certificados, ~1 cada 52 s a 444/s).

**por_dominio:** 1.0298 filas por evento; el dominio más frecuente concentra el 9.9 % de las filas.

**validation_type:** DV 99.53 %, OV 0.47 %; EV, IV y desconocido 0.

**key_type:** ec 71.5 % (P-256 70.3 %), rsa 28.5 % (2048 26.3 %).

**Fila en disco** (modelo del formato nb + LZ4 en trozos de 16 KiB), sin comprimir / LZ4:
- entries: 416 / 268 B (hex + list), 309 / 169 B (blob + frozen).
- certificates: 397 / 300 B y 274 / 185 B.
- por_dominio: 176 / 118 B (hex) y 144 / 89 B (blob).
- Una partición de entries (65,536 filas): 27.3 MB.

**CPU (M2):**
- to_event: 51 µs. Dominios: 7.8 µs.
- Contenedor: 3.5 µs en el tile; 25.3 µs más 7.4 de gunzip en RFC 6962.
- Total: 62 µs en ParcelYard y 91 en Elephant; 3.3 % de un núcleo a 444/s.

**Escrituras/s:**
- A 420 ev/s: entries 420 + certificates 420 + por_dominio 433 = 1,273 (3,818 con RF3).
- A 444 ev/s: 1,345 (4,036 con RF3).

**GB por día y réplica** (esquema del plan, 420/s):
- Sin comprimir: 15.1 + 12.1 + 6.6 = 33.8; con RF3, 101; con retención de 28 h, 118.
- LZ4: 9.7 + 9.2 + 4.4 = 23.3; con RF3, 70; con retención, 82.
- A 444/s con LZ4, RF3 y retención: 86 GB. Con blob + frozen: 56 GB.

**Red de entrada:** ~65 GB/día (ParcelYard 1.40 KB y Elephant 2.1 KB por entrada).

**Fuzzing:** 60,000 mutaciones, 0 excepciones sin atrapar.

**Fragmentos probados.**

{
 "nombre": "parse_tile (static-ct-api) con chequeo de leaf_index — probado: 256 entradas, 158 x509 / 98 precert en el tile 3214213",
 "contenido": "def parse_tile(data: bytes, tile_index: int) -> list[RawEntry]:\n    out, o = [], 0\n\n    def u(n: int) -> int:\n        nonlocal o\n        if o + n > len(data):\n            raise ValueError(\"tile truncado\")\n        v = int.from_bytes(data[o:o + n], \"big\")\n        o += n\n        return v\n\n    while o < len(data):\n        ts, et = u(8), u(2)\n        if et == 0:                                   # x509_entry: ASN.1Cert<1..2^24-1>\n            n = u(3); der = data[o:o + n]; o += n; tbs = None\n        elif et == 1:                                 # precert_entry: issuer_key_hash[32] + TBS<1..2^24-1>\n            o += 32\n            n = u(3); tbs = data[o:o + n]; o += n\n        else:\n            raise ValueError(f\"entry_type desconocido: {et}\")\n        n = u(2); ext = data[o:o + n]; o += n         # CTExtensions: leaf_index (tipo 0, uint40)\n        if et == 1:                                   # pre_certificate va DESPUES de las extensiones\n            n = u(3); der = data[o:o + n]; o += n\n        n = u(2); o += n                              # certificate_chain: huellas de 32 B\n        idx = tile_index * 256 + len(out)\n        if not (ext[:3] == b\"\\x00\\x00\\x05\" and int.from_bytes(ext[3:8], \"big\") == idx):\n            raise ValueError(f\"leaf_index no coincide con {idx}\")\n        out.append(RawEntry(idx, ts, \"x509\" if et == 0 else \"precert\", der, tbs))\n    return out"
}

{
 "nombre": "parse_rfc6962 (get-entries) — probado: 256 entradas de un bloque real de Elephant2027h1",
 "contenido": "def parse_rfc6962(entry: dict, idx: int) -> RawEntry:\n    li = base64.b64decode(entry[\"leaf_input\"])\n    ts = int.from_bytes(li[2:10], \"big\")              # li[0]=version 0, li[1]=leaf_type 0\n    et = int.from_bytes(li[10:12], \"big\")\n    if et == 0:\n        n = int.from_bytes(li[12:15], \"big\"); der = li[15:15 + n]; tbs = None\n    elif et == 1:\n        n = int.from_bytes(li[44:47], \"big\"); tbs = li[47:47 + n]   # 12 + 32 (issuer_key_hash) + 3\n        ex = base64.b64decode(entry[\"extra_data\"])\n        m = int.from_bytes(ex[0:3], \"big\"); der = ex[3:3 + m]        # PrecertChainEntry.pre_certificate\n    else:\n        raise ValueError(f\"entry_type desconocido: {et}\")\n    return RawEntry(idx, ts, \"x509\" if et == 0 else \"precert\", der, tbs)"
}

{
 "nombre": "tbs_sha256 y spki_sha256 según la regla del plan — probado en 45,824 entradas reales y en 2,638 pares precert/final",
 "contenido": "def hashes(raw: RawEntry, cert: x509.Certificate) -> tuple[str, str]:\n    if raw.entry_type == \"precert\":\n        tbs = raw.tbs                                  # TBS de la hoja: ya viene sin poison\n    else:\n        try:\n            tbs = cert.tbs_precertificate_bytes        # quita SOLO la extension de SCT\n        except ValueError:\n            tbs = cert.tbs_certificate_bytes\n    spki = cert.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)\n    return hashlib.sha256(tbs).hexdigest(), hashlib.sha256(spki).hexdigest()"
}

{
 "nombre": "tldextract sin red con psl.dat local, y dominio_registrado que nunca devuelve '' (evita la clave de partición vacía, H2) — probado con el socket bloqueado",
 "contenido": "def crear_extractor(psl: Path) -> tldextract.TLDExtract:\n    return tldextract.TLDExtract(suffix_list_urls=(psl.resolve().as_uri(),), cache_dir=None,\n                                 fallback_to_snapshot=False, include_psl_private_domains=True)\n\n\ndef dominio_registrado(ext: tldextract.TLDExtract, fqdn: str) -> str | None:\n    return ext(fqdn).top_domain_under_public_suffix or None    # 'vercel.app' -> '' -> None\n\n# en Store.write_block (una fila de por_dominio por dominio registrado distinto, sin vacios):\n# dominios = {d for s in ev.sans if (n := normalizar_san(s)) and (d := dominio_registrado(EXT, n))}\n# casos probados: 'a.b.sat.gob.mx' -> 'sat.gob.mx'; 'sat-devolucion.vercel.app' -> 'sat-devolucion.vercel.app'; 'vercel.app' -> None"
}

{
 "nombre": "validation_type con IV separado de OV — probado: DV 507 y OV 5 en las 512 entradas del fixture y el bloque",
 "contenido": "CABF = {\"2.23.140.1.2.1\": \"DV\", \"2.23.140.1.2.2\": \"OV\", \"2.23.140.1.2.3\": \"IV\", \"2.23.140.1.1\": \"EV\"}\n\n\ndef validation_type(cert: x509.Certificate) -> str:\n    try:\n        pols = cert.extensions.get_extension_for_class(x509.CertificatePolicies).value\n    except x509.ExtensionNotFound:\n        return \"desconocido\"\n    for p in pols:\n        if p.policy_identifier.dotted_string in CABF:\n            return CABF[p.policy_identifier.dotted_string]\n    return \"desconocido\""
}

{
 "nombre": "normalizar_san (ASCII sin pasar por IDNA, para no rechazar nombres válidos) — probado: '*.Banorte-Pago.COM.' -> 'banorte-pago.com', 'sát-devolucion.mx' -> 'xn--st-devolucion-3db.mx', IP o vacío -> None",
 "contenido": "def normalizar_san(s):\n    s = s.strip().lower().rstrip(\".\")\n    if s.startswith(\"*.\"):\n        s = s[2:]\n    if not s:\n        return None\n    try:\n        ipaddress.ip_address(s)\n        return None\n    except ValueError:\n        pass\n    if s.isascii():\n        return s\n    try:\n        return idna.encode(s, uts46=True).decode()\n    except idna.IDNAError:\n        return None"
}

**Reporte completo.**

scratchpad/revision/spike-parser-datos/ — REPORTE.md NO se escribió: el entorno de subagentes bloqueó la escritura de archivos de reporte ("Subagents should return findings as text"). El contenido completo del reporte va en esta salida estructurada (resumen, afirmaciones, hallazgos, numeros). Evidencia reproducible en .../spike-parser-datos/out/ (layout.json, stats.json, scts.json, pares.txt, bench.json, fuzz.txt, tamanos.json, presupuesto.txt, tasa_10min.csv), scripts en .../spike-parser-datos/scripts/ y fragmentos probados en .../spike-parser-datos/snippets/fragmentos.py; datos crudos (con dominios reales, no versionar) en .../spike-parser-datos/data/.

### spike-librerias

**Resumen.**

Revisé con pruebas reales las librerías y APIs del Plan 1 en Python 3.12.12 sobre la Mac arm64, y en un contenedor python:3.12-slim linux/arm64, que es la misma arquitectura de la VM A1 de Oracle. No modifiqué el repositorio. El harness no me dejó escribir REPORTE.md, así que el reporte completo va en esta salida. Las salidas de cada comando están en spike-librerias/salidas/ y el código que funciona en spike-librerias/propuesta/.

**Hay que corregir el Plan antes de empezar mañana:**
1. **Constructor de tldextract (Tarea 4).** El que escribe el Plan lanza ValueError. Hay que pasar la PSL como URI file:// absoluta con fallback_to_snapshot=False. Con el fallback por defecto, un error de ruta usa en silencio el snapshot del paquete, que es de abril de 2025 (le faltan 840 reglas y le sobran 141).
2. **Fixture de la Tarea 1.** El tile 3214213 tiene 158 x509 y 98 precert, no 143, así que el test falla tal como está escrito.
3. **Punycode de la Tarea 4.** El valor correcto es xn--st-devolucion-3db.mx. El -6ja del Plan es inválido.
4. **Llave vacía en por_dominio.** dominio_registrado puede devolver '' cuando el SAN es un sufijo de la PSL, una IP o una sola etiqueta. Cassandra 5.0.9 rechaza llaves de partición vacías, y con el reintento universal del Plan un solo certificado así congelaría al worker. Hay que devolver None, omitir la fila y no reintentar InvalidRequest.
5. **Partición enorme en por_dominio.** Un dominio de infraestructura concentra ~1.5 M filas al día (~270 MB) en una sola partición. Conviene agregar el día a la llave de partición.

**Lo que funciona:**
- cassandra-driver 3.30.1 y scylla-driver 3.29.13 traen ruedas cp312 para macOS arm64 y Linux aarch64, con libev incluido. No hay que compilar nada.
- uv lock resuelve 29 paquetes en 0.7 s. El mismo lock instala en Linux arm64 en 1 s sin compilador, y un Dockerfile slim construye en 13 s.
- Detalles menores del driver:
  - En la rueda de Mac la extensión cmurmur3 no carga y el driver cae a Python puro, sin efecto práctico.
  - Si falta libev, lo que falla es `import cassandra.cluster` (no `import cassandra`, como dice el Plan). Se resuelve con pyasyncore.
  - No hay que usar Alpine, porque no hay ruedas para musl.

**Para el Plan 2 (no afecta el avance del 23-nov):**
- **Regla de distancia de edición.** La regla del spec (distancia ≤ 2 contra la etiqueta oficial) dispara en el 27.9 % de los certificados reales, sobre todo con nu, sat, cfe y gob. Sumada al +1 de DV ≤ 90 días, el 23.9 % llega al umbral: ~8.7 M señales al día. Hay que escalar la distancia según la longitud de la marca; es decisión de André.
- **Confusables.** Las librerías de PyPI están archivadas, abandonadas o no siguen UTS #39. Un skeleton propio de ~30 líneas con confusables.txt 18.0.0 convierte 'sаt' (con а cirílica) en 'sat'.
- **rapidfuzz 3.14.6.** Usa su extensión nativa en las dos plataformas, a 0.6 µs por token.

**Licencia de la PSL.** Es MPL-2.0 y se puede versionar en el repo MIT, siempre que el archivo vaya sin modificar, con su encabezado y con un aviso en el README.

**Números.**

Entorno: Python 3.12.12 (Mac arm64, uv 0.9.26) y 3.12.16 (python:3.12-slim aarch64, uv 0.13.8).

Dependencias:
- uv lock: 29 paquetes en 0.685 s.
- uv sync: 0.56 s en la Mac y 1 s en Linux arm64, sin compilador.
- Dockerfile slim: 13 s, imagen de 338 MB.

Drivers:
- cassandra-driver 3.30.1, con ruedas cp312 macosx_11_0_arm64 y manylinux aarch64, sin musllinux.
- scylla-driver 3.29.13, con macosx_15_0_arm64 y manylinux aarch64.
- murmur3 por llave: 3.97 µs en la Mac (cmurmur3 roto, cae a Python puro), 0.15 µs en Linux y 0.34 µs con scylla-driver en la Mac.

tldextract 5.4.0:
- Carga de la PSL: 14 ms; 549,906 extracciones/s (1.8 µs).
- PSL del 15-nov-2026: 10,452 reglas, 341,559 bytes, sha256 1a34848b0d06cdcf918cb3db817bea3db707b67063c926997c9366df1f925ae2.
- Snapshot interno del paquete: 2025-04-07, 9,753 reglas (le faltan 840 y le sobran 141).

idna 3.20 (Unicode 18.0.0): 'sát-devolucion.mx' da 'xn--st-devolucion-3db.mx'.

confusables.txt 18.0.0: 6,712 mapeos; skeleton a 5.5 µs por etiqueta.

rapidfuzz 3.14.6: 0.6 µs por token contra 10 marcas.

Muestra de CT (16 tiles + 12 bloques, ~10 min por log):
- 7,168 certificados, 12,993 SANs (1.81 por certificado), todos con dNSName.
- Fixture: el tile 3214213 tiene 158 x509 y 98 precert (no 143).
- tbs_precertificate_bytes: funciona en 4,353 de 4,353 x509 y lanza ValueError en 2,815 de 2,815 precerts.
- 22 pares precert/x509 comparten tbs_sha256.
- Validación: DV 7,146 y OV 22.
- SANs: 35 % comodines, 0 mayúsculas, 0 guiones bajos, 0 IPs, 31 etiquetas xn-- (todas decodifican), 17.4 % bajo sufijo privado de la PSL.
- Llaves vacías de dominio registrado: 0.
- por_dominio: 1.03 filas por certificado (máximo 60). El dominio registrado más frecuente está en el 4.61 % (ParcelYard) y el 2.90 % (Elephant) de los certificados: ~1.5 M filas/día, ~270 MB por partición.

Score:
- Distancia ≤ 2 contra la etiqueta oficial: 27.86 % de los certificados (~10.1 M/día).
- DV ≤ 90 días: 53.4 %.
- Las dos juntas: 23.93 % llega a score ≥ 4 (~8.7 M/día).
- Regla escalada por longitud: 0.04 %.

**Fragmentos probados.**

{
 "nombre": "tldextract con la PSL local y sin red (verificado con los sockets bloqueados)",
 "contenido": "from pathlib import Path\nimport tldextract\n\nPSL = Path(__file__).resolve().parents[1] / \"datos\" / \"estaticos\" / \"psl.dat\"\nEXT = tldextract.TLDExtract(\n    suffix_list_urls=(PSL.resolve().as_uri(),),  # URI file:// ABSOLUTA; una ruta sin esquema falla\n    cache_dir=None,                              # no escribe cache\n    fallback_to_snapshot=False,                  # nunca usar en silencio el snapshot de abr-2025\n    include_psl_private_domains=True,            # vercel.app, github.io, blogspot.com son sufijos\n)\nEXT(\"ejemplo.com\")  # precarga: falla al arrancar, no en el primer certificado\nEXT(\"sat-devolucion.vercel.app\").top_domain_under_public_suffix  # 'sat-devolucion.vercel.app' (no usar registered_domain: deprecado)\n# Sufijos propios sin editar psl.dat (MPL): TLDExtract(..., extra_suffixes=(\"plataforma.example\",))"
}

{
 "nombre": "propuesta/dominios.py (4 tests pasan con la red bloqueada)",
 "contenido": "import ipaddress, os, re\nfrom functools import lru_cache\nfrom pathlib import Path\nimport idna, tldextract\n\nPSL = Path(os.environ.get(\"PSL_PATH\", Path(__file__).resolve().parents[1] / \"datos\" / \"estaticos\" / \"psl.dat\"))\n_LDH = re.compile(r\"^[a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?$\")\n\n@lru_cache(maxsize=1)\ndef _extractor():\n    if not PSL.is_file():\n        raise FileNotFoundError(f\"No existe la PSL local: {PSL}\")\n    ext = tldextract.TLDExtract(suffix_list_urls=(PSL.resolve().as_uri(),), cache_dir=None,\n                                fallback_to_snapshot=False, include_psl_private_domains=True)\n    ext(\"ejemplo.com\")\n    return ext\n\ndef normalizar_san(s: str) -> str | None:\n    s = s.strip().lower()\n    if s.startswith(\"*.\"):\n        s = s[2:]\n    s = s.rstrip(\".\")\n    if not s:\n        return None\n    try:\n        ipaddress.ip_address(s.strip(\"[]\")); return None\n    except ValueError:\n        pass\n    if not s.isascii():\n        try:\n            s = idna.encode(s, uts46=True).decode(\"ascii\")\n        except idna.IDNAError:\n            return None\n    if len(s) > 253 or not all(_LDH.match(l) for l in s.split(\".\")):\n        return None\n    return s\n\ndef dominio_registrado(fqdn: str) -> str | None:\n    # None si el nombre ES un sufijo (vercel.app, gob.mx), IP o una etiqueta: '' rompería la llave de por_dominio\n    return _extractor()(fqdn).top_domain_under_public_suffix or None\n\ndef es_sufijo_privado(fqdn: str) -> bool:\n    return _extractor()(fqdn).is_private\n\ndef etiqueta_unicode(etiqueta: str) -> str:\n    if etiqueta.startswith(\"xn--\"):\n        try:\n            return idna.decode(etiqueta)\n        except idna.IDNAError:\n            try:\n                return etiqueta[4:].encode(\"ascii\").decode(\"punycode\")\n            except UnicodeError:\n                return etiqueta\n    return etiqueta"
}

{
 "nombre": "propuesta/test_dominios.py (4 passed; sustituye los valores erróneos del Plan)",
 "contenido": "def test_normaliza_sans_raros():\n    assert normalizar_san(\"*.Banorte-Pago.COM.\") == \"banorte-pago.com\"\n    assert normalizar_san(\"sát-devolucion.mx\") == \"xn--st-devolucion-3db.mx\"\n    assert normalizar_san(\"192.168.0.1\") is None\n    assert normalizar_san(\"2001:db8::1\") is None\n    assert normalizar_san(\"\") is None and normalizar_san(\"*.\") is None and normalizar_san(\"a..b.com\") is None\n    assert normalizar_san(\"mi_host.ejemplo.com\") == \"mi_host.ejemplo.com\"\n\ndef test_dominio_registrado_respeta_sufijos_mx():\n    assert dominio_registrado(\"a.b.sat.gob.mx\") == \"sat.gob.mx\"\n    assert dominio_registrado(\"pago.banco.com.mx\") == \"banco.com.mx\"\n    assert dominio_registrado(\"sat-devolucion.vercel.app\") == \"sat-devolucion.vercel.app\"\n    assert es_sufijo_privado(\"sat-devolucion.vercel.app\") is True\n\ndef test_dominio_registrado_vacio_es_none():\n    for nombre in [\"vercel.app\", \"github.io\", \"gob.mx\", \"com.mx\", \"localhost\", \"192.168.0.1\"]:\n        assert dominio_registrado(nombre) is None, nombre\n\ndef test_homoglifo_decodifica():\n    assert etiqueta_unicode(\"xn--st-7kc\") == \"sаt\"   # 'sаt' con а cirílica\n    assert etiqueta_unicode(\"xn--zz\") == \"xn--zz\""
}

{
 "nombre": "Fixture de la Tarea 1 corregido",
 "contenido": "def test_tile_real_mezcla_precert_y_x509():\n    raws = parse_tile(FIXTURE_TILE, 3214213)\n    assert sum(r.entry_type == \"x509\" for r in raws) == 158\n    assert sum(r.entry_type == \"precert\" for r in raws) == 98\n    assert all((r.tbs is None) == (r.entry_type == \"x509\") for r in raws)\n# sha256 del fixture: 4a808e6edcb4f7be6a36bb3214cde88dddfb4c1834bc05f64cb11efc9ca136f9 (376,879 bytes)"
}

{
 "nombre": "Skeleton UTS #39 propio (scripts/skeleton_uts39.py; 'sаt' -> 'sat', 5.5 us/etiqueta)",
 "contenido": "import unicodedata\n\ndef cargar_confusables(path):  # confusables.txt 18.0.0 de unicode.org/Public/security/latest/\n    tabla = {}\n    for linea in open(path, encoding=\"utf-8-sig\"):\n        linea = linea.split(\"#\", 1)[0].strip()\n        if not linea:\n            continue\n        origen, destino, _ = [c.strip() for c in linea.split(\";\")[:3]]\n        tabla[chr(int(origen, 16))] = \"\".join(chr(int(h, 16)) for h in destino.split())\n    return tabla\n\n# Default_Ignorable_Code_Point (subconjunto; completo en DerivedCoreProperties.txt)\n_IGN = set(map(chr, [0xAD, 0x34F, 0x61C, 0x115F, 0x1160, 0x17B4, 0x17B5, *range(0x180B, 0x1810), *range(0x200B, 0x2010),\n                     *range(0x202A, 0x202F), *range(0x2060, 0x2065), 0x3164, 0xFEFF, 0xFFA0, *range(0xFE00, 0xFE10)]))\n\ndef skeleton(s, tabla):  # UTS #39 sección 4\n    s = unicodedata.normalize(\"NFD\", s)\n    s = \"\".join(c for c in s if c not in _IGN)\n    s = \"\".join(tabla.get(c, c) for c in s)\n    return unicodedata.normalize(\"NFD\", s)\n\ndef skeleton_dominio(s, tabla):  # variante: sin marcas combinantes y en minúsculas ('g0b'->'gob', 'sát'->'sat')\n    return \"\".join(c for c in skeleton(s, tabla) if unicodedata.category(c) != \"Mn\").lower()\n\n# Comparar SIEMPRE skeleton_dominio(candidato) == skeleton_dominio(marca): skeleton('bancomer') == 'bancorner' (m->rn)"
}

{
 "nombre": "Distancia escalada por longitud con rapidfuzz (la regla medida: 0.04 % de los certificados reales)",
 "contenido": "from rapidfuzz.distance import OSA\n\ndef cerca_de_marca(token: str, etiqueta: str) -> bool:\n    L = len(etiqueta)\n    if L <= 4:            # nu, sat, cfe, gob, bbva...: solo token exacto con contexto o skeleton\n        return False\n    k = 1 if L <= 8 else 2\n    return 1 <= OSA.distance(token, etiqueta, score_cutoff=k) <= k   # OSA: una transposición cuenta 1"
}

{
 "nombre": "pyproject.toml del Plan (uv lock: 29 paquetes en 0.7 s; uv sync sin compilar)",
 "contenido": "[project]\nname = \"huella-digital\"\nversion = \"0.1.0\"\nrequires-python = \">=3.12,<3.13\"\ndependencies = [\"httpx\", \"cryptography\", \"cassandra-driver>=3.29\", \"tldextract\", \"pyyaml\"]\n\n[dependency-groups]\ndev = [\"pytest\"]\n\n[tool.pytest.ini_options]\ntestpaths = [\"pruebas\"]\nmarkers = [\"integration: requiere Cassandra dev\"]"
}

{
 "nombre": "Dockerfile mínimo del consumidor (construye en 13 s, 338 MB, libev y cmurmur3 OK en linux/arm64)",
 "contenido": "FROM python:3.12-slim\nRUN pip install --no-cache-dir --root-user-action=ignore uv==0.9.26\nWORKDIR /app\nCOPY pyproject.toml uv.lock ./\nRUN uv sync --frozen --no-install-project --no-dev\nENV PATH=\"/app/.venv/bin:$PATH\" PYTHONUNBUFFERED=1\nCOPY . .\nCMD [\"python\", \"-m\", \"ingesta.consumidor\"]\n# No usar Alpine: no hay ruedas musllinux de cassandra-driver ni de scylla-driver."
}

{
 "nombre": "Salida de emergencia si el driver queda sin libev",
 "contenido": "# Criterio real de falla (no 'import cassandra'):\npython -c \"import cassandra.cluster\"   # DependencyException: Unable to load a default connection class\n# Solución verificada en python:3.12-slim: agregar el backport de asyncore\nuv add pyasyncore    # pyasyncore 1.0.5 (PSF-2.0) -> DefaultConnection = cassandra.io.asyncorereactor"
}

**Reporte completo.**

No se escribió REPORTE.md: el harness bloqueó la escritura con 'Subagents should return findings as text'. El reporte completo va en esta salida estructurada. Las evidencias están en scratchpad/revision/spike-librerias/salidas/ y el código verificado en scratchpad/revision/spike-librerias/propuesta/

### spike-oracle-logs

**Resumen.**

Revisé el 15-nov-2026, entre las 22:25 y las 23:00 UTC, los cuatro puntos del spike: la Tarea 7 del Plan 1 y el estado de los dos logs. **No hace falta replantear la arquitectura.** Sí hay que corregir varias cosas del plan y tomar dos decisiones antes de arrancar.

**El archivo REPORTE.md no existe.** El harness bloqueó la escritura de archivos de reporte; todo el contenido va en esta salida. La evidencia cruda está en descargas/ y los scripts en scripts/, dentro de la carpeta spike-oracle-logs.

**1. Oracle Always Free**
- **Límite de A1:** la documentación oficial (resourceref.htm) dice 1,500 OCPU-h y 9,000 GB-h al mes, es decir **2 OCPU / 12 GB**. La documentación cambió hacia el 15-jun-2026 y Oracle aplicó el límite desde el **18-ago-2026**, terminando las instancias que se pasaban.
- **Fuentes de Oracle que no coinciden:** la nota de precios, arm.htm, oracle.com/mx/cloud/free y la API pública de precios (lastUpdated 2026-11-02) todavía dicen 3,000/18,000. Por eso la opción C cuesta entre $0 y unos $28 al mes.
- **Disco:** 200 GB en total, contando el boot volume, más 5 backups. Recomiendo un **boot volume de 200 GB en vez de 150**: es gratis y da un 33 % más de IOPS y MB/s, porque en OCI el rendimiento crece con el tamaño (150 GB = 9k IOPS / 72 MB/s; 200 GB = 12k / 96 MB/s).
- **Tarjeta:** obligatoria. Sirve una de crédito o una de débito que funcione como crédito; no aceptan débito con PIN, virtuales, de un solo uso ni prepago.
- **Regiones de México:** mx-queretaro-1 y mx-monterrey-1 tienen **un solo AD**, así que el consejo del plan ("reintentar en otro dominio de disponibilidad") no aplica.
- **Región de origen:** es **irreversible**, y las A1 gratis solo se crean ahí.
- **Soporte:** las cuentas que solo usan Always Free no tienen soporte de Oracle. Hay reportes de la comunidad de A1 deshabilitadas después del 18-ago (no los verifiqué).
- **A1:** 2 OCPU equivalen a 2 vCPU.

**2. Ubuntu 24.04 aarch64 y Docker**
- **Ya viene con solo SSH abierto** en dos capas: la security list de la VCN (oficial) y iptables en `rules.v4` (INPUT acepta 22 y luego REJECT; FORWARD hace REJECT).
- **No usar UFW:** Oracle advierte que puede dejar la instancia sin arrancar.
- **Docker se salta el INPUT del host:** por eso hay que mantener los puertos en 127.0.0.1.
- **Docker CE:** está soportado en noble arm64 con el repo oficial (formato deb822).
- **Imágenes arm64:** `cassandra:5.0.9`, `neo4j:5.26-community` y `python:3.12-slim` tienen arm64 (lo verifiqué en Docker Hub).

**3. Estado de los logs (lista v3, versión 97.2)**
- **Elephant2027h1:** usable, `https://elephant2027h1.ct.sectigo.com/`, **MMD de 86400 s (24 h)**. Crece a 207-218 entradas/s.
- **ParcelYard2027h1:** usable; URL de lectura `https://storage.googleapis.com/parcelyard2027h1.prod.certificate.transparency.goog/`, **MMD de 60 s**. Crece a 241-259 entradas/s.
- **Los dos `tree_size` pasan de 500M:** Elephant tiene 908.8M y ParcelYard 824.3M.
- **El ecosistema RFC 6962 se está cerrando:**
  - Desde el 1-nov (Chrome) y el 5-nov (Apple), los logs RFC 6962 pueden rechazar certificados finales; Apple ni siquiera exige aviso.
  - Google congeló Argon/Xenon el 12 y 13 de noviembre.
  - Sectigo dijo (4-nov) que pedirá pasar Elephant y Tiger a ReadOnly poco después de que sus logs tiled Monument y Statue sean usable en Chrome **y** en Apple. Esos logs están qualified desde el 14-oct, así que lo previsible es 2027. Antes del 7-dic el riesgo es bajo.
  - Elephant tuvo incidentes en 2026: caída en marzo, índice corrupto con HTTP 500 persistente durante unos 3 días en abril, 503 en agosto y septiembre, y degradación en noviembre.
- **Hoy Elephant todavía acepta certificados finales:** el último bloque tenía 133 x509 de 256.

**4. Calendario SC-081 (BR v2.3.1)**
- Hasta el 14-mar-2027 la vigencia máxima es de 200 días. Los certificados de 200 días emitidos desde el **13-dic-2026** caen en el shard 2027h2; los de 90 días, hasta el 2-abr-2027.
- **Hoy:** del 87 % al 96 % de lo nuevo cae en 2027h1, entre el 4 % y el 13 % va a 2026h2 (certificados de vida corta) y 2027h2 crece a 0/s.
- **El curso no se ve afectado si la ingesta termina el 7-dic.** Desde el 13-dic, entre el 6 % y el 13 % de las entradas (los certificados de unos 198 días) se van a 2027h2.

**Fuera de mi alcance pero verificado:** el tile 3214213 tiene **158 x509 y 98 precert, no 143**. El test de la Tarea 1 fallaría tal como está escrito.

**Qué replantear antes de empezar**
- Crear la cuenta de Oracle el 16-nov, en paralelo a la Tarea 1, y tener un plan B para el 23-nov.
- Corregir la Tarea 7: 200 GB, el texto del AD, la compuerta con criterios de atraso y CPU, y los comandos dentro de contenedores.
- Corregir el 143 por 158 en el test de la Tarea 1.
- Agregar alarmas de "log congelado" y de "worker atascado".
- **Decisión de André 1:** conservar Elephant para el curso (lo recomiendo) o pasar a dos logs tiled.
- **Decisión de André 2:** cómo respaldar fuera de la VM las tablas sin TTL.

**Números.**

Oracle
- Franquicia A1 (documentación): 1,500 OCPU-h y 9,000 GB-h al mes, unos 2.02 OCPU y 12.1 GB. La API de precios (2026-11-02) dice 3,000/18,000.
- Opción C: $27.74 al mes con 730 h, $28.27 con 744 h, o $0 según la API de precios.
- Disco: 200 GB en total más 5 backups. Boot volume mínimo de 47 o 50 GB y máximo de 32 TB.
- Balanced: 150 GB dan 9,000 IOPS y 72 MB/s; 200 GB dan 12,000 IOPS y 96 MB/s.
- A1: 1 OCPU = 1 vCPU; 1 Gbps por OCPU.
- Regiones QRO y MTY: 1 AD cada una.
- Inactividad: 7 días con CPU p95, red y memoria por debajo del 20 %.

Logs (lista v3 versión 97.2, 2026-11-15T13:39:53Z)
- Elephant2027h1: MMD 86400 s, usable desde 2025-07-22, tree_size 908,798,166 (22:38 UTC), crece 207.1-218.2/s.
- ParcelYard2027h1: MMD 60 s, usable desde 2026-08-31, tree_size 824,332,059, crece 240.8-259.1/s. Juntos, unas 450-470/s.
- get-entries de Elephant: siempre 256 entradas, mediana 0.076 s, máximo 0.875 s. Con gzip son 1,915 B por entrada (34.2 GB/día); sin gzip, 6,053 B (108 GB/día).
- Tiles de ParcelYard: 345-389 KB, sin gzip, 30.9 GB/día. En la punta (fallo de caché) tardan ~1.0 s; con 3 s o más de antigüedad, ~0.03 s. El checkpoint tarda ~0.3 s. Con 4 hilos se leen 549 entradas/s.
- Tipos: el último bloque de Elephant tiene 133 x509 y 123 precert; el último tile de ParcelYard, 174 y 82; el tile 3214213, 158 y 98 (no 143).
- Emisores en 3,072 entradas recientes:
  - ParcelYard: GTS 48 %, Let's Encrypt 36 %, SSL.com 7 %, GoDaddy 6 %. Vigencia de 90 días el 92 % y de 198-199 días el 6.3 %.
  - Elephant: Let's Encrypt 47 %, GTS 29 %, GoDaddy 9 %, SSL.com 8 %, Amazon 4 %. Vigencia de 90 días el 84.5 % y de 198-199 días el 13.2 %.

Shards (ventana de 150 s)
- ParcelYard: 2026h2 9.4/s (3.8 %), 2027h1 240.8/s, 2027h2 0/s (tamaño 10,448).
- Elephant: 2026h2 32.9/s (13.1 %), 2027h1 218.2/s, 2027h2 0/s (tamaño 33,431).

SC-081
- Vigencia máxima: 200 días desde el 2026-03-15, 100 desde el 2027-03-15 y 47 desde el 2029-03-15.
- Primer notBefore que cae en 2027h2: 2026-12-13T00:00:01Z para 200 días, 2026-12-14 para 199, 2027-03-23 para 100, 2027-04-02 para 90 y 2027-04-28 para 64.

Fechas en ct-policy
- 15-abr-2026: Chrome acepta SCTs solo de logs tiled.
- 1-nov-2026: los logs RFC 6962 pueden rechazar add-chain.
- 5-nov: Apple quita el requisito RFC 6962.
- 12/13-nov: Argon y Xenon pasan a readonly.
- 14-oct: Monument y Statue quedan qualified en Chrome; serían usable en Chrome hacia fines de diciembre si se cumplen las ~10 semanas.
- 1-ene-2027: Chrome deja de aceptar logs RFC 6962 nuevos.

**Fragmentos probados.**

{
 "nombre": "Docker CE en Ubuntu 24.04 arm64 (guía oficial, formato deb822)",
 "contenido": "sudo apt update && sudo apt install -y ca-certificates curl\nsudo install -m 0755 -d /etc/apt/keyrings\nsudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc\nsudo chmod a+r /etc/apt/keyrings/docker.asc\nsudo tee /etc/apt/sources.list.d/docker.sources <<EOF\nTypes: deb\nURIs: https://download.docker.com/linux/ubuntu\nSuites: $(. /etc/os-release && echo \"${UBUNTU_CODENAME:-$VERSION_CODENAME}\")\nComponents: stable\nArchitectures: $(dpkg --print-architecture)\nSigned-By: /etc/apt/keyrings/docker.asc\nEOF\nsudo apt update && sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin\nsudo usermod -aG docker ubuntu   # salir y volver a entrar\n# /etc/docker/daemon.json (rotación de logs):\n# {\"log-driver\":\"json-file\",\"log-opts\":{\"max-size\":\"50m\",\"max-file\":\"3\"}}"
}

{
 "nombre": "Verificaciones del primer arranque de la VM (y que solo quede SSH)",
 "contenido": "df -h /                     # con un boot de 200 GB debe mostrar ~194G; si no: lsblk; sudo growpart /dev/sda 1 && sudo resize2fs /dev/sda1\nswapon --show               # vacío = sin swap\nsysctl vm.max_map_count     # >= 1048575 para Cassandra\nsudo iptables -S INPUT      # solo --dport 22 antes del REJECT\nsudo sshd -T | grep -i passwordauthentication   # debe decir no\nsudo ss -tlnp               # fuera de 127.0.0.1 solo :22\n# desde la Mac: nc -vz <ip_publica> 9042   -> debe fallar\n# NO usar ufw. NO correr iptables-restore ni netfilter-persistent reload/save con Docker vivo (si pasa: sudo systemctl restart docker)"
}

{
 "nombre": "Estado de los logs sin tocar dominios",
 "contenido": "curl -s https://elephant2027h1.ct.sectigo.com/ct/v1/get-sth            # JSON con tree_size\ncurl -s https://storage.googleapis.com/parcelyard2027h1.prod.certificate.transparency.goog/checkpoint | sed -n 2p   # tree_size\ncurl -s https://www.gstatic.com/ct/log_list/v3/log_list.json | python3 -c 'import json,sys; d=json.load(sys.stdin); [print(l[\"description\"], list(l[\"state\"])[0], l.get(\"url\") or l.get(\"monitoring_url\"), \"mmd\", l[\"mmd\"]) for o in d[\"operators\"] for k in (\"logs\",\"tiled_logs\") for l in o.get(k,[]) if \"2027h1\" in l[\"description\"] and (\"Elephant\" in l[\"description\"] or \"ParcelYard\" in l[\"description\"])]'\n# salida del 15-nov: Google ParcelYard2027h1 usable https://storage.googleapis.com/parcelyard2027h1.prod.certificate.transparency.goog/ mmd 60 / Sectigo Elephant2027h1 usable https://elephant2027h1.ct.sectigo.com/ mmd 86400"
}

{
 "nombre": "tile_path y conteo x509/precert de un data tile static-ct-api (verificado: tile 3214213 = 158/98)",
 "contenido": "def tile_path(n):\n    parts = []\n    while True:\n        parts.append(n % 1000); n //= 1000\n        if n == 0: break\n    parts = parts[::-1]\n    return \"/\".join((\"x%03d\" % p) if i < len(parts) - 1 else (\"%03d\" % p) for i, p in enumerate(parts))\n# tile_path(3214213) == \"x003/x214/213\"; URL = base + \"tile/data/\" + tile_path(n)\n\ndef contar_tipos(data: bytes):\n    o = 0; x509 = pre = 0\n    while o < len(data):\n        o += 8                                              # timestamp uint64\n        et = int.from_bytes(data[o:o+2], \"big\"); o += 2\n        if et == 0:                                         # x509: ASN.1Cert<1..2^24-1>\n            l = int.from_bytes(data[o:o+3], \"big\"); o += 3 + l; x509 += 1\n        else:                                               # precert: issuer_key_hash[32] + TBS<1..2^24-1>\n            o += 32; l = int.from_bytes(data[o:o+3], \"big\"); o += 3 + l; pre += 1\n        o += 2 + int.from_bytes(data[o:o+2], \"big\")          # CtExtensions<0..2^16-1>\n        if et == 1:                                         # pre_certificate<1..2^24-1>\n            o += 3 + int.from_bytes(data[o:o+3], \"big\")\n        o += 2 + int.from_bytes(data[o:o+2], \"big\")          # certificate_chain (fingerprints de 32 B)\n    return x509, pre   # parcelyard2027h1 tile 3214213 -> (158, 98)"
}

{
 "nombre": "Frontera de shard según la vigencia (SC-081 / BR 6.3.2, vigencia inclusiva)",
 "contenido": "from datetime import datetime, timedelta, timezone\ndef primer_notbefore_en_2027h2(dias):\n    return datetime(2027, 7, 1, tzinfo=timezone.utc) - timedelta(days=dias) + timedelta(seconds=1)\n# 200 -> 2026-12-13T00:00:01Z | 199 -> 2026-12-14 | 100 -> 2027-03-23 | 90 -> 2027-04-02 | 64 -> 2027-04-28"
}

{
 "nombre": "Precios oficiales de A1 desde la API pública de Oracle",
 "contenido": "curl -s \"https://apexapps.oracle.com/pls/apex/cetools/api/v1/products/?currencyCode=USD&limit=2000\" | python3 -c 'import json,sys; [print(i[\"partNumber\"], i[\"displayName\"], i[\"currencyCodeLocalizations\"][0][\"prices\"]) for i in json.load(sys.stdin)[\"items\"] if i[\"partNumber\"] in (\"B93297\",\"B93298\",\"B91961\",\"B91962\")]'\n# 15-nov: B93297 A1 OCPU [0 de 0 a 3000, 0.01 desde 3000]; B93298 A1 Memory [0 de 0 a 18000, 0.0015 desde 18000]; B91961 0.0255 GB-mes; B91962 0.0017 VPU-GB-mes"
}

{
 "nombre": "Texto propuesto para infra/oracle.md (Tarea 7, paso 1)",
 "contenido": "1) Antes del registro: tarjeta de crédito física (no débito con PIN, virtual ni prepago). La región de origen es IRREVERSIBLE; sugerencia mx-queretaro-1 (1 AD).\n2) Red: asistente 'VCN with Internet Connectivity'; la security list por defecto solo abre el 22 (verificar; opcional: limitar el 22 a tu IP).\n3) Instancia: VM.Standard.A1.Flex con 2 OCPU y 12 GB, imagen Canonical-Ubuntu-24.04-aarch64 (2026.09.18 o posterior), boot volume de 200 GB Balanced, llave ssh-keygen -t ed25519, usuario ubuntu.\n4) 'Out of host capacity': en QRO/MTY no hay otro AD. Probar FD-1/2/3 y reintentar cada 15-30 min por unas horas. Si en 24-48 h no hay capacidad, pasar a pago por uso con presupuesto y alerta de US$1, y reintentar.\n5) Primer arranque: df -h /, swapon --show, sysctl vm.max_map_count, sudo iptables -S INPUT, sshd -T.\n6) Docker CE con el repo oficial, usermod -aG docker ubuntu, rotación de logs en daemon.json, docker run --rm hello-world.\n7) Firewall: no usar UFW; no correr iptables-restore ni netfilter-persistent con Docker vivo; publicar solo en 127.0.0.1.\n8) Repo y secretos: deploy key de solo lectura; .env por scp con chmod 600; instalar uv y correr uv sync para init_db.py y pytest.\n9) Cassandra y Neo4j: docker compose -f infra/compose.yml exec cassandra-1 nodetool status | ... exec -T neo4j cypher-shell -u neo4j -p \"$NEO4J_PASS\" < infra/neo4j/verificar_gds.cypher\n10) Respaldo: backup del boot volume al dejar el clúster arriba (hay 5 gratis) y export nocturno, cifrado y fuera de git, de las tablas sin TTL.\n11) Free Trial: si se usó 4/24 con créditos, antes del día 30 bajar a 2/12 o pasar a pago por uso (si no, Oracle deshabilita todas las A1)."
}

**Reporte completo.**

NO ESCRITO: el harness bloqueó la escritura de REPORTE.md porque los subagentes no pueden crear archivos de reporte. Todo el contenido va en esta salida. Evidencia y scripts en scratchpad/revision/spike-oracle-logs/ (subcarpetas descargas/ y scripts/).
