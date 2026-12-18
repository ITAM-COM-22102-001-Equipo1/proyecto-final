# Plan 3: análisis — grafo, campañas, consultas y agregados — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **Reglas de André, que prevalecen sobre la skill** (las mismas de los Planes 1 y 2):
> 1. Parada al cerrar cada tarea: resumen de 5 líneas o menos. La parada no bloquea; Claude sigue con la siguiente tarea y André revisa cuando puede.
> 2. Las decisiones que Claude toma solas solo valen para plomería y se reportan en la parada.
> 3. Las decisiones de André y los pasos **[André]** sí detienen la ejecución.
> 4. Sin worktree: la rama vive en el checkout principal.

**Goal:** Cumplir las etapas 4 y 5 de la rúbrica: bajar y limpiar los datos estáticos (69-B, contratos, población), cargar el grafo a Neo4j con su ciclo de solo lectura, encontrar candidatos a campaña con WCC, correr las 5 consultas, armar el mapa por estado, publicar `publico/agregados.json` con su contrato y sus gráficas, sin dominios, RFC ni nombres, y seguir un certificado desde el log de CT hasta el JSON.

**Architecture:**
- `procesamiento/` baja los archivos a `datos/privado/` en la VM, verifica su hash contra un manifiesto versionado, los limpia (las personas físicas se descartan aquí) y carga a Neo4j junto con `senales` y `gob_mx` de Cassandra. Solo entran las filas con nivel «senal».
- `analisis/` corre las 5 consultas (Cypher en Neo4j de solo lectura y CQL en Cassandra como `analista`) y guarda los resultados crudos en `datos/privado/`. Los reportes versionados salen del JSON ya suprimido, nunca de los crudos.
- `analisis/exportar_agregados.py` aplica la supresión, valida contra `publico/agregados.schema.json`, contra los despejes y contra los dominios, RFC y nombres que leyó, y solo entonces escribe el JSON. `analisis/fugas.py` revisa todo archivo versionable antes de que salga de la VM. El ejemplo sintético sale el primer día para que el tablero avance en paralelo.

**Tech Stack:** Python 3.12, uv, httpx, cassandra-driver, neo4j (pasa de dev a dependencias principales), Neo4j 5.26 Community + GDS 2.13, jsonschema, matplotlib (dev), pytest.

**Spec:** `docs/superpowers/specs/2026-11-15-huella-digital-design.md` (§2, §3 etapas 4-5, §5.2, §5.4, §5.5, §5.6b, §5.7, §5.9 y §7). Las fuentes se verificaron el 25-nov (notas sin versionar en `research_notes/Método como plantilla pública 2/`): 69-B al 31-oct-2026, contratos en las rutas `norah`, ComprasMX 2026 por enlace directo. La Tarea 2 las vuelve a medir y deja la evidencia versionada.

## Global Constraints

- **Reparto del trabajo:** Claude hace la plomería. André decide y escribe lo que tiene criterio: la redacción final de las 5 preguntas, el mapa de dependencias, el filtro de contratos de TI, qué cuenta como campaña, la revisión de componentes grandes, los hallazgos, el README analítico y la presentación. Claude da opciones y una recomendación, nunca el texto terminado.
- **Valores esperados:** si un número del plan no coincide con los datos reales, se detiene la tarea y se reporta con evidencia (conteos pasados por `celda` y rutas, nunca filas). Nunca se cambia el código para forzar el número. Los conteos que crecen cada día se escriben como mínimos.
- **Pruebas con entrada y salida:** cada prueba listada por nombre lleva en el plan, antes de empezar su tarea, su entrada y su salida esperada. Las que dependen de una decisión de André se escriben después de esa decisión.
- **Ética (spec §7):** nunca se resuelven ni se visitan los dominios del stream, ni se buscan en servicios de terceros (buscadores, crt.sh, VirusTotal, urlscan, WHOIS). Ningún archivo versionado lleva dominios con señal, RFC ni nombres de proveedores. Los crudos de la 69-B y de los contratos, los CSV limpios y las muestras viven solo en `datos/privado/` de la VM. Se dice «señales» y «candidatos a campaña», nunca fraude. En la 69-B, presunto ≠ definitivo. «Sin presencia web» no indica ilegalidad.
- **Minimización (LFPDPPP, DOF 14-11-2025, art. 12):** las personas físicas (RFC de 13 caracteres) y los identificadores de 14 se descartan al limpiar, no solo al publicar. Ningún RFC de 13 ni su nombre entra a `datos/privado/limpios/`, a Neo4j ni a `consultas.json`. Un contrato de persona física se conserva sin RFC ni nombre (cuenta para el gasto de TI de la dependencia).
- **Unidad:** una señal es un dominio distinto (la clave de `senales.dominio`) con nivel «senal». `senales` tiene una fila por marca, `not_before` y dominio. El mapa, `sin_estado`, `por_servicio` y el KPI de señales cuentan cada dominio una vez. `marcas_por_dia`, la consulta 2 y `por_marca` cuentan el dominio una vez por marca; sus sumas no dan el total, la nota lo dice y esos bloques no publican total.
- **Publicación (spec §5.7):** solo agregados. Un conteo de 1 a 4 sale como `"<5"`. Todo desglose cuyo total se publica en algún lugar (bloque, KPI o reporte versionado) está en `contrato.RELACIONES` y pasa por `grupo`; `despejes` falla si una celda oculta se puede recuperar restando o por un resto forzado. Un monto sale `null` si su celda tiene menos de 5 proveedores distintos. Una tasa, proporción o mediana sale `null` si su conteo publicado no es un entero o si su grupo tiene menos de 5. Cada bloque lleva su nota de método.
- **Compuerta de fuga:** `analisis/fugas.py` recorre todo archivo de texto versionable (todo menos `datos/privado/`, `datos/descargas/` y `.venv/`) contra el patrón de RFC, los RFC y nombres de los CSV limpios, los dominios de `senales` por nombre completo y el vocabulario prohibido. Imprime solo `ruta:línea:tipo`. Los valores ficticios de las pruebas viven en `pruebas/ficticios.py` y son la única excepción. Se corre en la VM antes de copiar cualquier archivo a la Mac; con salida distinta de 0 no se copia ni se hace commit. Todo escritor de `datos/privado/` lanza `ValueError` si la ruta queda fuera (como `escribir_cruce_privado`).
- **Nada privado por pantalla:** ningún CLI imprime dominios con señal, RFC ni nombres de proveedores: imprime conteos y la ruta del archivo privado. Claude no hace `cat`, `head`, `grep` ni consultas ad hoc que devuelvan esas columnas por SSH. Las pruebas de producción (`-m neo4j`, `-m integration`) afirman sobre conteos y booleanos. `cargar` atrapa los errores del driver y reporta etiqueta y número de lote, nunca filas. Las listas de D32 las abre solo André en la VM.
- **Demos y capturas (H62):** ninguna captura, video ni demo en vivo muestra nodos `:Dominio` con `senal = true`, `:Proveedor` ni `:Contrato` con sus propiedades. El grafo se enseña con `infra/neo4j/carga_sintetica.cypher` o con resultados agregados.
- **Niveles (Plan 2):** `nivel` nulo cuenta como «senal». Las filas «mencion» nunca entran al grafo, al WCC ni a un conteo de señales; si se reportan, van en su propio campo. `llaves_senal` no tiene menciones.
- **Regímenes:** las series de señales nunca unen dos regímenes (reglas 0.1.0 → 0.2.0 y 2 → 4 logs, ambos el 9-dic). Las fechas salen de `analisis/regimenes.yaml` (D38), no de literales. `detectado_en` es el `not_before` del certificado, no la hora en que se vio.
- **Plataformas:** las claves de nodo se calculan con `cargar_catalogo().plataformas` (la lista del detector desplegado) vía `deteccion.tokens.partes`. El WCC excluye los certificados con algún SAN en `plataformas.txt` **o en `datos/estaticos/exclusiones_wcc.txt`** (nuevo; solo lo lee `procesamiento.campanas`; Claude lo siembra con sufijos de certificados compartidos de CDN, cada uno con su fuente pública, marcado `# propuesta (D32)`). Un certificado excluido no une dominios, ni por SAN ni por llave (spec §5.4). `plataformas.txt` no se toca en este plan: es la transcripción literal de Nowak 2026, entra en la huella de `detector_version` y está dentro de la imagen de los 4 consumidores.
- **Neo4j:** perfil `analisis`, heap 1 GB, pagecache 512 MB, `mem_limit` 2.5 GB. Escritura solo para cargar (`NEO4J_SOLO_LECTURA= docker compose --profile analisis up -d --wait neo4j`), luego solo lectura (`server.databases.read_only=neo4j`, el mismo comando sin la variable), luego `stop`. Antes de prenderlo, la VM debe tener ≥ 4 GiB disponibles (hoy ~9 GB con la ingesta corriendo). Plan B si GDS falla: el WCC en Python de la Tarea 3.
- **Descargas:** User-Agent `huella-digital-bdnr/0.1 (proyecto academico ITAM)` (`deteccion.feeds.USER_AGENT`), solo los hosts de `HOSTS_OFICIALES`, sin redirecciones fuera de ellos, una descarga a la vez y sin reintentos automáticos. Con 403 o 429 se detiene y se reporta: nunca se cambia el User-Agent ni se agregan cabeceras de navegador, cookies o tokens. Sin correo ni nombre en las peticiones. Cada descarga se agrega a `datos/estaticos/descargas.json` con URL, bytes, sha256 y fecha.
- **Tiempo:** UTC con zona. El driver de Cassandra devuelve fechas sin zona en UTC; las pruebas lo imitan.
- **Ida y vuelta con la VM:** la VM se actualiza con `rsync --delete` (`infra/azure.md` §5), que borra lo que la VM generó y la Mac no tiene. Antes de cada rsync de código (Mac → VM), se corre `analisis.fugas` en la VM y se traen los archivos versionados que generó: `rsync -az -e "ssh -i ~/.ssh/huella_azure" huella@<IP_VM>:proyecto-bdnr/{datos/estaticos/descargas.json,datos/estaticos/emisores.csv,datos/estaticos/dependencias_gobmx.csv,pruebas/resultados,publico} ./` (los que existan). Se revisan con `git status` y se commitean. Nunca se trae `datos/privado/`. Los YAML de André (`revision_componentes.yaml`, `regimenes.yaml`) se escriben en la Mac. Cada step de VM que genera un archivo versionado cierra con «Traer a la Mac: <archivo>».
- **Rama y commits:** rama `analisis` (D26). Todos los commits van **solo con la firma de André** (`butronand-png`): sin `Co-Authored-By` ni atribución a Claude. Push según D21. La VM no tiene `.git`: antes de cada rsync, en la Mac, `test -z "$(git status --porcelain --untracked-files=no)" && git rev-parse HEAD > VERSION_CODIGO` (archivo en `.gitignore`, viaja con el rsync); si el árbol tiene cambios, no se sincroniza.
- **Modelos:** cada tarea dice `Modelo: X, esfuerzo: Y`. Código central (lectores, limpieza, cruces, carga a Neo4j, WCC, supresión, fugas) = Opus 5.5 high y lo audita Fable 5.2 high. Mediciones y redacción = Opus 5.5 medium. Mecánico = Haiku 5.5 low. Tablero = Sonnet 5.5 medium. Nunca Fable 5.1.

## Decisiones de André

Siguen la numeración del Plan 2.

- **D26 (antes de la Tarea 1):** rama `analisis` creada desde `detector-senales` después del commit de la Tarea 8 del Plan 2 (la Tarea 1 mueve funciones de `deteccion/validacion.py`). Ejecución nativa con tres auditorías de Fable 5.2 high (después de las Tareas 4, 6 y 10). Recomendación: sí.
- **D27 (decidida por André el 9-dic):** `butronand-png` solo puede leer `Datos-Mexico/datos-mexico-site` y el repo no permite forks, así que el tablero se construye en el repo privado **`butronand-png/huella-digital-tablero`** (creado el 9-dic). Es una casa **temporal**, con el **mismo stack** del sitio (Next.js 16, React 19, MapLibre, Recharts, Cloudflare vía OpenNext), para pasarlo después a `datos-mexico-site` con pocos cambios. Se despliega en una dirección `workers.dev` de la cuenta de Cloudflare de André; el **subdominio de datosmexico.org va al final** (un registro DNS que agrega un amigo de André con acceso a la zona; pedirlo a más tardar el Mié 16). Si el subdominio no llega, se presenta con la dirección `workers.dev`. Este repo de análisis sigue privado; publicarlo exige antes `analisis.fugas` y la regla de celdas sobre todo el historial (el commit `d22cc01` trae RFC y nombres de empresas).
- **D28 (Tarea 4; decidida por André el 13-dic: la recomendación):** la 69-B trae 85 RFC repetidos en 266 filas (por ejemplo, Definitivo y Sentencia Favorable). Opciones:
  - (a) una relación por fila con sus fechas, y la consulta decide;
  - (b) una situación vigente por RFC: la de la publicación más reciente.
  - (c) ¿Se publica «presunto»? Aparte con su etiqueta, o solo en `datos/privado/`.

  Recomendación: (a) en el grafo, y para la consulta 5 un RFC cuenta como «definitivo» solo si tiene fila Definitivo y no tiene fila Sentencia Favorable ni Desvirtuado. Para (c): aparte, con la nota «presunto no es definitivo». Desvirtuado y Sentencia Favorable no se publican.
- **D29 (Tarea 4; decidida por André el 13-dic: la recomendación):** antes y después de la lista.
  - Fecha del contrato: la de firma está vacía en 13-46 % de las filas. Opciones: solo firma (se pierde la mitad), o firma y si falta inicio. Recomendación: firma, y si falta, inicio, con el porcentaje de cada una en la nota.
  - Fecha de entrada a la lista: publicación de la presunción (primera vez que el SAT exhibe al proveedor), publicación del definitivo en el DOF, o en la página del SAT. Claude reporta cuántos contratos cambian de «antes» a «después» con cada una. Recomendación: definitivo en el DOF.
  - Métricas: publicar las dos por separado («después» = contratos fechados después del listado definitivo; «antes» = contratos fechados antes). Ninguna se describe como falta de la dependencia: la fecha es de firma o, si falta, de inicio, y el listado puede estar impugnado.
- **D30 (Tarea 4; decidida por André el 13-dic: la recomendación, solo título y otra moneda aparte):** filtro de contratos de TI. Claude propone las palabras clave en `datos/estaticos/contratos_ti.yaml`; las partidas son las del spec. André aprueba o corrige la lista. Además:
  - (i) Las palabras se buscan solo en el título (spec §5.4) o también en la descripción. Recomendación: solo título.
  - (ii) Contratos en otra moneda: se excluyen de las sumas y se cuentan aparte, o se convierten con el tipo de cambio FIX de Banxico de la fecha del contrato. Claude reporta cuántos contratos y qué importe quedan fuera. Recomendación: excluir y contar.
- **D31 (Tarea 5):** revisión de `datos/estaticos/dependencias_gobmx.csv`. Claude arma la propuesta; André revisa las filas con propuesta APF o estatal, de mayor a menor número de certificados, hasta cubrir el 80 % de los certificados. El resto queda `propuesta` y cae en «Sin dependencia asignada». **Decidida por André el 13-dic, en dos vueltas:** primero las 16 filas que cubren el 80 %; luego, a pedido suyo, las 82 restantes de la APF y los estados (81 revisadas; `cna.gob.mx` queda fuera por ambigua) y 6 dominios que estaban en «otro» y son de la APF (`aem.gob.mx` queda fuera por ambiguo). Hoja: `docs/revision/2026-12-13-catalogo-gobmx.md`. Total: 103 filas revisadas; las 1,710 «otro» restantes (sobre todo municipios y organismos estatales) siguen `propuesta`.
- **D32 (Tarea 7, solo si pasa):** si algún componente tiene más de 200 dominios con señal, André lo revisa a mano en la VM (solo nombres, sin abrir nada ni buscarlo fuera) y escribe el veredicto (`candidata` o `artefacto`). André también aprueba o corrige la semilla de `exclusiones_wcc.txt`.
- **D33 (Tarea 7):** el spec dice que también es nivel 1 «un subdominio nuevo de un gobierno estatal en `gob_mx`». Eso no es una señal. Opciones: sumarlo al mapa, o publicarlo como capa aparte. Recomendación: capa aparte. También: si el nivel 1 sale casi vacío, ¿se presenta por servicio? Recomendación: sí, con el desglose por servicio que ya trae la Tarea 7.
- **D34 (Tareas 7 a 9):** la redacción final de las 5 preguntas de negocio. Claude deja propuestas que no afirman campañas ni fraude en `analisis/preguntas.yaml`, marcadas `# propuesta`.
- **D35 (Tarea 12):** el ejemplo de trazabilidad. Recomendación: un certificado `gob.mx` real cuyos SANs estén todos bajo `gob.mx` (caso benigno, spec §5.5) para la cadena completa y versionada. La cadena de una señal real se guarda completa solo en `datos/privado/trazabilidad.md`; lo versionado de esa cadena es una tabla `paso | encontrado (sí/no)` más la marca y el día UTC, sin ninguna clave.
- **D36 (decidida por André el 24-nov; la acción es el Jue 10, antes de la Tarea 2):** la VM sigue prendida hasta el 18-dic y André paga los días que falten (~US$4 al día). Al acabarse el crédito, Azure deshabilita la suscripción y apaga la VM (`infra/azure.md` §1): por eso hay que pasar **antes** a pago por uso (recordatorio en su calendario el Jue 10, 10:00). El Jue 10 se revisa en el portal de Azure el saldo y el día estimado en que se acaba; André hace el cambio a más tardar el Sáb 12 y lo confirma con `az account show --query state -o tsv` → `Enabled` y `az vm get-instance-view -g huella-rg -n huella-vm --query "instanceView.statuses[1].displayStatus" -o tsv` → `VM running`. Si el cambio no se logra el Sáb 12, la corrida de respaldo del Lun 14 vale como entrega. Recomendación: sí, y apagar la VM después de la entrega.
- **D37 (Tarea 7):** qué cuenta como candidato a campaña. Opciones:
  - (a) componente con 3 o más dominios de cualquier tipo (una sola señal en un certificado de 3 nombres ya cuenta);
  - (b) componente con 3 o más dominios **con señal**; los SAN sin señal solo sirven de puente;
  - (c) 2 o más con señal.

  Además, `MAX_DOMINIOS_POR_CERT`: un certificado cuyos SANs dan más de esa cantidad de claves distintas se trata como multiinquilino (CDN, WAF o panel), no aporta aristas y se cuenta aparte. Propuesta: 10. Recomendación: (b) y 10.
- **D38 (Tarea 7; pendiente H66):** la serie de señales mezcla reglas 0.1.0 (desde el despliegue del detector, ~3-dic) y 0.2.0 (desde el 9-dic), y 2 logs con 4 logs (los de 2027h2 desde el 9-dic). Opciones: (a) la consulta 2 y `marcas_por_dia` usan solo el régimen 0.2.0; (b) todos los regímenes, cada serie cortada y marcada por régimen; (c) todo junto, sin marca. Recomendación: (b). André confirma en `analisis/regimenes.yaml` las fechas con el `procesado_en` más antiguo de cada log y la hora del despliegue del 9-dic.
- **D39 (Tarea 6; decidida por André el 13-dic: (a)):** el RFC en Neo4j (después de la minimización solo quedan personas morales). Opciones: (a) RFC en claro en `:Proveedor` (el volumen vive solo en la VM); (b) `rfc_hmac` (HMAC-SHA256 con una llave del `.env`) y el RFC en claro solo en `datos/privado/limpios/`. Recomendación: (a) con la regla de demos; (b) cambia la restricción `proveedor_rfc` y sus pruebas.
- **D40 (Tarea 4 Step 7b; decidida por André el 13-dic: (1), cifra nacional sin filtro de TI y el nulo de TI):** alcance del entregable 3. La verificación del 25-nov dio, para 2023-2026 y sin filtro de TI, a lo más 26 RFC definitivos y 38 contratos en todo el país, todos anteriores al listado. Opciones: (1) cifra nacional, sin filtro de TI y sin desglose por dependencia, por situación y momento, solo donde haya 5 o más proveedores; (2) lo mismo por ramo; (3) resultado nulo documentado. La supresión no se relaja en ninguna. Recomendación: (1), con la frase fija «menos de 5 proveedores; no se publica el monto» para lo que no pase.
- **D41 (Tarea 10):** ¿se publica en `agregados.json` la precisión en K del detector (reporte de la Tarea 8 del Plan 2, con su intervalo de Wilson)? Recomendación: sí; sin etiquetas suficientes el bloque es `null` y la nota dice «precisión no medida».

## Calendario (propuesta)

La entrega final es el **viernes 18-dic** (presentación, repo y README). La carga y el export finales van el **16-dic**; el 17 y el 18 quedan para el README y la presentación.

| Día | Claude | André |
|---|---|---|
| Mié 9 | — | Revisar el plan; D26 |
| Jue 10 | Plan 2: commit de su Tarea 8 y reporte de 24 h (~16:25Z). Tareas 1 y 2 (en paralelo). Plan del tablero | Cambio a pago por uso (**D36**); Plan 2 Task 8 Step 4; leer la propuesta de D28-D30 |
| Vie 11 | Tareas 3 y 4 (en paralelo); auditoría de Fable de 3 y 4 | D28, D29, D30; Plan 2 Task 9 |
| Sáb 12 | Tarea 4 Step 7b (conteo de D40); semilla de la Tarea 5; Tarea 6 (código y ensayo en la VM); Tarea 11 | Pago por uso confirmado (D36, a más tardar hoy); D40; empezar D31 |
| Dom 13 | Cierre de la Tarea 6 y su auditoría; Tarea 7; Tarea 10a; **hito: primera corrida parcial** | D31 a más tardar hoy; D32, D37, D38 |
| Lun 14 | Tarea 8; **corrida de respaldo completa** y ensayo de trazabilidad | D33; D34 para las preguntas 1 a 4; borrador de hallazgos 1 a 3 |
| Mar 15 | Tareas 9 y 10b; Tarea 14 con el ejemplo | D34 para la pregunta 5; D41 |
| Mié 16 | Auditoría de la Tarea 10; Tarea 12 completa (carga, consultas, export, trazabilidad, apagado); Tarea 14 con el JSON real | Revisar los agregados; D35 |
| Jue 17 | Tarea 13 (plomería del README) | Hallazgos, README analítico, presentación |
| Vie 18 | Revisión final de la rama | Entrega |

**Tablero** (plan aparte, Sonnet 5.5 medium): su plan se escribe el Jue 10; página con `agregados.ejemplo.json` del Jue 10 al Dom 13; datos reales del respaldo el Lun 14; datos finales el Mié 16; Jue 17, prueba de fuga del sitio y ensayo de la demo local.

**Hitos de control.**
- Dom 13: primera corrida parcial de punta a punta (carga, consultas 1 a 3, mapa y export con la Tarea 10a a `datos/privado/agregados-ensayo.json` con `consulta_4` y `consulta_5` vacías; `validar` → `[]` con datos reales).
- Lun 14: corrida de respaldo completa (Task 12 Step 3 con lo que exista); `agregados.json` válido copiado a la Mac antes de que se acabe el crédito.

**Lista de corte** (en este orden, si un hito se pasa un día; **[André]** aprueba el orden): 1) Tarea 11, se cita el p90 del 22-nov; 2) trazabilidad de la señal, queda solo la de `gob.mx`; 3) segunda descarga del 16-dic, se usa la del 10-dic; 4) GDS, se usa `motor="python"`; 5) D31 solo para las dependencias APF con contratos de TI; 6) consulta 5 solo con la fila nacional. Nunca se cortan: supresión, despejes y prueba de fuga, ciclo de solo lectura, consultas 1 a 4, mapa y las gráficas de la Tarea 14 (respaldo del tablero).

En paralelo: 1 ∥ 2; 3 ∥ 4 ∥ 11; 8 ∥ 9 (si hay tiempo, pero el orden de riesgo es 7 → 8 → 9). La Tarea 5 requiere la 4 (Step 7).

## Review Focus

1. **Menciones o filas con `nivel` nulo mal contadas.** Una fila 0.1.0 con `nivel` nulo es señal; una «mencion» no entra a ningún conteo ni al grafo. Lo prueban la Tarea 3 (`test_nivel_nulo_es_senal_y_mencion_se_separa`), la Tarea 6 (`test_armar_grafo_solo_senales_no_menciones`) y la Tarea 7 (`test_mapa_excluye_menciones`, `test_mapa_dominio_con_dos_marcas_cuenta_una_vez`).
2. **Un certificado de plataforma, de CDN o con miles de SANs arma un componente gigante, o un certificado multi-SAN infla las campañas.** Lo prueban la Tarea 3 (`test_cert_de_plataforma_no_une_dominios`, `test_cert_de_cdn_en_exclusiones_no_une_dominios`, `test_cert_multiinquilino_no_une`, `test_llave_de_cert_de_plataforma_no_une`, `test_cert_con_5000_sans_da_aristas_en_estrella`) y la Tarea 7 (`test_un_dominio_con_senal_y_dos_san_sin_senal_no_es_campana`, `test_segundo_componente_mayor_de_200_tambien_bloquea`, `test_veredicto_artefacto_excluye_el_componente`).
3. **Filas sucias en las fuentes** (cp1252, saltos de línea dentro de comillas, columnas repetidas, partidas con coma, firma vacía, montos en USD, fechas con rango, número de Excel o año `206`, RFC `XXXXXXXXXXXX`, archivo que cambió en el servidor) y **personas físicas que llegan a los limpios**. Lo prueban la Tarea 2 (`test_verificar_rechaza_archivo_distinto_al_manifiesto`) y la Tarea 4 (`test_campo_con_salto_de_linea`, `test_partida_multiple_se_separa`, `test_firma_vacia_usa_inicio`, `test_usd_no_se_suma`, `test_fechas_sucias_de_la_69b`, `test_rfc_suprimido_se_excluye`, `test_limpios_no_traen_rfc_de_13`).
4. **Una celda chica se despeja por otro lado** (la resta de un total en otro bloque, un resto forzado, un monto nacional menos los demás, la tasa por habitante de una celda «x», la mediana de una sola campaña). Lo prueban la Tarea 1 (`test_grupo_resto_forzado`, `test_fila_nivel1_nivel2_total_suprime_complementaria`, `test_monto_complementario_con_total_nacional`, `test_tasa_nula_si_la_celda_es_x`, `test_mediana_nula_con_menos_de_5`) y la Tarea 10 (`test_ninguna_celda_se_despeja`).
5. **Se cuela un dominio, un RFC, un nombre o una palabra de acusación a un archivo versionado** (el JSON, un reporte, una nota, la trazabilidad, el README). El export y la compuerta deben fallar y no escribir ni copiar nada, sin quedar abiertos si faltan los prohibidos. Lo prueban la Tarea 1 (`test_reporte_con_dominio_rfc_o_nombre_falla`, `test_validar_rechaza_fraude_y_campana_sin_candidato`), la Tarea 10 (`test_export_falla_si_se_cuela_dominio_rfc_o_nombre`, `test_export_falla_con_prohibidos_vacios`) y la Tarea 12 (`test_trazabilidad_redacta_senal`).
6. **Series que mezclan regímenes del detector** y leen como alza de suplantación. Lo prueban la Tarea 7 (`test_serie_no_mezcla_regimenes`, `test_consulta_3_no_mezcla_regimenes`).

---

## Estructura de archivos

```
analisis/
  __init__.py
  supresion.py           celda, grupo, fila, monto, montos, tasa, proporcion, wilson (movidos de deteccion/validacion.py)
  contrato.py            VERSION_CONTRATO, RELACIONES, despejes, VOCABULARIO_PROHIBIDO, validar
  fugas.py               revisar_texto y CLI que recorre los archivos versionables
  consultas.cypher       bloques con nombre: proyección de campañas, consultas 1, 3, 4 y 5 (4 y 5 agregan en Cypher)
  consultas.cql          consulta 2 y denominador de la 3
  consultas.py           Resultados, las 5 consultas, sus oráculos en Python y el CLI que las corre
  estados.py             mapa por estado (niveles 1 y 2) y desglose por servicio
  exportar_agregados.py  arma publico/agregados.json, lo valida y lo escribe
  graficas.py            SVG desde publico/agregados.json
  trazabilidad.py        sigue un certificado del log de CT al JSON
  preguntas.yaml         las 5 preguntas (propuesta; D34)
  regimenes.yaml         regímenes del detector y sus fechas (D38)
  revision_componentes.yaml   veredictos de André sobre componentes de más de 200 (D32)
procesamiento/
  __init__.py
  descargas.py           FUENTES, HOSTS_OFICIALES, descargar, manifiesto, verificación y ultima
  estaticos.py           cargar_poblacion, cargar_filtro_ti, cargar_dependencias
  limpieza.py            69-B y contratos de TI → datos/privado/limpios/ (sin personas físicas)
  senales.py             lector ancho de senales y gob_mx; cobertura desde conteos_bucket; limpiar
  campanas.py            aristas con exclusiones y componentes (union-find)
  emisores.py            issuer_cn → organización y nombre público, desde gob_mx y entradas
  semilla_dependencias.py   propuesta de dependencias_gobmx.csv
  cargar_neo4j.py        Grafo, armar_grafo, cargar, borrar_modelo; CLI de la carga
publico/
  agregados.schema.json  contrato (JSON Schema 2020-12), versionado
  agregados.ejemplo.json ejemplo sintético para el tablero
  CONTRATO.md            lista de campos, reglas y versión
  agregados.json         el real (Tarea 12)
  graficas/*.svg         una por bloque (Tarea 14)
datos/estaticos/
  descargas.json         manifiesto: una entrada por descarga (url, bytes, sha256, fecha)
  poblacion_censo2020.csv   32 entidades (INEGI)
  contratos_ti.yaml      partidas del spec + palabras clave + usar_descripcion (D30)
  dependencias_gobmx.csv dominio → clave de institución (D31)
  emisores.csv           issuer_cn,organizacion,nombre_publico
  exclusiones_wcc.txt    sufijos de certificados compartidos de CDN (D32)
docs/investigacion/2026-12-10-fuentes-etapa-4.md   evidencia de la medición de fuentes (Tarea 2)
VERSION_CODIGO           SHA del código sincronizado (en .gitignore)
pruebas/ficticios.py     RFC, nombres y dominios inventados de las pruebas
pruebas/carga/latencia_puntual.py
pruebas/unit/test_supresion.py, test_contrato.py, test_fugas.py, test_descargas.py, test_limpieza.py,
  test_senales_lector.py, test_campanas.py, test_estaticos.py, test_cargar_neo4j.py, test_consultas.py,
  test_estados.py, test_exportar.py, test_graficas.py, test_latencia.py, test_trazabilidad.py
pruebas/integracion_neo4j/test_modelo.py, test_consultas_neo4j.py
pruebas/fixtures/estaticos/lista69b_mini.csv, contratos_mini.csv   (sintéticos, cp1252)
```

Las pruebas usan los valores de `pruebas/ficticios.py` (`AAA010101AA1`, `PROVEEDOR FICTICIO UNO`, `zq1banco.com`), nunca datos reales. Ni `ingesta/` ni `deteccion/detector.py` importan `analisis/` ni `procesamiento/`: el Dockerfile del consumidor no los copia.

---

### Task 1: contrato de `agregados.json`, ejemplo sintético, supresión compartida y compuerta de fuga

Modelo: Opus 5.5, esfuerzo high (supresión, despejes y fugas); medium (contrato y `CONTRATO.md`). Jue 10. En paralelo con la Tarea 2. Requiere el commit de la Tarea 8 del Plan 2.

**Files:**
- Create: `analisis/__init__.py`, `analisis/supresion.py`, `analisis/contrato.py`, `analisis/fugas.py`, `pruebas/ficticios.py`, `publico/agregados.schema.json`, `publico/agregados.ejemplo.json`, `publico/CONTRATO.md`
- Modify: `deteccion/validacion.py` y `deteccion/tasa_base.py` (importan de `analisis.supresion`), `pyproject.toml` (`uv add jsonschema`), `.gitignore` (`VERSION_CODIGO`)
- Test: `pruebas/unit/test_supresion.py`, `pruebas/unit/test_contrato.py`, `pruebas/unit/test_fugas.py`

**Interfaces:**
- Consumes: nada nuevo.
- Produces (`supresion.py`, sin importar nada de `deteccion` ni de `ingesta`):
  - `CELDA_MINIMA = 5`, `MINIMO_MEDIANA = 5`, `Z_95`, `wilson`; `Conteo = int | str`.
  - `celda(n: int) -> Conteo`: `n` si es 0 o ≥ 5; si no, `"<5"`.
  - `grupo(valores: Mapping[str, int]) -> dict[str, Conteo]`: como `_grupo`, y además oculta otra celda (`"x"`) mientras `despejes` encuentre un resto forzado; si no puede, el desglose se agrupa en «otras».
  - `fila(nivel1: int, nivel2: int, pob: int) -> dict`: `grupo` aplicado a `nivel1` y `nivel2` con `total` publicado; `por_100k` con `tasa`.
  - `monto(importe: Decimal, proveedores: int) -> float | None`: `None` si `proveedores < 5`. `montos(importes: Mapping[str, tuple[Decimal, int]]) -> dict[str, float | None]`: si un solo monto queda `null` y se publica el total, el menor de los demás también.
  - `tasa(publicado: Conteo, n: int, base: int, por: int = 100_000) -> float | None`: `None` si `publicado` no es un entero o `base == 0`; 2 decimales.
  - `mediana_publicable(valores: Sequence[float]) -> float | None`: `None` con menos de `MINIMO_MEDIANA`.
  - `proporcion(en: int, de: int, *celdas: Conteo) -> tuple[float, float, float] | None`: nueva firma numérica; reemplaza a `_proporcion`.
- Produces (`contrato.py`):
  - `VERSION_CONTRATO = "1.0.0"`, `ESQUEMA = RAIZ/"publico"/"agregados.schema.json"`.
  - `RELACIONES`: ruta del total → rutas de sus partes (por fila `estados.filas[i].total = nivel1 + nivel2`; entidades más `sin_estado` frente al KPI de señales; rangos de campañas frente a `consulta_1.total`; consulta 3 por CA, consulta 4 por dependencia, `por_servicio` y `gobmx_estatal` frente a sus totales; `consulta_5` nacional frente a las dependencias, para `contratos` y `monto_mxn`).
  - `despejes(doc) -> list[str]`: falla si en una relación (1) queda una sola parte oculta (`"<5"`, `"x"` o `null`) con el total visible; (2) el resto de las ocultas es forzado (k celdas `"<5"` con resto k o 4k; una `"<5"` y una `"x"` con resto ≤ 6, o con resto que solo cabe si `"x"` es la menor de las visibles); (3) hay una tasa, proporción, monto o mediana visible cuyo propio conteo está oculto.
  - `VOCABULARIO_PROHIBIDO` (sin acentos ni mayúsculas): `fraude`, `fraudulent`, `estafa`, `delito`, `culpable`, `sitio malicioso`, `phishing confirmado`, `campaña confirmada`, `señal confirmada`, `falla de debida diligencia`; «campaña(s)» solo vale precedida de «candidato(s) a»; las frases que niegan («no es fraude confirmado») van en una lista de excepciones exactas.
  - `validar(doc: dict, prohibidos: Prohibidos | None = None, vocabulario: Mapping[str, frozenset[str]] | None = None) -> list[str]`: esquema, `despejes`, patrones, `prohibidos`, vocabulario prohibido y vocabulario cerrado (`marca` ∈ catálogo; `ca` ∈ `nombre_publico` de `emisores.csv` u «Otras»; `dependencia` y `siglas` ∈ `dependencias_gobmx.csv` revisadas o instituciones compradoras; `cve` ∈ `estados.yaml`; `servicio` ∈ `reglas.yaml`). Con `sintetico: false`, rechaza cualquier cadena que contenga «sintético» o «de ejemplo». Lista vacía = publicable.
- Produces (`fugas.py`): `revisar_texto(texto: str, prohibidos: Prohibidos) -> list[str]` y el CLI `python -m analisis.fugas --raiz . --limpios datos/privado/limpios` (sale con 1 si encuentra algo; imprime solo `ruta:línea:tipo`).

**El contrato** (`agregados.schema.json`). Claves de primer nivel, todas obligatorias:
- `version` (= `VERSION_CONTRATO`), `sintetico` (bool), `generado` (fecha-hora UTC), `fuente_commit` (40 hexadecimales).
- `regimenes[{id, desde, hasta, detector_version, logs: entero, niveles}]` (un régimen por combinación de reglas y logs), `ventana_gob_mx {desde, hasta, zona: "UTC"}` y `fuentes[{id, nombre, corte, descargado, sha256}]` (69-B y contratos, por nombre, sin URL).
- `notas[{id, texto}]` (una por bloque) y `preguntas{"1".."5": texto}`.
- `kpis[{id, nombre, valor, unidad}]`: señales (dominios distintos, conteo), `menciones` aparte, `faltantes`, `parse_errors` y `entradas` (enteros sin suprimir: métricas operativas, no casos) y `celdas_ocultas_pct` por bloque.
- `validacion {precision_en_k, ic95_bajo, ic95_alto, k, etiquetadas, fecha, detector_version} | null` (D41).
- `marcas_por_dia {tiempos[{t, regimen, completa}], series[{id, nombre, puntos[conteo]}]}`.
- `consulta_1 {total, por_tamano[{rango, n}], por_marca[{marca, n, mediana_dominios: número|null, mediana_duracion_dias: número|null}], componente_mayor: conteo, excluidos_por_revision: conteo, revisado_a_mano}`.
- `consulta_2 {semanas[{t, regimen, completa}], series[{id, nombre, puntos[conteo]}]}`.
- `consulta_3 [{regimen, ca, senales: conteo, entradas: entero, por_millon: número|null}]`.
- `consulta_4 [{dependencia, siglas, subdominios: conteo, contratos_ti: conteo, proveedores_ti: conteo, monto_ti_mxn: número|null}]`.
- `consulta_5 [{dependencia, situacion: "definitivo"|"presunto", momento: "despues"|"antes"|"sin_fecha", contratos: conteo, proveedores: conteo, monto_mxn: número|null, proporcion_gasto_ti: número|null}]`: admite un solo renglón nacional (D40); `momento: "despues"` con `contratos: 0` se publica como 0, no se omite.
- `estados {fuente_poblacion, filas[{cve, nombre, nivel1: conteo, nivel2: conteo, total: conteo, por_100k: número|null}], sin_estado: conteo, por_servicio[{servicio, n}], gobmx_estatal[{cve, n}]}`.
- `$defs.conteo`: `oneOf [{const: 0}, {type: integer, minimum: 5}, {enum: ["<5", "x"]}]`. Ningún conteo de casos existe fuera de `$defs.conteo`.

`CONTRATO.md` lista cada campo con su tipo, su origen y su nota, explica `"<5"`, `"x"` y los `null`, define `nivel1` (atribución por dominio oficial estatal imitado) y `nivel2` (atribución textual), dice que «el mapa dice a qué estado apuntan las señales, no desde dónde operan ni dónde hay víctimas» y que «el tablero no publica un archivo con `sintetico: true`». Las fuentes se citan por nombre («Fuente: INEGI, Censo de Población y Vivienda 2020»), nunca por URL ni por ruta de archivo: el patrón de dominios solo deja pasar el literal `gob.mx` y `*.gob.mx`; cualquier otro nombre bajo `gob.mx` es fuga.

- [ ] **Step 1: Pruebas que fallan** en `test_supresion.py`:

```python
def test_celda_suprime_de_1_a_4():
    assert [celda(n) for n in (0, 1, 4, 5)] == [0, "<5", "<5", 5]

def test_grupo_suprime_complementaria():
    assert grupo({"a": 3, "b": 7, "c": 20}) == {"a": "<5", "b": "x", "c": 20}
    assert grupo({"a": 3, "b": 2, "c": 20}) == {"a": "<5", "b": "<5", "c": 20}

def test_grupo_resto_forzado():
    for v in ({"a": 1, "b": 1, "c": 20}, {"a": 4, "b": 4, "c": 20}):
        assert list(grupo(v).values()).count("x") == 1

def test_fila_nivel1_nivel2_total_suprime_complementaria():
    assert fila(3, 20, 1_000_000) == {"nivel1": "<5", "nivel2": "x", "total": 23, "por_100k": 2.3}
    assert fila(2, 1, 1_000_000)["total"] == "<5" and fila(2, 1, 1_000_000)["por_100k"] is None

def test_monto_nulo_con_menos_de_5_proveedores():
    assert monto(Decimal("1000000.50"), 4) is None
    assert monto(Decimal("1000000.50"), 5) == 1000000.5

def test_tasa_nula_si_la_celda_es_x():
    assert tasa("<5", 3, 9_209_944) is None and tasa("x", 7, 9_209_944) is None
    assert tasa(0, 0, 9_209_944) == 0.0 and tasa(46, 46, 9_209_944) == 0.5
```

  Además: `test_mediana_nula_con_menos_de_5` (`mediana_publicable([1.0]*4) is None`); `test_monto_complementario_con_total_nacional` (`montos({"00": (100, 9), "A": (60, 6), "B": (30, 3), "C": (10, 5)})` → `B` y `C` en `None` aunque `C` tenga 5 proveedores, porque `B` sola se despejaría del nacional; `A` queda en 60.0); `test_supresion_no_importa_deteccion` (en un subproceso, tras `import analisis.supresion`, `"deteccion" not in sys.modules`).

  En `test_contrato.py`:
  - `test_ejemplo_sintetico_es_valido`: `validar(json.loads(EJEMPLO.read_text())) == []` y `doc["sintetico"] is True`.
  - `test_esquema_rechaza_conteo_3`: el ejemplo con `consulta_1.total = 3` da un error que nombra `consulta_1`.
  - `test_validar_detecta_dominio_rfc_y_prohibidos`: una nota con `zq1banco.com`, otra con `AAA010101AA1` y una dependencia `PROVEEDOR FICTICIO UNO` (en `prohibidos`) dan 3 problemas; una nota con «subdominios *.gob.mx» da 0; una con `sat.gob.mx` da 1.
  - `test_nota_con_nombre_de_archivo_falla` (`agregados.json` en una nota → 1 problema).
  - `test_validar_rechaza_fraude_y_campana_sin_candidato` («campaña de fraude» → 2 problemas; «candidatos a campaña» y «no es fraude confirmado» → 0).
  - `test_ca_fuera_del_vocabulario_falla`; `test_ejemplo_no_nombra_ca_ni_dependencias_reales`; `test_real_no_trae_rastros_del_ejemplo`; `test_ninguna_celda_se_despeja_en_el_ejemplo`.

  En `test_fugas.py`: `test_reporte_con_dominio_rfc_o_nombre_falla`; `test_ficticios_no_cuentan`; `test_escritor_privado_rechaza_ruta_fuera_de_privado`; `test_fugas_no_imprime_el_valor`.
- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest pruebas/unit/test_supresion.py pruebas/unit/test_contrato.py pruebas/unit/test_fugas.py -v` → `ModuleNotFoundError: analisis`.
- [ ] **Step 3: Implementar** `supresion.py`, `contrato.py` y `fugas.py`. Patrones (sin distinguir mayúsculas): dominio `\b[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}\b`, que ignora exactamente `gob.mx` y `*.gob.mx`; RFC `\b[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}\b`. `prohibidos` por palabra completa tras normalizar (sin acentos, espacios colapsados); un nombre de menos de 6 caracteres solo coincide con la cadena entera. Recorre todas las cadenas del documento, claves incluidas.
- [ ] **Step 4: Escribir el esquema, `CONTRATO.md` y el ejemplo.** El ejemplo lleva las 20 marcas del catálogo, las 32 entidades, 2 regímenes y 3 semanas (una parcial), al menos una celda `"<5"`, una `"x"` y un `null` en cada bloque que los admite, y `preguntas` con las propuestas de la Tarea 7 marcadas «(propuesta)». No pone cifras inventadas junto a organizaciones reales: `consulta_3` usa «CA de ejemplo A…E»; `consulta_4` y `consulta_5` usan «Dependencia de ejemplo 1…8» con siglas `EJ1…`; marcas y entidades conservan sus ids (el tablero los necesita), pero cada `nombre` termina en « (sintético)» y la primera nota es «DATOS SINTÉTICOS: ninguna cifra de este archivo es real».
- [ ] **Step 5: Mover** a `analisis/supresion.py`: `CELDA_MINIMA`, `_celda`, `_grupo`, `_proporcion`, `wilson`, `Z_95`, `_SUPRIMIDA` y `MINIMO_MEDIANA`. `deteccion.validacion` y `deteccion.tasa_base` hacen `from analisis.supresion import ...` (las pruebas siguen importando `wilson` y `CELDA_MINIMA` desde `deteccion`). El formato queda en `validacion` como `_texto_proporcion(p) -> tuple[str, str]`, que da `("—", "—")` con `None`. Las llamadas de `validacion` pasan a `str(celda(n))` y cambian `c.isdigit()` por `isinstance(c, int)`. Si la regla de resto forzado cambia un assert de `test_validacion.py`, se reporta en la parada (es un arreglo de privacidad), no se fuerza.
- [ ] **Step 6: Correr.** `uv run pytest -q` → todo pasa, incluidas `test_validacion.py` y `test_tasa_base.py`. `uv run python -m analisis.fugas --raiz . --limpios /no/existe` → reporta solo `docs/investigacion/2026-11-15-lectura-papers.md` (se limpia en la Tarea 13) y lo que haya en reportes viejos; la lista se anota en la parada.
- [ ] **Step 7: Commit.** `feat: contrato de agregados.json, ejemplo sintético, supresión compartida y compuerta de fuga`

### Task 2: descargas con manifiesto y tabla de población

Modelo: Opus 5.5, esfuerzo high. Jue 10. En paralelo con la Tarea 1. Requiere D36 revisada.

**Files:**
- Create: `procesamiento/__init__.py`, `procesamiento/descargas.py`, `procesamiento/estaticos.py`, `datos/estaticos/descargas.json`, `datos/estaticos/poblacion_censo2020.csv`, `docs/investigacion/2026-12-10-fuentes-etapa-4.md` (por fuente: URL, página oficial, fecha y hora, bytes, sha256, codificación, columnas y conteos; sin RFC ni nombres)
- Modify: `datos/estaticos/FUENTES.md` (filas de 69-B, contratos 2023-2026, INEGI y directorio de gob.mx)
- Test: `pruebas/unit/test_descargas.py`, `pruebas/unit/test_estaticos.py`

**Interfaces:**
- Consumes: `deteccion.feeds.USER_AGENT`, el patrón de `deteccion.feeds.descargar` (cliente httpx inyectable).
- Produces:
  - `Fuente(nombre: str, url: str, archivo: str, pagina_oficial: str, sha256_fijo: str | None = None, md5_cabecera: bool = False, columnas: int | None = None, codificacion: str = "cp1252")`.
  - `FUENTES: dict[str, Fuente]` con `69b`, `contratos_2023`, `contratos_2024`, `contratos_2025`, `contratos_2026`, `censo2020`, `directorio_gobmx` (el JS de `deteccion/extraer_oficiales.py`). `HOSTS_OFICIALES` = los hosts de `FUENTES` más `www.gob.mx`.
  - `Descarga(nombre: str, url: str, archivo: str, bytes: int, sha256: str, fecha: str)`.
  - `descargar(f: Fuente, directorio: Path, cliente: httpx.Client, ahora: datetime) -> Descarga`: GET en streaming; rechaza un host fuera de `HOSTS_OFICIALES` y una redirección fuera de ellos; lanza `DescargaInvalida` si falla una verificación; con 403 o 429 lanza `DescargaRechazada` sin reintentar.
  - `registrar(manifiesto: Path, d: Descarga) -> None`: agrega una entrada por descarga, sin reemplazar. `verificar(ruta: Path, nombre: str, manifiesto: Path = MANIFIESTO) -> None` busca por `archivo` y lanza `ArchivoCambiado`. `ultima(nombre: str, manifiesto: Path = MANIFIESTO) -> Descarga` da la más reciente.
  - `cargar_poblacion(ruta: Path = POBLACION) -> dict[str, int]` (clave INEGI → habitantes).
  - CLI: `--todas`, `--fuente NOMBRE` y `--registrar ARCHIVO --fuente NOMBRE` (para un archivo bajado a mano; mismo manifiesto y hash).

**Fuentes** (verificadas el 25-nov; se vuelven a medir aquí):
- `69b`: `https://wu1agsprosta001.blob.core.windows.net/agsc-publicaciones/Datos_abiertos/Documents_AGAFF/Listado_completo_69-B.csv`. Se compara el MD5 del cuerpo con `Content-MD5`.
- Contratos: base `https://upcp-cnetservicios.buengobierno.gob.mx/norah/documentos/recursos/lck/expedientes/obtener/` + `Contratos_CompraNet_2023.csv`, `Contratos_CompraNet_2024.csv`, `Contratos_ComprasMX_2025.csv`, `Contratos_ComprasMX_2026.csv`. `columnas=73`: se revisa el encabezado. HEAD da 403 y no hay ETag: los archivos cambian en el servidor, así que no hay hash fijo; el manifiesto guarda el de cada descarga. Estas rutas se confirmaron por GET directo, no leyéndolas en la página oficial (el listado de ComprasMX va detrás de reCAPTCHA): lo confirma André en el Step 4b.
- `censo2020`: `https://www.inegi.org.mx/contenidos/programas/ccpv/2020/tabulados/cpv2020_b_eum_01_poblacion.xlsx`, `sha256_fijo = "387965e04fa3aa0494fdd35a6e6fd16f2da02f35a87289955f2f9df8a6c5f39d"`. Solo se verifica; la tabla de 32 filas se versiona.

- [ ] **Step 1: Pruebas que fallan** (con `httpx.MockTransport`):
  - `test_descarga_manda_user_agent_honesto`; `test_69b_con_md5_distinto_falla`; `test_contratos_con_72_columnas_falla`; `test_censo_con_hash_distinto_falla`; `test_descarga_queda_en_el_manifiesto` (bytes, sha256 y fecha; dos descargas dan dos entradas); `test_verificar_rechaza_archivo_distinto_al_manifiesto`; `test_ultima_da_la_mas_reciente`; `test_fuentes_solo_hosts_oficiales`; `test_redireccion_fuera_de_la_lista_falla`; `test_403_no_reintenta_con_otro_agente` (una sola petición, mismo User-Agent).
  - `test_poblacion_32_entidades_suma_126014024`: también revisa que las claves sean las de `estados.yaml` y los testigos `p["09"] == 9_209_944`, `p["15"] == 16_992_418`, `p["06"] == 731_391`.
- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest pruebas/unit/test_descargas.py pruebas/unit/test_estaticos.py -v` → `ModuleNotFoundError: procesamiento`.
- [ ] **Step 3: Implementar** los dos módulos. `--todas` escribe en `datos/privado/descargas/<nombre>/<AAAA-MM-DD>-<archivo>`.
- [ ] **Step 4: Bajar solo el censo en la Mac** (`uv run python -m procesamiento.descargas --fuente censo2020`) y comprobar su sha256. Transcribir de ese xlsx la población total de las 32 entidades a `poblacion_censo2020.csv` (`cve_ent,nombre,pob_2020`; lectura con `uv run --with openpyxl python`; `openpyxl` no entra a las dependencias). `uv run pytest -q` → todo pasa.
- [ ] **Step 4b [André]:** abre en su navegador la página de datos abiertos de ComprasMX y la del SAT, confirma que los enlaces de descarga que muestran son los de `FUENTES` y anota página y fecha en `FUENTES.md`. Si el portal entrega los CSV solo tras el reCAPTCHA, André baja los cuatro a mano y entran con `--registrar`.
- [ ] **Step 5: Descargar en la VM** (rsync del código antes). `~/.local/bin/uv run python -m procesamiento.descargas --todas`. Esperado: 69-B ~4.9 MB con MD5 correcto; contratos 2023-2026 entre 110 y 190 MB cada uno; INEGI con su sha256; directorio de gob.mx en el manifiesto. Escribir `docs/investigacion/2026-12-10-fuentes-etapa-4.md`. Traer a la Mac: `datos/estaticos/descargas.json`.
- [ ] **Step 6: `FUENTES.md`**: URL, página oficial, fecha, licencia (INEGI: términos de libre uso, con la cita; contratos 2023-2026: información pública de libre uso con cita de la fuente, LGTAIP, DOF 20-03-2025, art. 3, fr. VIII, inciso j; la CC BY 4.0 de datos.gob.mx cubre solo el histórico 2010-2022, que este plan no usa; 69-B: datos abiertos del SAT) y la nota «el manifiesto fija el sha256 de cada corrida».
- [ ] **Step 7: Commit.** `feat: descargas de 69-B, contratos y población con manifiesto de hashes`

### Task 3: lectura de `senales` y `gob_mx`, limpieza del stream, cobertura y aristas de campañas

Modelo: Opus 5.5, esfuerzo high. Vie 11. En paralelo con las Tareas 4 y 11. Al cerrar la 4, **auditoría de Fable 5.2 high** de las Tareas 3 y 4.

**Files:**
- Create: `procesamiento/senales.py`, `procesamiento/campanas.py`, `datos/estaticos/exclusiones_wcc.txt` (semilla `# propuesta (D32)`, cada sufijo con su fuente)
- Modify: `datos/estaticos/FUENTES.md` (fila de `exclusiones_wcc.txt`)
- Test: `pruebas/unit/test_senales_lector.py`, `pruebas/unit/test_campanas.py`

**Interfaces:**
- Consumes: `deteccion.validacion.clave_del_dominio(nombre, plataformas)`, `deteccion.tokens.partes`, `deteccion.catalogo.cargar_catalogo().plataformas`, `ingesta.dominios.normalizar_san`.
- Produces:
  - `SenalCompleta(marca, detectado_en, dominio, tbs_sha256: bytes, spki_sha256: bytes | None, score, evidencia: dict[str, int], detector_version, sans: tuple[str, ...], issuer_cn, validation_type, not_before, not_after, log_id, idx, estado: str | None, nivel_atribucion: int, nivel: str)`.
  - `leer_senales_completas(sesion, marcas: Iterable[str], desde: datetime | None = None, hasta: datetime | None = None) -> list[SenalCompleta]`: una consulta por partición de marca; `nivel` nulo → `"senal"`; SANs normalizados con `normalizar_san`.
  - `separar(filas: Iterable[SenalCompleta]) -> tuple[list[SenalCompleta], list[SenalCompleta]]`: (señales, menciones).
  - `Limpieza(filas: int, por_nivel: Counter, por_version: Counter, duplicados_tbs: int, san_descartados: int, fechas_invalidas: int, certs_plataforma: int, certs_multiinquilino: int)` y `limpiar(filas) -> tuple[list[SenalCompleta], Limpieza]`: colapsa por `tbs_sha256` (dos marcas pueden repetir el certificado; para las aristas), descarta SAN que `normalizar_san` rechaza y filas con `not_after < not_before`, y cuenta cada cosa.
  - `CertGobMx(dominio_registrado, fqdn, tbs_sha256, sans, not_before, not_after, issuer_dn, issuer_cn, validation_type, log_id, idx, log_timestamp)` y `leer_gob_mx(sesion, desde: datetime | None = None) -> list[CertGobMx]` (tabla chica: lectura completa con `fetch_size=1000`).
  - `Cobertura(buckets: int, esperados: int, faltantes: int, parse_errors: int, por_emisor_log: Counter[tuple[str, str, str]])` (`(log, organización, tipo)`, tal como viene de `por_emisor_tipo` por partición) y `cobertura(sesion, logs: Iterable[str], desde: datetime, hasta: datetime) -> Cobertura` desde `conteos_bucket` (filtra por `ts_min`).
  - `Arista(a: str, b: str, motivo: Literal["cert", "llave"])`.
  - `aristas(senales: Iterable[SenalCompleta], plataformas: frozenset[str], exclusiones: frozenset[str], max_por_cert: int | None = MAX_DOMINIOS_POR_CERT) -> tuple[list[Arista], Counter[str]]`: aristas y certificados excluidos por motivo (`plataforma`, `exclusion`, `multiinquilino`).
  - `componentes(nodos: Iterable[str], aristas: Iterable[Arista]) -> list[frozenset[str]]`: union-find; orden por tamaño descendente y luego por el menor nombre.

**Reglas de las aristas** (spec §5.4):
- Cada SAN se vuelve nodo con `clave_del_dominio` y `cargar_catalogo().plataformas`, la misma clave que el detector escribe en `senales.dominio`. Los SAN sin clave se ignoran. Los SAN sin señal propia son puentes: unen, pero no cuentan para el tamaño (D37).
- Un certificado es «de plataforma» si algún SAN da `partes(...).plataforma` distinto de `None`, o termina en un sufijo de `exclusiones_wcc.txt`. Uno con más de `max_por_cert` claves distintas es multiinquilino (D37). Ninguno aporta aristas de ningún tipo, ni por SAN ni por llave.
- Aristas en **estrella**, no en clique: del dominio de la señal a cada otra clave del certificado; y, por `spki_sha256`, del primer dominio (en orden) a cada otro dominio con esa llave.
- Se deduplica por `tbs_sha256` antes de armar aristas.

- [ ] **Step 1: Pruebas que fallan** (sesión falsa como en `test_tasa_base.py`, fechas sin zona, catálogo de prueba):

```python
def test_nivel_nulo_es_senal_y_mencion_se_separa():
    s, m = separar(leer_senales_completas(SesionFalsa(FILAS_CON_NIVEL_NULO_Y_MENCION), ["bbva"]))
    assert [x.nivel for x in s] == ["senal", "senal"] and [x.nivel for x in m] == ["mencion"]

def test_cert_de_plataforma_no_une_dominios():
    a, excl = aristas([senal(sans=("zq1banco.com", "x.plataforma-prueba.com", "zq2banco.com"))], PLAT, frozenset())
    assert a == [] and excl["plataforma"] == 1

def test_cert_con_5000_sans_da_aristas_en_estrella():
    sans = tuple(f"zq{i}banco.com" for i in range(5000))
    a, _ = aristas([senal(dominio="zq0banco.com", sans=sans)], PLAT, frozenset(), max_por_cert=None)
    assert len(a) == 4999
```

  Además:
  - `test_lector_trae_sans_llave_y_estado`; `test_dos_senales_que_comparten_cert_quedan_juntas`; `test_llave_compartida_une_dominios_de_certs_distintos`; `test_mismo_cert_en_dos_marcas_no_duplica_aristas`; `test_componentes_ordenados_por_tamano`: `[{a,b,c},{d,e},{f}]` para 6 nodos y 3 aristas; `test_cobertura_suma_faltantes_y_parse_errors`.
  - `test_cert_de_cdn_en_exclusiones_no_une_dominios` (sufijo de prueba en `exclusiones` → 0 aristas, `excl["exclusion"] == 1`); `test_cert_multiinquilino_no_une` (11 claves con `max_por_cert=10` → 0 aristas); `test_llave_de_cert_de_plataforma_no_une` (dos certificados de plataforma con la misma llave → 0 aristas); `test_limpiar_cuenta_duplicados_y_san_invalidos` (3 filas, 2 con el mismo `tbs_sha256` y un SAN `*.`-inválido → `duplicados_tbs == 1`, `san_descartados == 1`).
- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest pruebas/unit/test_senales_lector.py pruebas/unit/test_campanas.py -v` → `ModuleNotFoundError`.
- [ ] **Step 3: Implementar** las firmas de arriba. Las consultas CQL usan `%s` y leen por partición; nunca `ALLOW FILTERING`.
- [ ] **Step 4: Correr.** `uv run pytest -q` → todo pasa.
- [ ] **Step 5: Ensayo de solo lectura en la VM** como `analista`: `~/.local/bin/uv run --env-file .env python -m procesamiento.campanas --resumen --reporte pruebas/resultados/AAAA-MM-DD-HHMMZ-limpieza-stream.md`. El reporte trae solo conteos: filas por nivel y por `detector_version`, duplicados colapsados, SAN descartados, fechas inválidas, certificados excluidos por motivo y, de `cobertura`, buckets, `faltantes` y `parse_errors`; más el número de componentes y los 5 tamaños mayores (en dominios con señal). Esperado: 699 filas o más entre los dos niveles (conteo del 9-dic; crece cada día). Si `faltantes` > 0, se detiene y se reporta. Si algún componente pasa de 200, se anota para D32 y se sigue. `analisis.fugas`; traer a la Mac: el reporte.
- [ ] **Step 6: Commit.** `feat: lector de senales y gob_mx, limpieza del stream y aristas de campañas con exclusiones`

### Task 4: limpieza de la 69-B y de los contratos de TI

Modelo: Opus 5.5, esfuerzo high. Vie 11-Sáb 12. En paralelo con la Tarea 3. Requiere D28, D29 y D30 antes del Step 6.

**Files:**
- Create: `procesamiento/limpieza.py`, `datos/estaticos/contratos_ti.yaml`, `pruebas/fixtures/estaticos/lista69b_mini.csv`, `pruebas/fixtures/estaticos/contratos_mini.csv`
- Modify: `procesamiento/estaticos.py` (`cargar_filtro_ti`)
- Test: `pruebas/unit/test_limpieza.py`

**Interfaces:**
- Consumes: `procesamiento.descargas.verificar`, `procesamiento.descargas.ultima`.
- Produces:
  - `Fila69B(rfc: str, situacion: str, fecha_presuncion: date | None, fecha_definitivo: date | None, fecha_desvirtuado: date | None, fecha_sentencia: date | None, fecha_pag_definitivo: date | None)`: solo personas morales.
  - `fecha_sat(texto: str, oficio: str | None = None) -> date | None`.
  - `Lectura69B(filas: list[Fila69B], corte: date, conteos: Counter[str])` y `leer_69b(ruta: Path) -> Lectura69B`. `corte` sale de la línea 1 del preámbulo («Información actualizada al 31 de octubre de 2026»). `conteos` trae `filas`, `suprimidos`, `personas_fisicas`, `rfc_invalido`, `fecha_ilegible` y una clave por situación.
  - `situacion_para_consulta(filas: Iterable[Fila69B]) -> dict[str, Fila69B]`: un RFC → la fila que usa la consulta 5, según D28; y `fecha_lista(f: Fila69B) -> date | None` según D29.
  - `FiltroTI(partidas: frozenset[str], palabras: tuple[str, ...], usar_descripcion: bool)` y `cargar_filtro_ti(ruta: Path = ESTATICOS/"contratos_ti.yaml") -> FiltroTI`.
  - `es_ti(partidas: tuple[str, ...], titulo: str, descripcion: str, filtro: FiltroTI) -> bool`: la descripción solo cuenta si `usar_descripcion` (D30).
  - `Contrato(id, anio_archivo: int, clave_institucion, siglas, institucion, clave_uc, partidas: tuple[str, ...], tipo_procedimiento, titulo, fecha: date, fuente_fecha: Literal["firma", "inicio"], importe: Decimal, moneda: str, rfc: str | None, proveedor: str | None)`: `rfc` y `proveedor` son `None` para personas físicas.
  - `leer_contratos(ruta: Path, anio: int, filtro: FiltroTI) -> tuple[list[Contrato], Counter[str]]`: solo `Orden de gobierno = APF` y TI. El `Counter` trae `filas`, `apf`, `ti`, `no_mxn` (y su importe), `firma_vacia`, `persona_fisica` y `duplicados`.
  - CLI: `--descargas`, `--salida`, `--reporte`, `--fecha AAAA-MM-DD` (por omisión, `ultima` de cada fuente) y `--conteo-69b` (Step 7b).

**Detalles que fija la fuente** (verificados el 25-nov; se vuelven a medir en la Tarea 2):
- 69-B: cp1252, sin BOM, finales de línea mezclados (se lee con `newline=''`), 2 líneas de preámbulo, encabezado en la línea 3, 20 columnas. Fecha de listado según D29 (por omisión `Publicación DOF definitivos`, y si está vacía, `Publicación página SAT definitivos`). Fechas: `dd/mm/aaaa`; un rango toma la primera; un número de Excel (`44014`) se convierte desde 1899-12-30; `dd-mm-aaaa`; el año de 3 cifras (`13-03-206`) se resuelve con la fecha del oficio (`… de fecha 13 de marzo de 2016`, meses en español) y, si no cuadra, queda `None` y se cuenta. `XXXXXXXXXXXX`/`XXXXXXXXXXX` se excluyen y se cuentan. RFC de 12 = moral; 13 o 14 = se descarta y se cuenta en `personas_fisicas`; otro largo se cuenta como inválido.
- Contratos: cp1252, LF, campos con salto de línea, 73 columnas. Las repetidas se renombran por posición: 45 `moneda_drc`, 55 `moneda_contrato`, 46 `convenio_drc`, 56 `convenio_contrato`. Columnas usadas (índice desde 0): 0 orden, 4-6 institución, 7 UC, 12 partida (puede traer varias separadas por coma), 14 procedimiento, 35 código, 37 título, 38 descripción, 41 inicio (`dd/mm/aaaa`), 43 firma (`aaaa-mm-dd hh:mm:ss`), 44 `Importe DRC`, 45 `moneda_drc`, 64 `rfc`, 65 proveedor. Con RFC de 13 o 14, `rfc` y `proveedor` quedan `None` antes de escribir nada.
- Fecha: firma; si está vacía, inicio (D29). Moneda distinta de `MXN`, según D30 (ii); por omisión no se suma: el contrato se carga sin `importe_mxn` y se cuenta con su importe.
- Id = `Código del contrato`. Un código repetido entre archivos se queda con el del archivo más reciente y se cuenta.
- `contratos_ti.yaml`: `partidas: [31904, 32301, 32701, 33301, 33304, 35301, 51501, 59101]` (spec §5.4, las 3360x no), `usar_descripcion: false` y `palabras:` propuesta de Claude marcada `# propuesta (D30)` (`software`, `licencia`, `sistema`, `informatic`, `computo`, `servidor`, `red`, `nube`, `ciberseguridad`, `telecomunicacion`, `internet`, `dominio`, `certificado digital`, `centro de datos`…). Coinciden sin acentos ni mayúsculas, por palabra o raíz.

- [ ] **Step 1: Fixtures sintéticos** en cp1252: `lista69b_mini.csv` con preámbulo, CRLF y LF mezclados, las 4 situaciones, un RFC repetido Definitivo + Sentencia Favorable, un `XXXXXXXXXXXX`, un RFC de 13, un rango, un `44014` y un `13-03-206`. `contratos_mini.csv` con 73 columnas, un título con salto de línea, una partida `"33903, 33301"`, una firma vacía, un contrato en USD, uno `GEM`, uno con RFC de 13 y un código repetido.
- [ ] **Step 2: Pruebas que fallan:**

```python
def test_fechas_sucias_de_la_69b():
    assert fecha_sat("15/06/2018 - 20/06/2018") == date(2018, 6, 15)
    assert fecha_sat("44014") == date(2020, 7, 2)
    assert fecha_sat("13-03-206", "500-05-2016-1 de fecha 13 de marzo de 2016") == date(2016, 3, 13)
    assert fecha_sat("13-03-206") is None

def test_partida_multiple_se_separa():
    assert es_ti(("33903", "33301"), "Licencias de software", "", FILTRO)
    assert not es_ti(("33903", "33901"), "Licencias de software", "", FILTRO)
    assert not es_ti(("33301",), "Servicio de limpieza", "", FILTRO)
    assert not es_ti(("33301",), "Servicio", "licencias de software", FILTRO)  # usar_descripcion=False
```

  Además:
  - `test_69b_lee_preambulo_y_situaciones` (corte y conteos exactos del fixture); `test_rfc_suprimido_se_excluye`; `test_69b_descarta_personas_fisicas` (`conteos["personas_fisicas"] == 1` y ningún `rfc` de 13); `test_contrato_de_persona_fisica_queda_sin_rfc_ni_nombre`; `test_limpios_no_traen_rfc_de_13` (recorre los CSV que escribe el CLI con el fixture); `test_campo_con_salto_de_linea`; `test_firma_vacia_usa_inicio` (`fuente_fecha == "inicio"`); `test_usd_no_se_suma` (y `no_mxn` con su importe); `test_solo_apf`; `test_codigo_repetido_gana_el_archivo_mas_reciente`.
  - Después de D28 y D29 (Step 6): `test_situacion_para_consulta_sigue_d28` y `test_fecha_lista_sigue_d29`.
- [ ] **Step 3: Correr y ver que fallan.** `uv run pytest pruebas/unit/test_limpieza.py -v` → `ModuleNotFoundError: procesamiento.limpieza`.
- [ ] **Step 4: Implementar.** CLI: `uv run python -m procesamiento.limpieza --descargas datos/privado/descargas --salida datos/privado/limpios --reporte pruebas/resultados/AAAA-MM-DD-limpieza.md`. Llama `verificar` antes de leer cada archivo. Escribe `contratos_ti.csv` y `lista69b.csv` (privados; el escritor rechaza rutas fuera de `datos/privado/`) y un reporte con solo conteos. Con `--conteo-69b` además reporta cuántos contratos cambian de «antes» a «después» con cada fecha de listado de D29.
- [ ] **Step 5: Correr.** `uv run pytest -q` → todo pasa.
- [ ] **Step 6 [André]: D28, D29 y D30.** André lee la propuesta de `contratos_ti.yaml` y las opciones, y decide. Claude ajusta `situacion_para_consulta`, `fecha_lista` y `contratos_ti.yaml`, y escribe sus pruebas.
- [ ] **Step 7: Correr en la VM.** Esperado en la 69-B (válido para el corte del 31-oct-2026; si el preámbulo trae otro corte, se reportan los nuevos conteos y se sigue): 15,126 filas, Definitivo 12,290, Sentencia Favorable 1,667, Presunto 829, Desvirtuado 340, 91 suprimidos y del orden de 3,400 filas de personas físicas descartadas. En contratos: TI entre 0.2 % y 5 % de las filas APF (en las muestras fue ~1 %), y `firma_vacia` entre 50 % y 90 %. Fuera de esos rangos, se detiene y se reporta. `analisis.fugas`; traer a la Mac: el reporte.
- [ ] **Step 7b: Conteo previo de D40** en la VM (solo números, pasados por `celda`): RFC definitivos con contrato APF 2023-2026 y sus contratos, con y sin filtro de TI, antes y después. Esperado sin filtro: ≤ 26 RFC y ≤ 38 contratos, 0 posteriores al listado. Con más del doble, se detiene. Con el número, André cierra D40 antes de la Tarea 9.
- [ ] **Step 8: Auditoría de Fable 5.2 high** de las Tareas 3 y 4. Se corrige lo confirmado, con su prueba.
- [ ] **Step 9: Commit.** `feat: limpieza de la 69-B y de los contratos de TI, sin personas físicas`

### Task 5: [André] mapa de dependencias a `gob.mx`

Modelo: Opus 5.5, esfuerzo high (cruce de tres fuentes; entra en la auditoría de Fable de la Tarea 6). La curaduría es de André. Semilla el Sáb 12; D31 a más tardar el Dom 13. Requiere la Tarea 3 y la Tarea 4 Step 7; no va en paralelo con la 4.

**Files:**
- Create: `procesamiento/semilla_dependencias.py`, `datos/estaticos/dependencias_gobmx.csv`
- Modify: `procesamiento/estaticos.py` (`cargar_dependencias`), `datos/estaticos/FUENTES.md`
- Test: `pruebas/unit/test_estaticos.py`

**Interfaces:**
- Consumes: `leer_gob_mx` (Tarea 3), `contratos_ti.csv` (Tarea 4), la descarga `directorio_gobmx` del manifiesto (Tarea 2; trae nombres y enlaces de dependencias, como lee `deteccion/extraer_oficiales.py`).
- Produces:
  - `Dependencia(dominio: str, clave: str, siglas: str, nombre: str, orden: Literal["APF", "estatal", "municipal", "autonomo", "otro"], estado_revision: Literal["propuesta", "revisado"])`.
  - `cargar_dependencias(ruta: Path = DEPENDENCIAS, solo_revisadas: bool = True) -> dict[str, Dependencia]` (dominio registrado → dependencia).
  - CSV: `dominio,clave,siglas,nombre,orden,cve_ent,certificados,fuente,estado_revision`. `cve_ent` solo para `orden = estatal`. `clave` = `clave_institucion` en APF; en el resto, `EST-<cve_ent>-<siglas>`, `MUN-<dominio>` u `OTR-<dominio>`.

- [ ] **Step 1: Pruebas que fallan** en `test_estaticos.py`:
  - `test_dependencias_dominio_unico_y_normalizado`; `test_dependencias_orden_valido_y_cve_ent_solo_estatal`; `test_dependencias_clave_unica`; `test_solo_revisadas_ignora_propuestas`; `test_dependencias_reales_cargan` (con `solo_revisadas=False`).
- [ ] **Step 2: Implementar y correr la semilla en la VM.** `~/.local/bin/uv run --env-file .env python -m procesamiento.semilla_dependencias --limpios datos/privado/limpios --salida datos/estaticos/dependencias_gobmx.csv`. Fuentes: `dominio_registrado` distintos de `gob_mx` con su número de certificados; `clave_institucion`, `siglas` e `institucion` de `contratos_ti.csv`; los nombres del directorio de gob.mx. Propone el cruce por siglas; los estatales se emparejan con `estados.yaml`. Todo sale `estado_revision = propuesta`. Son dominios oficiales de gobierno, así que se pueden versionar. Esperado: imprime dominios totales, con propuesta APF, estatales y sin propuesta. Traer a la Mac: `dependencias_gobmx.csv`.
- [ ] **Step 3: Correr.** `uv run pytest -q` → todo pasa. Commit de la semilla: `feat: propuesta del mapa de dependencias a gob.mx`.
- [ ] **Step 4 [André]: D31.** André revisa las filas con propuesta APF o estatal, de mayor a menor número de certificados, hasta cubrir el 80 % de los certificados; corrige la clave o el orden y las marca `revisado`. El resto queda `propuesta` y cae en «Sin dependencia asignada». Las dependencias sin dominio propio (las que viven en `www.gob.mx/<ruta>`) no llevan fila.
- [ ] **Step 5: Commit** con la firma de André. `feat: mapa de dependencias a gob.mx revisado`

### Task 6: modelo y carga a Neo4j con ciclo de solo lectura

Modelo: Opus 5.5, esfuerzo high. Sáb 12-Dom 13. Requiere las Tareas 3 y 4; la 5 puede llegar después (se recarga en la Tarea 12). Requiere D39. Al cerrar, **auditoría de Fable 5.2 high** (incluye la semilla de la Tarea 5).

**Files:**
- Create: `procesamiento/emisores.py`, `procesamiento/cargar_neo4j.py`, `datos/estaticos/emisores.csv`, `pruebas/integracion_neo4j/test_modelo.py`
- Modify: `infra/neo4j/esquema.cypher` (restricciones `llave_spki` y `lista69b_corte`), `pruebas/integracion_neo4j/test_neo4j_acceso.py` (`RESTRICCIONES` con 9 entradas), `pyproject.toml` (`neo4j` a dependencias principales), `infra/azure.md` §5 (la carga real)
- Test: `pruebas/unit/test_cargar_neo4j.py`

**Interfaces:**
- Consumes: `SenalCompleta`, `separar`, `limpiar`, `CertGobMx`, `leer_gob_mx`, `Contrato`, `Fila69B`, `situacion_para_consulta`, `fecha_lista`, `Lectura69B.corte`, `cargar_dependencias`, `ingesta.verificador.organizacion`.
- Produces:
  - `cn_y_o(issuer_dn: str) -> tuple[str | None, str]` y el CLI `python -m procesamiento.emisores`, que escribe `emisores.csv` con tres columnas: `issuer_cn,organizacion,nombre_publico`. `nombre_publico` no tiene forma de dominio (sin puntos ni sufijos societarios: «GoDaddy», no «GoDaddy.com, Inc.»); la propuesta es de Claude y la revisa **[André]**. Nunca se agrega una excepción al patrón de dominios.
  - `Grafo`: listas de diccionarios por etiqueta y por relación.
  - `armar_grafo(senales: list[SenalCompleta], gob_mx: list[CertGobMx], contratos: list[Contrato], lista69b: list[Fila69B], dependencias: dict[str, Dependencia], emisores: dict[str, str], plataformas: frozenset[str], exclusiones: frozenset[str], corte_69b: date) -> Grafo` (pura).
  - `cargar(driver, grafo: Grafo, lote: int = 1000) -> dict[str, int]`: `UNWIND $filas … MERGE` por lotes; devuelve conteos por etiqueta y relación; con un error del driver reporta etiqueta y número de lote, nunca filas.
  - `borrar_modelo(driver) -> int`: una sentencia por etiqueta con `session.run(...).consume()` en `driver.session(database="neo4j")` (transacción implícita; `IN TRANSACTIONS` falla dentro de `execute_query` y de `execute_write`). Sintaxis: `MATCH (n:Etiqueta) CALL (n) { DETACH DELETE n } IN TRANSACTIONS OF 10000 ROWS`. Nunca toca `:PruebaAcceso`.
  - CLI: `--reemplazar` llama a `borrar_modelo` antes de cargar; sin la bandera, si ya hay nodos del modelo, sale con 2 y no escribe.

**Modelo** (spec §5.4 más dos nodos):
- `(:Dominio {nombre, senal, gob_mx})-[:EN_CERT]->(:Certificado {tbs_sha256, not_before, not_after, validation_type, plataforma, con_senal, fqdns, log_id, idx})-[:EMITIDO_POR]->(:CA {nombre})`. `armar_grafo` crea un `:Dominio {senal: false}` por cada SAN con clave de un certificado con señal. `CA.nombre` es `nombre_publico` de `emisores.csv`; un CN sin mapa queda como `sin_mapa`.
- `(:Certificado)-[:USA_LLAVE]->(:Llave {spki_sha256})`: nuevo, para la arista por llave.
- `(:Dominio)-[:IMITA {score, detectado_en, estado, nivel_atribucion, detector_version}]->(:Marca {nombre})`: solo filas «senal».
- `(:Dependencia {clave, siglas, nombre, orden})-[:OPERA]->(:Dominio)` para `*.gob.mx` mapeados. `:Dependencia` se crea desde los contratos (`clave` = `clave_institucion`, `orden = "APF"`) y desde el mapa revisado.
- `(:Proveedor {rfc, situacion_69b, fecha_lista})-[:GANO]->(:Contrato {id, importe_mxn, moneda, fecha, fuente_fecha, partidas, tipo_procedimiento, anio})-[:DE]->(:Dependencia)`. Solo personas morales; un contrato sin RFC no tiene `GANO`. `situacion_69b` y `fecha_lista` se calculan al cargar con `situacion_para_consulta` y `fecha_lista` (la regla de D28 sigue en un solo lugar). El RFC va en claro o como `rfc_hmac` según D39.
- `(:Proveedor)-[:EN_69B {situacion, fecha_presuncion, fecha_definitivo, fecha_desvirtuado, fecha_sentencia}]->(:Lista69B {corte: "2026-10-31"})`: una relación por fila (D28), solo para RFC que aparecen en contratos.

- [ ] **Step 1: Pruebas que fallan** (unitarias, sin Neo4j):
  - `test_armar_grafo_solo_senales_no_menciones`; `test_cert_de_plataforma_queda_marcado`; `test_san_sin_senal_es_dominio_con_senal_false`; `test_contrato_usd_sin_importe_mxn`; `test_grafo_sin_personas_fisicas` (un contrato con `rfc=None` no crea `:Proveedor` ni `GANO`); `test_proveedor_lleva_situacion_y_fecha_lista`; `test_en_69b_solo_para_rfc_con_contrato`; `test_ca_sin_mapa_va_a_sin_mapa`; `test_nombre_publico_de_ca_pasa_validar` (recorre el `emisores.csv` real); `test_cargar_manda_lotes_de_1000` (driver falso que guarda las consultas: 2,500 dominios → 3 lotes); `test_borrar_modelo_no_toca_prueba_acceso` (ninguna consulta menciona `PruebaAcceso` y todas nombran una etiqueta del modelo); `test_borrar_modelo_usa_transaccion_implicita` (el driver falso registra `session.run`, no `execute_query`); `test_cli_sin_reemplazar_y_con_nodos_sale_con_2`.
- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest pruebas/unit/test_cargar_neo4j.py -v` → `ModuleNotFoundError: procesamiento.cargar_neo4j`.
- [ ] **Step 3: Implementar.** CLI: `uv run --env-file .env python -m procesamiento.cargar_neo4j --limpios datos/privado/limpios [--reemplazar] --desde <desde del primer régimen> --hasta <AAAA-MM-DDTHH:MMZ> --reporte pruebas/resultados/AAAA-MM-DD-HHMMZ-carga-neo4j.md` (`--desde` corta solo `senales`, no `gob_mx`; queda en `:Carga.desde`). Antes de escribir, revisa que la base esté en escritura (`SHOW DATABASE neo4j YIELD access`) y lo dice si no. El reporte trae solo conteos por etiqueta y relación; los de `:Proveedor` y `EN_69B` pasan por `celda`.
- [ ] **Step 4: Pruebas de producción** en `test_modelo.py` (marcador `neo4j`, fixture `solo_lectura`): `test_modelo_cargado_tiene_cada_etiqueta` (cada etiqueta del modelo con más de 0 nodos), `test_restricciones_del_modelo` (las 9), `test_cada_imita_apunta_a_una_marca_del_catalogo` y `test_ningun_proveedor_con_rfc_de_13`.
- [ ] **Step 5: Correr.** `uv run pytest -q` → todo pasa.
- [ ] **Step 6: Ensayo del ciclo en la VM.**
  1. `free -m`: la columna `available` ≥ 4096. Si no, se detiene.
  2. `~/.local/bin/uv run --env-file .env python -m procesamiento.emisores`: arma el mapa con los pares (`issuer_cn`, `issuer_dn`) de `gob_mx` y lo completa con los 2 buckets completos más recientes de cada log en `entradas`. Esperado: imprime CN con mapa y CN de `senales` sin mapa. Traer a la Mac: `emisores.csv` (`--delete` lo borraría en el siguiente rsync); André revisa `nombre_publico` y se commitea.
  3. `NEO4J_SOLO_LECTURA= docker compose --profile analisis up -d --wait neo4j` y aplicar `esquema.cypher` con el `cypher-shell` de `infra/azure.md`.
  4. `~/.local/bin/uv run --env-file .env python -m procesamiento.cargar_neo4j --limpios datos/privado/limpios --desde 2026-12-10T00:00Z --hasta <ahora UTC> --reporte pruebas/resultados/AAAA-MM-DD-HHMMZ-carga-neo4j.md`. Esperado: `Dominio` del orden de cientos a pocos miles, `Contrato` del orden de miles, 0 errores.
  4b. Repetir con `--reemplazar`. Esperado: los mismos conteos por etiqueta y relación que en el paso 4, y `MATCH (n:PruebaAcceso) RETURN count(n)` → 5.
  5. `docker compose --profile analisis up -d --wait neo4j` (sin la variable: solo lectura).
  6. `~/.local/bin/uv run --env-file .env pytest -m neo4j pruebas/integracion_neo4j -v` → todo pasa, las 11 viejas incluidas.
  7. `docker stats --no-stream` (Neo4j < 2.5 GiB), `docker inspect -f '{{.State.OOMKilled}}' huella-neo4j-1` → `false`, y los consumidores sin `worker_atascado`.
  8. `docker compose --profile analisis stop neo4j`. `analisis.fugas`; traer a la Mac: el reporte de carga.
- [ ] **Step 7: Auditoría de Fable 5.2 high.** Se corrige lo confirmado, con su prueba.
- [ ] **Step 8: Commit.** `feat: modelo del grafo y carga a Neo4j con ciclo de solo lectura`

### Task 7: consultas 1 a 3 y mapa por estado (entregable 1)

Modelo: Opus 5.5, esfuerzo high. Dom 13. Requiere la Tarea 6, D37 y D38.

**Files:**
- Create: `analisis/consultas.cypher`, `analisis/consultas.cql`, `analisis/consultas.py`, `analisis/estados.py`, `analisis/preguntas.yaml`, `analisis/regimenes.yaml`, `analisis/revision_componentes.yaml`, `pruebas/integracion_neo4j/test_consultas_neo4j.py`
- Test: `pruebas/unit/test_consultas.py`, `pruebas/unit/test_estados.py`

**Interfaces:**
- Consumes: `leer_senales_completas`, `separar`, `limpiar`, `cobertura`, `Cobertura`, `componentes`, `aristas`, `Arista`, `SenalCompleta`, `CertGobMx`, `leer_gob_mx`, `Dependencia`, `cargar_dependencias`, `cargar_catalogo`, `cargar_poblacion`, `celda`.
- Produces:
  - `cargar_bloques(ruta: Path) -> dict[str, str]`: separa el archivo por líneas `// nombre:` (Cypher) o `-- nombre:` (CQL).
  - `Regimen(id, desde, hasta, detector_version, logs)` y `cargar_regimenes(ruta: Path = REGIMENES) -> list[Regimen]`.
  - `Campana(dominios: int, acompanantes: int, senales: int, marcas: frozenset[str], desde: datetime, hasta: datetime)`: `dominios` = dominios del componente con `senal = true`; `acompanantes` = los demás.
  - `consulta_1(driver, motor: Literal["gds", "python"] = "gds") -> list[Campana]`: proyecta con agregación de Cypher (nombre con uuid, `drop` en `finally`), `gds.wcc.stream` y vuelve a pedir los atributos de cada componente. Solo `stream`; nada que escriba. `motor="python"` es el plan B con `componentes`.
  - **Proyección (la misma en los dos motores):** entran solo los `:Certificado {con_senal: true, plataforma: false}` (la bandera `plataforma` incluye exclusiones y multiinquilinos), sus `:Dominio` por `EN_CERT` y sus `:Llave` por `USA_LLAVE`, sin dirección. Certificados y llaves son nodos puente: unen y no se cuentan. Los certificados que solo vienen de `gob_mx` no entran.
  - `UMBRAL_REVISION = 200`, `RANGOS = ("3-4", "5-9", "10-49", "50-199", "200+")`.
  - `resumen_campanas(campanas: list[Campana], minimo: int = 3, por: Literal["senales", "dominios"] = "senales", revision: list[dict] = ()) -> dict` con `total`, `por_tamano`, `por_marca` (con medianas), `componente_mayor` y `excluidos_por_revision` (enteros sin suprimir). El mínimo, los rangos y la mediana usan la misma unidad (D37), y la nota de la consulta 1 la nombra. Un componente con veredicto `artefacto` sale de `total`, `por_tamano` y `por_marca` y se cuenta en `excluidos_por_revision`.
  - `revision_pendiente(campanas: list[Campana], ruta: Path = REVISION) -> bool`: `True` si **algún** componente pasa de 200 sin veredicto para su tamaño. `revision_componentes.yaml` es una lista `[{tamano_revisado, veredicto, nota}]`.
  - `consulta_2(sesion, marcas: Iterable[str], regimenes: list[Regimen]) -> dict`: por régimen, semana ISO (`"2026-W50"`) → marca → dominios distintos con nivel «senal»; cada semana con `completa: bool` (7 días cubiertos).
  - `marcas_por_dia(senales: list[SenalCompleta], regimenes: list[Regimen]) -> dict`: igual, por día UTC. Las series nunca unen dos regímenes.
  - `FilaCA(regimen: str, ca: str, senales: int, entradas: int, por_millon: float | None)`; `combinar_q3(senales_por_ca: dict[str, int], cob: Cobertura, regimen: str) -> list[FilaCA]` (pura) y `consulta_3(driver, cob_por_regimen: dict[str, Cobertura]) -> list[FilaCA]`. Numerador (Neo4j) = certificados distintos con señal por CA en el régimen. Denominador = entradas `precert` de esa CA en el log donde tiene más (aproxima certificados distintos; las `x509` no se suman porque solo algunas CA registran el certificado final). La cobertura de cada régimen suma solo buckets con `ts_min` dentro del régimen. `por_millon` es `None` si el denominador es menor de 100,000. La nota dice: «la tasa refleja el volumen de emisión automática de cada CA, no su conducta; una CA no revisa el contenido del sitio».
  - `FilaEstado(cve: str, nombre: str, nivel1: int, nivel2: int)` y `MapaEstados(filas: list[FilaEstado], sin_estado: int, menciones_excluidas: int, por_servicio: dict[str, int], gobmx_estatal: dict[str, int])`.
  - `mapa(senales: Iterable[SenalCompleta], gob_mx: list[CertGobMx], dependencias: dict[str, Dependencia]) -> MapaEstados`: cuenta cada dominio una vez (con su `estado` y `nivel_atribucion`, iguales en todas sus filas); las 32 entidades aunque den 0; servicio desde las claves `servicio_estatal:<servicio>` de `evidencia`; `gobmx_estatal` por `cve_ent` de las dependencias estatales (capa aparte, D33).
  - `Resultados` (dataclass que se guarda en `datos/privado/consultas.json`): `regimenes`, `ventana_gob_mx`, `cobertura`, `limpieza`, `menciones`, `marcas_por_dia`, `consulta_1`, `consulta_1_revisada: bool`, `consulta_2`, `consulta_3`, `consulta_4`, `consulta_5`, `estados`. Las Tareas 8 y 9 llenan sus campos. `guardar(r, ruta)` y `leer(ruta) -> Resultados`.
  - CLI: `python -m analisis.consultas --regimenes analisis/regimenes.yaml --desde-gobmx 2026-11-21 --hasta 2026-12-16T15:00Z --privado datos/privado/consultas.json`. `--hasta` acepta fecha y hora UTC; en la corrida final es la hora de la carga a Neo4j. `consulta_4` usa la ventana de `gob_mx`; lo demás, los regímenes. El reporte Markdown de consultas se arma desde la salida de `exportar_agregados.armar` (ya suprimida y validada), nunca desde `Resultados`; hasta que exista la Tarea 10a, se queda en `datos/privado/`.

- [ ] **Step 1: Pruebas que fallan:**

```python
def test_resumen_campanas_rangos_y_minimo_3():
    r = resumen_campanas([camp(2), camp(3), camp(4), camp(7), camp(250)])
    assert r["total"] == 4 and r["componente_mayor"] == 250
    assert dict((x["rango"], x["n"]) for x in r["por_tamano"]) == {"3-4": 2, "5-9": 1, "10-49": 0, "50-199": 0, "200+": 1}

def test_componente_mayor_de_200_sin_revision_bloquea(tmp_path):
    assert revision_pendiente([camp(250)], tmp_path / "no_existe.yaml")
    (tmp_path / "r.yaml").write_text("- {tamano_revisado: 250, veredicto: candidata, nota: ''}\n")
    assert not revision_pendiente([camp(250)], tmp_path / "r.yaml")
    assert revision_pendiente([camp(251)], tmp_path / "r.yaml")

def test_combinar_q3_precert_del_log_mayor():
    cob = Cobertura(2, 131072, 0, 0, Counter({("L1", "CA Uno", "precert"): 1_000_000,
                                              ("L2", "CA Uno", "precert"): 400_000,
                                              ("L1", "CA Uno", "x509"): 600_000}))
    assert combinar_q3({"CA Uno": 7, "sin_mapa": 6}, cob, "r2") == [
        FilaCA("r2", "CA Uno", 7, 1_000_000, 7.0), FilaCA("r2", "sin_mapa", 6, 0, None)]
```

  Además:
  - `test_un_dominio_con_senal_y_dos_san_sin_senal_no_es_campana` (`camp` con `dominios=1, acompanantes=2` → `total == 0`); `test_segundo_componente_mayor_de_200_tambien_bloquea`; `test_veredicto_artefacto_excluye_el_componente` (`excluidos_por_revision == 1` y `total` baja en 1); `test_mediana_por_marca_nula_con_menos_de_5`; `test_campana_multimarca_cuenta_en_cada_marca_y_una_vez_en_total`; `test_duracion_en_dias_de_la_campana`.
  - `test_consulta_2_semana_iso_y_sin_menciones` (sesión falsa); `test_serie_no_mezcla_regimenes` (una señal del 8-dic y otra del 10-dic con corte el 9-dic → dos series); `test_semana_parcial_marcada`; `test_ventana_de_senales_no_empieza_antes_del_primer_regimen`; `test_por_millon_nulo_con_denominador_chico`; `test_consulta_3_no_mezcla_regimenes`.
  - `test_mapa_niveles_1_y_2_y_sin_estado`; `test_mapa_excluye_menciones`; `test_mapa_32_entidades_aunque_den_cero`; `test_mapa_dominio_con_dos_marcas_cuenta_una_vez`; `test_estados_mas_sin_estado_suman_el_kpi_de_senales`; `test_resultados_ida_y_vuelta_a_json`; `test_preguntas_propuestas_pasan_el_vocabulario`.

  De producción (`test_consultas_neo4j.py`, marcador `neo4j`):
  - `test_wcc_gds_coincide_con_union_find`: la lista ordenada de `(dominios, acompanantes)` es igual con `motor="gds"` y `motor="python"`; `test_proyeccion_no_incluye_certs_de_gobmx` (ningún componente con un dominio `gob_mx = true` y `senal = false`); `test_proyeccion_no_usa_prueba_acceso`; `test_consultas_corren_en_solo_lectura`; `test_exclusiones_no_estan_en_senales` (ningún sufijo de `exclusiones_wcc.txt` tiene fila propia en `senales`).
- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest pruebas/unit/test_consultas.py pruebas/unit/test_estados.py -v` → `ModuleNotFoundError: analisis.consultas`.
- [ ] **Step 3: Implementar.** `regimenes.yaml` lleva la propuesta de Claude (`# propuesta (D38)`: hora del primer `bloque` con `senales` en los logs del consumidor, Plan 2 Task 7 Step 2, y el despliegue del 9-dic). `preguntas.yaml` lleva propuestas que no copian el spec tal cual, marcadas `# propuesta (D34)`: 1: «¿Cuántos candidatos a campaña (grupos de 3 o más dominios con señal que comparten certificado o llave) hubo por marca, de qué tamaño y cuánto duraron?»; 2: «¿Cómo cambia, semana a semana y dentro de cada régimen del detector, el número de dominios con señal por marca?»; 3: «¿Qué autoridades certificadoras emiten más certificados con señal por millón de certificados emitidos?»; 4: «¿Qué dependencias tienen más subdominios `gob.mx` con certificado nuevo en la ventana, frente a lo que gastan en contratos de TI?»; 5: «¿Cuánto gasto fue a proveedores (personas morales) listados en la 69-B, por situación y por momento?».
- [ ] **Step 4: Correr.** `uv run pytest -q` → todo pasa.
- [ ] **Step 5: Primera corrida en la VM** con Neo4j en solo lectura (pasos 1, 5, 6 y 8 del ciclo de la Tarea 6), sobre un grafo cargado con `--desde 2026-12-10T00:00Z` (el `desde` del primer régimen) y el mismo `--hasta`: `~/.local/bin/uv run --env-file .env python -m analisis.consultas --regimenes analisis/regimenes.yaml --desde-gobmx 2026-11-21 --hasta <hora de la carga> --privado datos/privado/consultas.json`. El CLI sale con 1 sin escribir si `:Carga` no coincide con la corrida (`desde`, `hasta`, archivos de decisión, topes, regla del recuento, umbral, código) o si `--hasta` está en el futuro. Esperado: `consultas.json` con las consultas 1 a 3 y el mapa, y la prueba GDS = union-find en verde. Si GDS falla, se usa `motor="python"` y se anota.
- [ ] **Step 6 [André]: D32** si `revision_pendiente` da `True`. Claude exporta a `datos/privado/` los nombres de cada componente de más de 200 y su desglose por sufijo y por CA. André lo revisa en la VM sin abrir nada ni buscarlo fuera y escribe en `revision_componentes.yaml` (en la Mac) `tamano_revisado`, `veredicto` y una nota sin dominios. Si es `artefacto`, el componente sale de los conteos (`excluidos_por_revision`). Si lo causó un sufijo compartido (CDN, hosting o certificado multicliente), el sufijo se agrega con su fuente a `exclusiones_wcc.txt` y se recalcula. `plataformas.txt` no se toca.
- [ ] **Step 7 [André]: D33, D34, D37 y D38** para las preguntas 1 a 3, el mapa, la unidad de campaña y los regímenes.
- [ ] **Step 8: Commit.** `feat: consultas 1 a 3 (campañas, tendencia por marca, CA) y mapa por estado`

### Task 8: consulta 4 — subdominios `gob.mx` frente a contratos de TI (entregable 2)

Modelo: Opus 5.5, esfuerzo high. Lun 14. Requiere las Tareas 5 (D31) y 7.

**Files:**
- Modify: `analisis/consultas.cypher` (bloque `consulta_4`), `analisis/consultas.py`, `pruebas/integracion_neo4j/test_consultas_neo4j.py`
- Test: `pruebas/unit/test_consultas.py`

**Interfaces:**
- Consumes: `cargar_bloques`, `Resultados`, `Dependencia`.
- Produces:
  - `FilaQ4(clave: str, siglas: str, dependencia: str, subdominios: int, certificados: int, contratos_ti: int, proveedores_ti: int, monto_ti_mxn: Decimal)`.
  - `consulta_4(driver, desde: datetime, hasta: datetime) -> list[FilaQ4]`: el bloque `consulta_4` agrega en Cypher: FQDN distintos por dependencia y, con `OPTIONAL MATCH`, contratos, proveedores distintos y suma del importe.
  - `combinar_q4(subdominios: dict[str, set[str]], certificados: dict[str, int], dependencias: dict[str, Dependencia], gasto: dict[str, tuple[int, int, Decimal]]) -> list[FilaQ4]` (pura): oráculo de la consulta en Python.

**Reglas:**
- `subdominios` = FQDN distintos (sin `*.`) con certificado emitido en la ventana de `gob_mx`. Desde el 21-nov todo es «visto por primera vez», así que la nota dice «con certificado nuevo en la ventana», no «estrenados», e incluye «no tener subdominios propios no indica ninguna irregularidad».
- Solo `orden = APF` entra al cruce con contratos. Los dominios sin fila revisada van a una fila `Sin dependencia asignada` (solo subdominios). Los estatales no van aquí: van a la capa `gobmx_estatal` del mapa.
- El gasto es de 2023 a 2026 y la ventana de CT es de semanas. Las dos cifras se muestran juntas, nunca como cociente.

- [ ] **Step 1: Pruebas que fallan** (sobre `combinar_q4`):
  - `test_consulta_4_dominio_sin_mapa_va_a_sin_dependencia`; `test_dependencia_estatal_no_entra_al_cruce_apf`; `test_comodin_y_fqdn_repetido_cuentan_una_vez`; `test_dependencia_con_gasto_y_sin_subdominios_aparece_con_cero`. Cada una con su entrada y salida escritas aquí antes de empezar.
  - De producción: `test_consulta_4_cypher_coincide_con_python`; `test_consulta_4_suma_igual_a_contratos_cargados` (la suma de `contratos_ti` es igual al número de `:Contrato` con `DE` a una dependencia APF).
- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest pruebas/unit/test_consultas.py -v` → `ImportError: cannot import name 'combinar_q4'`.
- [ ] **Step 3: Implementar y correr.** `uv run pytest -q` → todo pasa.
- [ ] **Step 4: Corrida en la VM** (ciclo de solo lectura). Se agrega la consulta 4 a `consultas.json`.
- [ ] **Step 5 [André]: D34** para la pregunta 4.
- [ ] **Step 6: Commit.** `feat: consulta 4, subdominios gob.mx frente a contratos de TI`

### Task 9: consulta 5 — gasto en TI con proveedores en la 69-B (entregable 3)

Modelo: Opus 5.5, esfuerzo high. Mar 15. Requiere la Tarea 7, D28, D29 y D40.

**Files:**
- Modify: `analisis/consultas.cypher` (bloque `consulta_5`), `analisis/consultas.py`, `pruebas/integracion_neo4j/test_consultas_neo4j.py`
- Test: `pruebas/unit/test_consultas.py`

**Interfaces:**
- Consumes: `situacion_para_consulta` y `fecha_lista` (ya aplicadas al cargar `:Proveedor`), `Resultados`.
- Produces:
  - `clasificar_momento(fecha_contrato: date, fecha_lista: date | None) -> Literal["despues", "antes", "sin_fecha"]`: `"despues"` si `fecha_contrato >= fecha_lista`.
  - `FilaQ5(clave: str, dependencia: str, situacion: Literal["definitivo", "presunto"], momento: str, contratos: int, proveedores: int, monto_mxn: Decimal, gasto_ti_mxn: Decimal)`.
  - `consulta_5(driver) -> list[FilaQ5]`: el bloque `consulta_5` hace todo en Cypher: recorre `(:Dependencia)<-[:DE]-(:Contrato)<-[:GANO]-(:Proveedor)`, filtra por `situacion_69b`, clasifica el momento con `CASE` sobre `c.fecha` y `p.fecha_lista`, y agrega `count(c)`, `count(DISTINCT p)`, `sum(c.importe_mxn)` y el gasto total de TI de la dependencia; más una fila nacional por situación y momento con `clave = "00"`. Con D40 = (1), solo la fila nacional.
  - `combinar_q5(contratos: Iterable[dict], situaciones: dict[str, Fila69B], gasto_ti: dict[str, Decimal]) -> list[FilaQ5]` (pura, con `clasificar_momento`): oráculo.

**Reglas** (spec §5.4 y §7):
- El cruce es solo por RFC exacto, nunca por nombre. Cubre solo personas morales; la nota del bloque lo dice y da el número nacional de contratos de personas físicas que quedaron fuera, pasado por `celda`.
- «Definitivo» compara contra la fecha de listado de D29; «presunto», contra la de presunción, y solo se publica si D28 (c) lo dice. Desvirtuado y Sentencia Favorable no salen (D28).
- `proporcion_gasto_ti` = `monto_mxn / gasto_ti_mxn` de esa dependencia; se calcula en el export y sale `null` si el monto está suprimido.
- Ninguna nota describe «antes» o «después» como falta de la dependencia (D29).
- Quinto Elemento (2002-2022) no se traslapa con 2023 en adelante: la comparación es de método y va en el README, no en el JSON.

- [ ] **Step 1: Pruebas que fallan** (sobre `combinar_q5` y `clasificar_momento`):

```python
def test_momento_antes_despues_y_sin_fecha():
    assert clasificar_momento(date(2024, 5, 1), date(2024, 5, 1)) == "despues"
    assert clasificar_momento(date(2024, 4, 30), date(2024, 5, 1)) == "antes"
    assert clasificar_momento(date(2024, 4, 30), None) == "sin_fecha"
```

  Además, con entrada y salida escritas aquí antes de empezar: `test_solo_rfc_exacto_no_nombre`; `test_sentencia_favorable_y_desvirtuado_no_cuentan`; `test_presunto_va_aparte_de_definitivo`; `test_fila_nacional_suma_las_dependencias`; `test_despues_con_cero_se_publica_como_cero`.
  - De producción: `test_consulta_5_cypher_coincide_con_python`; `test_consulta_5_proveedores_en_69b_son_subconjunto_de_proveedores_con_contrato`.
- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest pruebas/unit/test_consultas.py -v` → `ImportError: cannot import name 'clasificar_momento'`.
- [ ] **Step 3: Implementar y correr.** `uv run pytest -q` → todo pasa.
- [ ] **Step 4: Corrida en la VM.** Se agrega la consulta 5 a `consultas.json`, con los montos solo donde haya ≥ 5 proveedores.
- [ ] **Step 5 [André]: D34** para la pregunta 5.
- [ ] **Step 6: Commit.** `feat: consulta 5, gasto en TI con proveedores en la 69-B por situación y momento`

### Task 10: export de `agregados.json` con prueba de fuga

Modelo: Opus 5.5, esfuerzo high. **10a** (`armar` de KPIs, consultas 1 a 3 y mapa, `prohibidos_de`, `main`): Dom 13. **10b** (bloques 4 y 5): Mar 15. Requiere la Tarea 1 y, para cada bloque, su consulta. Al cerrar la 10b, **auditoría de Fable 5.2 high** de la supresión, los despejes y el export.

**Files:**
- Create: `analisis/exportar_agregados.py`
- Test: `pruebas/unit/test_exportar.py`

**Interfaces:**
- Consumes: `Resultados`, `leer`, `celda`, `grupo`, `fila`, `monto`, `montos`, `tasa`, `mediana_publicable`, `validar`, `despejes`, `VERSION_CONTRATO`, `cargar_poblacion`, `analisis/preguntas.yaml`, el reporte de precisión de la Tarea 8 del Plan 2 (D41).
- Produces:
  - `Meta(generado: datetime, fuente_commit: str, sintetico: bool = False)`.
  - `armar(r: Resultados, meta: Meta, poblacion: dict[str, int], preguntas: dict[str, str]) -> dict`.
  - `Prohibidos(dominios: frozenset[str], rfc: frozenset[str], nombres: frozenset[str])` y `prohibidos_de(limpios: Path, sesion, marcas: Iterable[str]) -> Prohibidos`: todos los dominios de `senales` (los dos niveles), los RFC y los nombres de proveedores de los CSV limpios. Los nombres se normalizan (sin acentos, `casefold`, espacios colapsados) y se descartan los vacíos. Un nombre de proveedor igual al de una institución compradora de `contratos_ti.csv` o de `dependencias_gobmx.csv` sale de `nombres` (su RFC sigue prohibido); se cuentan, el conteo va al reporte y la lista queda en `datos/privado/` para que **[André]** apruebe la excepción.
  - `main(argv: list[str] | None = None, *, sesion=None) -> int`, con `--privado` (resultados crudos), `--limpios`, `--commit SHA` (obligatorio si `sintetico` es falso; 40 hexadecimales; en la VM, `--commit "$(cat VERSION_CODIGO)"`) y `--salida` (por omisión `publico/agregados.json`): 0 si escribió el JSON y su `.sha256`; 1 si `validar` dio problemas, si falta el commit o si alguno de los tres conjuntos de `Prohibidos` está vacío (salvo `--sintetico`), y entonces no escribe nada e imprime solo el tipo de problema y el bloque; el valor que disparó la fuga va solo a `datos/privado/fuga.txt`. `main` nunca llama a git. También escribe el reporte Markdown de consultas desde el JSON armado.

**Reglas del armado:**
- Todo desglose de `RELACIONES` pasa por `grupo`: rangos de campañas, consulta 3 por CA, consulta 4 por dependencia, consulta 5 por dependencia (contratos y montos con `montos`), entidades más `sin_estado`, `por_servicio` y `gobmx_estatal`. `marcas_por_dia`, la consulta 2 y `por_marca` no publican total y no pasan por `grupo`.
- `estados.filas[]` sale de `fila(nivel1, nivel2, pob_2020)`; `fuente_poblacion` = «INEGI, Censo de Población y Vivienda 2020». `por_100k`, `por_millon`, `proporcion_gasto_ti`, `mediana_dominios` y `mediana_duracion_dias` salen `null` cuando su conteo publicado no es un entero o su grupo tiene menos de 5.
- Agrupar antes que suprimir: una marca con menos de 5 dominios en más de la mitad de los días de un régimen pasa a la serie «Otras marcas» y conserva su cifra solo en el total del régimen. Si después de agrupar más de la mitad de las celdas de un bloque siguen ocultas, el bloque baja de resolución (día → semana → régimen) y su nota lo dice. `kpis` lleva `celdas_ocultas_pct` por bloque.
- Cada bloque lleva una nota con las filas leídas, el régimen, los días cubiertos y, en las series, la frase «`detectado_en` es el inicio de vigencia del certificado, no la fecha en que se vio»; con menos de 3 semanas completas en un régimen, la nota de la consulta 2 dice «no alcanza para hablar de tendencia». La nota de `kpis` dice qué fracción de las señales viene de la regla `marca_token` más un solo indicio.
- `validacion` sale del reporte de la Tarea 8 del Plan 2 si D41 es sí; si no hay etiquetas suficientes, `null`.
- `consulta_1.revisado_a_mano` sale de `consulta_1_revisada`. Si `revision_pendiente` es `True`, `main` sale con 1.
- `vocabulario` de `validar`: catálogo de marcas, `nombre_publico` de `emisores.csv`, dependencias revisadas e instituciones compradoras, `estados.yaml` y servicios de `reglas.yaml`.

- [ ] **Step 1: Pruebas que fallan:**

```python
def test_export_falla_si_se_cuela_dominio_rfc_o_nombre(tmp_path):
    for fuga in ("zq1banco.com", "AAA010101AA1", "PROVEEDOR FICTICIO UNO"):
        r = resultados_con(ca_sin_mapa=fuga)
        assert main(["--privado", guardar_tmp(r, tmp_path), "--limpios", str(LIMPIOS_FICTICIOS),
                     "--commit", "a" * 40, "--salida", str(tmp_path / "a.json")],
                    sesion=SesionFalsa(DOMINIOS)) == 1
        assert not (tmp_path / "a.json").exists()

def test_conteo_de_1_a_4_sin_suprimir_falla():
    doc = armar(RESULTADOS, META, POB, PREG)
    doc["consulta_4"][0]["subdominios"] = 3
    assert any("consulta_4" in p for p in validar(doc))
```

  Además (10a): `test_export_valida_contra_el_esquema`; `test_ninguna_celda_se_despeja` (corre `despejes` sobre el JSON armado, un caso por inciso de `despejes`); `test_menciones_solo_en_su_kpi`; `test_revision_pendiente_bloquea_el_export`; `test_export_real_no_es_sintetico`; `test_export_sin_commit_falla` (sale con 1 y no escribe); `test_export_no_llama_a_git` (con `subprocess.run` parchado para lanzar, `main` sale con 0); `test_export_falla_con_prohibidos_vacios`; `test_nombre_vacio_o_corto_no_tumba_el_export`; `test_institucion_que_tambien_es_proveedora_no_es_fuga_pero_su_rfc_si`; `test_marcas_chicas_van_a_otras`; `test_cada_bloque_tiene_nota`; `test_cli_no_imprime_valores_privados` (captura stdout y stderr de `limpieza`, `campanas --resumen`, `cargar_neo4j`, `consultas` y `exportar_agregados` con fixtures y les pasa `revisar_texto`); `test_reporte_no_muestra_lo_que_el_json_oculta`.
  (10b): `test_consulta_5_monto_nulo_con_menos_de_5_proveedores`; `test_consulta_5_monto_nacional_no_despeja_una_dependencia`.
- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest pruebas/unit/test_exportar.py -v` → `ModuleNotFoundError: analisis.exportar_agregados`.
- [ ] **Step 3: Implementar y correr.** `uv run pytest -q` → todo pasa.
- [ ] **Step 4: Ensayo con datos reales en la VM el Dom 13** (10a) con los resultados de la Tarea 7, escribiendo a `datos/privado/agregados-ensayo.json` (todavía no a `publico/`). Esperado: `validar` da `[]`. Se repite el Lun 14 en la corrida de respaldo, con la consulta 4, y con el ensayo de trazabilidad de la Tarea 12 contra ese archivo (salida solo en `datos/privado/`).
- [ ] **Step 5 [André]:** revisar las notas de método del ensayo (Claude escribe la capa técnica y deja dos opciones de la capa de lenguaje llano por nota; André elige o corrige).
- [ ] **Step 6: Auditoría de Fable 5.2 high** (al cerrar la 10b). Se corrige lo confirmado, con su prueba.
- [ ] **Step 7: Commit** (uno por parte). `feat: export de agregados.json con supresión, despejes y prueba de fuga`

### Task 11: latencia de las consultas puntuales (etapa 3)

Modelo: Opus 5.5, esfuerzo medium. Sáb 12 (corre ~10 min en la VM). En paralelo con las Tareas 3 a 6. No existe hoy un p50/p95/p99 de las 3 consultas del spec §5.5. Primera en la lista de corte.

**Files:**
- Create: `pruebas/carga/latencia_puntual.py`
- Test: `pruebas/unit/test_latencia.py`

**Interfaces:**
- Consumes: `ingesta.conexion.conectar`, `cargar_catalogo().oficiales`.
- Produces:
  - `percentiles(ms: Sequence[float]) -> dict[str, float]` con `p50`, `p95`, `p99` y `max` (`statistics.quantiles(n=100, method="inclusive")`).
  - `medir(sesion, consultas: dict[str, tuple[PreparedStatement, list[tuple]]], n: int = 1000, calentamiento: int = 50) -> dict[str, dict[str, float]]`.
  - CLI: `python -m pruebas.carga.latencia_puntual --n 1000 --reporte pruebas/resultados/AAAA-MM-DD-HHMMZ-latencia-puntual.md`, como `analista` y con `LOCAL_QUORUM`.

**Las 3 consultas:**
- `por_dominio`: `SELECT not_before, tbs_sha256, fqdns FROM ct.por_dominio WHERE dominio_registrado = ? LIMIT 20`, con dominios oficiales del catálogo (publicables).
- `entradas`: una fila por `(log_id, bucket, idx)` con `idx` al azar en las últimas 20 h de cada uno de los 4 logs (desde `checkpoints`).
- `checkpoints`: `SELECT * FROM ct.checkpoints WHERE log_id = ?`.

- [ ] **Step 1: Pruebas que fallan:**

```python
def test_percentiles_conocidos():
    p = percentiles([float(i) for i in range(1, 101)])
    assert (p["p50"], p["p95"], p["p99"], p["max"]) == (50.5, 95.05, 99.01, 100.0)
```

  Además, `test_medir_hace_n_lecturas_por_consulta_y_descarta_calentamiento` (sesión falsa que cuenta llamadas: `n=10, calentamiento=2` → 12 llamadas por consulta y 10 tiempos).
- [ ] **Step 2: Correr y ver que fallan,** implementar, correr. `uv run pytest -q` → todo pasa.
- [ ] **Step 3: Correr en la VM** con la ingesta prendida. Esperado: p95 < 50 ms en las 3 (el 22-nov, `por_dominio` dio p90 de 16.4 ms). Si el p99 pasa de 100 ms, se reporta y no se toca nada. Traer a la Mac: el reporte.
- [ ] **Step 4: Commit.** `test: latencia p50/p95/p99 de las consultas puntuales`

### Task 12: corrida final en la VM y trazabilidad

Modelo: Opus 5.5, esfuerzo high (trazabilidad); la corrida, medium. Ensayo el Lun 14 (corrida de respaldo); final el Mié 16, todo el mismo día. Requiere las Tareas 1 a 10, D31, D35 y D36.

**Files:**
- Create: `analisis/trazabilidad.py`, `publico/agregados.json`, `publico/agregados.json.sha256`
- Test: `pruebas/unit/test_trazabilidad.py`

**Interfaces:**
- Consumes: `conectar`, los adaptadores de `ingesta/logs.py` (`TiledLog`, `RFC6962Log`, cliente inyectable), `ingesta.parser`, el driver de Neo4j, `publico/agregados.json`.
- Produces:
  - `Paso(tabla: str, clave: dict[str, str], encontrado: bool, detalle: str)`.
  - `seguir(sesion, driver, doc: dict, log_id: str, idx: int, publicable: bool, cliente: httpx.Client) -> list[Paso]`. Cadena de 6 pasos: log de CT → `entradas` → `por_dominio` → `senales` o `gob_mx` → nodo en Neo4j → bloque y celda del JSON.
  - **Paso 0, evento crudo:** con los adaptadores de `ingesta/logs.py` se vuelve a pedir al log oficial la entrada `(log_id, idx)`, se parsea con `ingesta.parser` y se compara su `tbs_sha256` con el de `entradas` (H28). Es una lectura del log de CT, nunca del dominio. Con `publicable=True` el paso muestra la ruta del tile (`tile_path`) o el `get-entries`; con `publicable=False` solo dice «releído del log: sí; tbs coincide: sí».
  - Con `publicable=False` cada `Paso` sale con `clave = {}` y `detalle = ""`: sin dominio ni SANs, `log_id`, `idx`, `bucket`, `tbs_sha256`, `spki_sha256`, serial, `issuer_cn` ni fechas con hora; solo la tabla, `encontrado`, la marca, el día UTC y el bloque del JSON al que suma (con un hash o un serial, la búsqueda pública de CT devuelve el dominio). Con `publicable=True` se exige que todos los SANs terminen en `.gob.mx`; si no, sale con 1.
  - CLI: `python -m analisis.trazabilidad --log L --idx N [--publicable] --reporte pruebas/resultados/AAAA-MM-DD-trazabilidad.md --privado datos/privado/trazabilidad.md`. El detalle completo de una señal va solo a `datos/privado/trazabilidad.md`.

- [ ] **Step 1: Pruebas que fallan:**
  - `test_trazabilidad_gobmx_muestra_cadena_completa` (6 pasos encontrados); `test_paso_0_relee_el_log_y_compara_tbs` (`httpx.MockTransport` con una entrada sintética; tbs igual → `encontrado=True`, distinto → `False`); `test_paso_faltante_se_reporta_sin_lanzar` (entrada ya caducada: `encontrado=False`); `test_publicable_rechaza_cert_con_san_fuera_de_gobmx`.
  - `test_trazabilidad_redacta_senal`: el Markdown versionado no trae el dominio, ni el log, ni el índice, ni una cadena hexadecimal de 16 o más caracteres, ni un entero de 6 o más cifras, ni una hora (`\d\d:\d\d`), ni nada que `validar` marque; y cambiar el dominio, el hash y el índice de la señal de entrada no cambia el reporte versionado.
- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest pruebas/unit/test_trazabilidad.py -v` → `ModuleNotFoundError: analisis.trazabilidad`.
- [ ] **Step 3: Implementar y correr.** `uv run pytest -q` → todo pasa.
- [ ] **Step 4: Corrida final** (Mié 16; el Lun 14 se hace igual como respaldo, escribiendo a `datos/privado/agregados-ensayo.json` y luego a `publico/` si vale como entrega por D36), en este orden y el mismo día:
  0. En la Mac: árbol limpio, `git rev-parse HEAD > VERSION_CODIGO`; traer lo pendiente de la VM (ida y vuelta) y rsync del código.
  1. Elegir los casos de trazabilidad antes de la carga, por `log_timestamp` (no por `not_before`): un certificado `gob.mx` con `log_timestamp` de menos de 6 h, todos sus SANs bajo `gob.mx` y una dependencia revisada; y una señal con la misma condición de tiempo (D35). Se anotan `log_id` e `idx` (los de la señal, solo en `datos/privado/`).
  2. `uv run python -m procesamiento.descargas --todas` (el 69-B y los contratos de ese día; el manifiesto agrega entradas). Si una descarga falla, cambia de columnas o la limpieza sale de los rangos de la Tarea 4, la corrida usa la última descarga verificada (`--fecha` del 10-dic) y la nota de método dice el corte usado; no se detiene.
  3. `procesamiento.limpieza` y `procesamiento.emisores`.
  4. `free -m` ≥ 4096; Neo4j en escritura; `cargar_neo4j --reemplazar` con `cargar_dependencias(solo_revisadas=True)`.
  5. Neo4j en solo lectura; `pytest -m neo4j pruebas/integracion_neo4j -v` → todo pasa. Comprobar que los dos casos del paso 1 tienen nodo y que la celda de la consulta 4 del caso `gob.mx` no está suprimida; si no, se elige otro con la misma condición.
  6. `analisis.consultas` con `--hasta` = hora de la carga; `analisis.exportar_agregados --commit "$(cat VERSION_CODIGO)"` → sale con 0.
  7. Trazabilidad de los dos casos, a menos de 12 h del paso 1; solo la de `gob.mx` va con `--publicable`. Esperado: 6 pasos con `encontrado=True` en la de `gob.mx`. Si pasaron más de 12 h, se repite desde el paso 1. Si la VM o `entradas` fallan, se usa como evidencia el caso `gob.mx` del ensayo del Lun 14.
  8. `docker compose --profile analisis stop neo4j`.
- [ ] **Step 5: Traer a la Mac.** `analisis.fugas` en la VM → 0. Copiar solo `publico/agregados.json`, su `.sha256`, el manifiesto, `emisores.csv` y los reportes de `pruebas/resultados/`. `chmod 700 datos/privado` en la VM.
- [ ] **Step 6:** en la Mac, `uv run python -c "from analisis.contrato import validar; import json; print(validar(json.load(open('publico/agregados.json'))))"` → `[]`; `fuente_commit` es un commit de la rama y `git diff <fuente_commit> HEAD -- analisis procesamiento deteccion` está vacío.
- [ ] **Step 7: Commit.** `feat: carga final, agregados.json y trazabilidad de un certificado`

### Task 13: README de las etapas 4 y 5

Modelo: Opus 5.5, esfuerzo medium. Jue 17-Vie 18.

**Files:**
- Modify: `README.md`, `docs/superpowers/specs/2026-11-15-huella-digital-design.md`, `docs/arquitectura.md`, `docs/investigacion/2026-11-15-lectura-papers.md`

- [ ] **Step 0:** quitar los RFC y los nombres de empresas de `docs/investigacion/2026-11-15-lectura-papers.md` (líneas 570-571); queda «(ejemplos en la fuente)». El historial (`d22cc01`) los conserva: por eso este repo sigue privado (D27).
- [ ] **Step 1: Claude** escribe la plomería del README:
  - §3: enlaces a la 69-B, a los contratos (`norah`), a INEGI y a la descarga.
  - §4: los datasets estáticos (columnas que se usan, codificación, corte, licencia), la ética de la 69-B (situación) y la minimización de personas físicas.
  - §6: el contrato (`publico/CONTRATO.md`), la versión y el sha256 del JSON publicado.
  - §7: el modelo del grafo (diagrama mermaid), el ciclo de solo lectura, el WCC con exclusiones, la trazabilidad, las latencias puntuales, y cada consulta con su texto completo, su motor y qué parte agrega el motor y cuál el job (la consulta 2 lee por partición en CQL y la agrega el job, como dice el spec §5.5). Un «Cómo probarlo» con los comandos de carga, consultas y export. Los conteos de pruebas, al día.
  - §8: límites. Firma vacía y fecha de inicio; ventana de CT de semanas y regímenes del detector; «nuevo» = «con certificado en la ventana»; la consulta 3 compara certificados con precertificados del log mayor; `detectado_en` es `not_before`; SANs perdidos cuando dos certificados comparten `not_before` y dominio (Plan 2, menor #4); Quinto Elemento solo como método; Censo 2020 frente a CONAPO; la nota vieja de 2027h2.
  - Nuevas secciones «Etapa 4» (enlaza los dos reportes de limpieza, stream y estáticos) y «Etapa 5» (enlaza cada resultado de `pruebas/resultados/` y cada SVG de la Tarea 14 junto a su consulta).
- [ ] **Step 2: Claude** actualiza el spec: 69-B (15,126 filas al 31-oct-2026), URLs `norah` y ComprasMX 2026 por enlace directo (§5.4 y Anexo B), el modelo con `:Llave`, `poblacion_censo2020.csv` y la estructura real (§5.9). También `docs/arquitectura.md`.
- [ ] **Step 3 [André]:** escribe los hallazgos de las 5 consultas, el README analítico (qué dicen los números y qué no) y la presentación. Claude solo revisa que ninguna cifra contradiga el JSON y corre `analisis.fugas` sobre `README.md` y `presentacion/` (incluidas las capturas y las diapositivas, con la regla de demos). La presentación no usa capturas del tablero con el ejemplo.
- [ ] **Step 4: Revisión final de la rama** con Fable 5.2 high, el Review Focus y `analisis.fugas` sobre todo el árbol. Después, merge de André.
- [ ] **Step 5: Commit.** `docs: etapas 4 y 5 en el README y spec al día`

### Task 14: gráficas estáticas desde `agregados.json` (etapa 5; H53)

Modelo: Haiku 5.5, esfuerzo low. Mar 15 con el ejemplo; Mié 16 con el real. Requiere la Tarea 1. Respaldo del tablero si su despliegue falla.

**Files:**
- Create: `analisis/graficas.py`, `publico/graficas/*.svg`
- Modify: `pyproject.toml` (`uv add --dev matplotlib`)
- Test: `pruebas/unit/test_graficas.py`

- Lee solo `publico/agregados.json` (ya suprimido); nunca Cassandra, Neo4j ni `datos/privado/`.
- Una gráfica por bloque: consulta 1 (barras por rango de tamaño), consulta 2 (líneas por semana y marca, cortadas por régimen), consulta 3 (barras de `por_millon` por CA), consulta 4 (barras de subdominios por dependencia), consulta 5 (barras por situación y momento) y estados (barras de `por_100k`).
- `"<5"`, `"x"` y `null` se dibujan como «suprimido», nunca como 0. Con `sintetico: true` la gráfica lleva la marca «EJEMPLO».

- [ ] **Step 1: Pruebas que fallan:** `test_celda_suprimida_no_se_dibuja_como_cero`; `test_svg_pasa_validar` (el texto del SVG no trae nada que `analisis.contrato.validar` ni `analisis.fugas.revisar_texto` marquen); `test_ejemplo_lleva_marca_ejemplo`.
- [ ] **Step 2: Correr y ver que fallan,** implementar, correr. `uv run pytest -q` → todo pasa.
- [ ] **Step 3: Generar** con el ejemplo (Mar 15) y con el real (Mié 16): `uv run python -m analisis.graficas --entrada publico/agregados.json --salida publico/graficas`.
- [ ] **Step 4: Commit.** `feat: gráficas estáticas de las 5 consultas y el mapa`

---

## Fuera de este plan

- **La página del tablero** en `butronand-png/huella-digital-tablero` (D27): plan aparte (se escribe el Jue 10), con Sonnet 5.5 medium; fechas en el Calendario. Empieza con `publico/agregados.ejemplo.json` desde el Jue 10. Sigue el patrón de `datos-mexico-site` para que la página se pueda mudar ahí (JSON copiado a `lib/huella/` con su procedencia, página estática, componentes de mapa, líneas y barras con MapLibre y Recharts) y lleva una prueba `pruebas/huella.test.mjs` de fuga. Como es otro repo, el plan del tablero resuelve de dónde sale la geometría estatal: copiarla del sitio con el permiso del dueño o bajar la de INEGI (Marco Geoestadístico, simplificada). Si es la de INEGI, la extracción de `00ent` vuelve a ese plan, no a este. El build de producción falla si `sintetico` es `true`; mientras tanto la página muestra una banda fija «Datos sintéticos de prueba». La prueba de fuga del sitio la escribe Opus 5.5 high y la audita Fable 5.2 high.
- **Validación diferida a 7 y 30 días** con Safe Browsing v5: Plan 4, como dice el Plan 2.
- **Artículo para la OECD** (cierra el 8-ene-2027).
- **Pendientes de la etapa 3 que no piden las etapas 4 y 5:** `nodetool repair` diario de `system_auth` y de las tablas sin TTL, métricas de disco y del dato más viejo, la prueba mixta de carga (C06/D18) y los scripts que todavía tienen fijos los logs 2027h1. Se declaran en el README si no entran.
- **Ciclo diario automático** de carga y export: aquí se corre a demanda.
- **Llevar `exclusiones_wcc.txt` al detector:** cambia `detector_version` y exige reconstruir los 4 consumidores; después de la entrega.
- **Redistribuir datos de Quinto Elemento:** su base no declara licencia; solo se cita.
- **Relleno desde el 21-nov:** D25 del Plan 2.
- **Divulgación responsable** de campañas activas (spec §7: Safe Browsing y abuse del registrar o del banco): la decide André caso por caso, fuera de este plan.
