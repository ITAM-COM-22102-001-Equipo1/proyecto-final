# La huella digital del dinero público

**Riesgos de fraude y de opacidad alrededor del dinero público, vistos desde los logs de Certificate Transparency**

Proyecto final · Bases de Datos No Relacionales · COM-22102-001 · ITAM · Otoño 2026

| Integrante | Clave Única |
|---|---|
| José Roberto Uribe Clemente | 214129 |
| Emiliano Sebastián Millán Giffard | 214360 |
| Gerardo André Butrón Ramírez | 217582 |

> En noviembre de 2026 el proyecto cambió de stream: de GDELT y Bluesky a Certificate Transparency. La etapa 1 original quedó en la etiqueta [`entrega-1`](https://github.com/ITAM-COM-22102-001-Equipo1/proyecto-final/tree/entrega-1).
>
> **Avance de la entrega 2.** El código (ingesta, infraestructura y pruebas) ya está en `main`.

---

## 1. Planteamiento

El proyecto lee en vivo los registros públicos de Certificate Transparency y los cruza con datos abiertos para estudiar riesgos de fraude y de opacidad alrededor del dinero público. Son tres frentes y un solo pipeline:

1. **Suplantación.** ¿Qué dominios recién certificados imitan al SAT, a los bancos, a los programas sociales o a gob.mx, y se agrupan en campañas?
2. **La huella digital del Estado.** ¿Qué dependencias estrenan subdominios `*.gob.mx` frente a lo que contratan en tecnología?
3. **Proveedores de riesgo.** ¿Qué parte del gasto en tecnología fue a proveedores de la lista 69-B del SAT? Este frente usa solo datos estáticos, no el stream.

No se promete detectar corrupción con certificados: una señal no es un fraude. El resultado público será un tablero de solo agregados (sección 6). Hoy está construida y probada la base común (ingesta, replicación y pruebas de recuperación); los tres frentes todavía no tienen resultados.

## 2. Selección del stream

El stream son los logs públicos de **Certificate Transparency (CT)**. Cuando una autoridad certificadora (CA) emite un certificado TLS de confianza pública, lo registra en logs de CT y recibe a cambio una prueba firmada (SCT). Chrome rechaza los certificados que no traen SCT de logs de operadores distintos (Google, s. f.-b), así que casi todo sitio nuevo con HTTPS deja huella en CT, en tiempo casi real.

Eso sirve al proyecto porque un sitio que se hace pasar por el SAT, por un banco o por un programa social casi siempre necesita HTTPS: su certificado aparece en CT antes o poco después de que el sitio entre en operación.

**Requisitos de la rúbrica**

| Requisito | Cómo lo cumple CT |
|---|---|
| Datos reales | Certificados emitidos por CAs reales, leídos de logs en producción |
| Al menos 10 atributos por evento | 17 atributos (sección 4.3) |
| Al menos 1 evento por segundo en promedio | 472.5 eventos/s en la tarde y 496.1 en la madrugada entre los dos logs, en dos mediciones de 60 minutos (sección 5) |

**Logs elegidos.** Son dos shards 2027h1: reciben los certificados que vencen en el primer semestre de 2027.

| Log | Operador | Protocolo | Por qué |
|---|---|---|---|
| Elephant2027h1 | Sectigo | RFC 6962 (`get-sth` y `get-entries`) | Es la API clásica de CT y ejercita el primer adaptador |
| ParcelYard2027h1 | Google | static-ct-api (*tiles* de 256 entradas) | Google y Let's Encrypt ya solo publican logs *tiled*; ejercita el segundo adaptador |
| Monument2027h1 (respaldo) | Sectigo | static-ct-api | Reemplaza a Elephant si pasa a solo lectura; se leyó con nuestro código el 16-nov |

Wyvern se descartó porque es más lento que lo que crece. El cambio de un log a otro está descrito en el [documento de diseño](docs/superpowers/specs/2026-11-15-huella-digital-design.md) (el "spec"), sección 5.1.

## 3. Enlaces a las APIs y a la documentación

- Lista oficial de logs (Google, v3): https://www.gstatic.com/ct/log_list/v3/log_list.json
- RFC 6962, *Certificate Transparency*: https://www.rfc-editor.org/rfc/rfc6962
- static-ct-api, la API de los logs *tiled*: https://c2sp.org/static-ct-api
- Política de CT de Chrome: https://googlechrome.github.io/CertificateTransparency/ct_policy.html
- Política de logs de Chrome (obligaciones de los operadores): https://googlechrome.github.io/CertificateTransparency/log_policy.html
- Elephant2027h1: https://elephant2027h1.ct.sectigo.com/ (cabeza firmada en `ct/v1/get-sth`)
- ParcelYard2027h1: https://storage.googleapis.com/parcelyard2027h1.prod.certificate.transparency.goog/checkpoint (la cabeza firmada; la raíz del log no abre en el navegador)
- Monument2027h1 (respaldo): https://monument2027h1.mon.ct.sectigo.com/checkpoint (la cabeza firmada)
- Configuración de los logs en este repo: [`ingesta/config.yaml`](ingesta/config.yaml)

## 4. Descripción del stream

### 4.1 Resumen

Cada evento es una entrada de un log de CT: un certificado final (`x509`) o un precertificado (`precert`) que una CA envió al log. El log le asigna un índice consecutivo y una hora firmada. Un consumidor por log lee las entradas en bloques de 256, interpreta el certificado y produce un evento de 17 atributos que se guarda en Cassandra.

El mismo certificado suele aparecer varias veces: como precertificado y como certificado final, y en varios logs. Por eso el evento se identifica por `(log_id, idx)` y el certificado por `tbs_sha256`, que es igual para un precertificado y su certificado final.

### 4.2 Origen y autoría

- **Operadores de los logs.** Sectigo opera Elephant y Monument; Google opera ParcelYard. Cada operador firma cada entrada (SCT) y la cabeza del árbol (STH en RFC 6962, *checkpoint* en los logs *tiled*), así que cualquiera puede comprobar que el log no se alteró (Laurie et al., 2013).
- **Autores del contenido.** Las CAs emiten los certificados a petición de quien controla cada dominio. En un tile de muestra de ParcelYard (256 entradas del 15-nov-2026) los emisores fueron Let's Encrypt (129), Google Trust Services (97), GoDaddy (19), Sectigo (2) y otros (9).
- **Términos de uso.** Los logs son públicos por diseño, para que cualquiera los audite (Laurie et al., 2013). Ni Sectigo ni Google publican términos específicos para leerlos (revisado el 17-nov-2026), y los términos generales del sitio web de Sectigo no mencionan los logs. A los dos les aplica la política de logs de Chrome: un log incluido no puede poner condiciones para obtener ni compartir sus datos, y sus límites de tasa deben dejar que un cliente bien portado lea más rápido de lo que crece el log (Google, s. f.-c). Sectigo publicó sus límites en julio de 2025: ninguno por IP y 3,000 peticiones por segundo por shard (Sectigo, 2025). Google no publica sus cuotas. El consumidor lee en serie, se identifica con un `User-Agent` descriptivo y, ante HTTP 429 o 5xx, reintenta con espera exponencial.
- **Lo que el proyecto no hace.** No redistribuye certificados ni publica dominios: guarda metadatos y publica solo agregados (sección 6).

### 4.3 Diccionario de datos

Origen: **hoja** es la envoltura que pone el log; **certificado** sale del certificado X.509; **calculado** lo produce el consumidor.

| Atributo | Tipo | Origen | Descripción | Ejemplo ilustrativo |
|---|---|---|---|---|
| `log_id` | texto | configuración | Identificador del log en `ingesta/config.yaml` | `parcelyard2027h1` |
| `idx` | entero | hoja | Posición de la entrada en el log; con `log_id` identifica el evento | `822838600` |
| `log_timestamp` | fecha y hora UTC | hoja | Hora en que el log incorporó la entrada, firmada por el log | `2026-11-15T21:00:59.304Z` |
| `entry_type` | categórica | hoja | `x509` (certificado final) o `precert` (precertificado) | `precert` |
| `tbs_sha256` | texto hex | calculado | SHA-256 del TBS sin las extensiones *poison* ni SCT; igual para un precertificado y su certificado final | `9c1e…` (64 caracteres) |
| `spki_sha256` | texto hex | calculado | SHA-256 de la llave pública (SubjectPublicKeyInfo) | `4b7a…` (64 caracteres) |
| `serial` | texto hex | certificado | Número de serie que asigna la CA | `3f2a…` |
| `issuer_dn` | texto | certificado | Nombre distinguido del emisor (RFC 4514) | `CN=YR2,O=Let's Encrypt,C=US` |
| `issuer_cn` | texto | certificado | Nombre común del emisor | `YR2` |
| `not_before` | fecha y hora UTC | certificado | Inicio de la vigencia, lo declara la CA | `2026-11-15T20:02:28Z` |
| `not_after` | fecha y hora UTC | certificado | Fin de la vigencia | `2027-02-13T20:02:27Z` |
| `subject_cn` | texto | certificado | Nombre común del sujeto; puede faltar | `portal-pagos.example` |
| `sans` | lista de texto | certificado | Nombres DNS de la extensión SubjectAltName | `["portal-pagos.example", "www.portal-pagos.example"]` |
| `key_type` | categórica | certificado | `rsa`, `ec`, `ed25519` u `otro` | `ec` |
| `validation_type` | categórica | calculado | `DV`, `OV`, `EV` o `desconocido`, según el OID de política del CA/Browser Forum | `DV` |
| `parse_error` | booleano | calculado | `true` si el certificado no se pudo leer; el evento se guarda igual | `false` |
| `ingest_ts` | fecha y hora UTC | calculado | Hora en que el consumidor procesó la entrada | `2026-11-15T21:01:12Z` |

Si `parse_error` es `true`, el evento lleva además `raw_b64`, el certificado completo en base64, para no perderlo. Los ejemplos usan un dominio ficticio (`.example` está reservado por el RFC 2606) y valores con la forma real.

### 4.4 Variables cuantitativas

| Variable | Cómo se obtiene | En el tile de muestra |
|---|---|---|
| Nombres por certificado | número de elementos de `sans` | mediana 2, máximo 8 |
| Vigencia en días | `not_after − not_before` | mínimo 85, mediana 90, máximo 199 |
| Retraso de registro | `log_timestamp − not_before` | mediana de 59 minutos, que coincide con que Let's Encrypt atrasa `not_before` una hora |
| Latencia de la ingesta | `ingest_ts − log_timestamp` | se mide con los consumidores en marcha |
| Eventos por segundo por log | diferencias de `idx` (o del tamaño del árbol) entre cabezas firmadas | sección 5 |
| Conteos por marca, emisor o dependencia | agregados de los eventos por día o por semana | Planes 2 a 4 |

### 4.5 Variables cualitativas

| Variable | Valores | En el tile de muestra |
|---|---|---|
| `log_id` | `elephant2027h1`, `parcelyard2027h1` | un solo log |
| `entry_type` | `x509`, `precert` | 158 `x509` y 98 `precert` |
| `validation_type` | `DV`, `OV`, `EV`, `desconocido` | 251 `DV` y 5 `OV` |
| `key_type` | `rsa`, `ec`, `ed25519`, `otro` | 172 `ec` y 84 `rsa` |
| `issuer_cn` e `issuer_dn` | la CA intermedia que firmó | ver la sección 4.2 |
| `parse_error` | `true`, `false` | 0 errores |
| Derivadas | dominio registrado, TLD (`.mx`, `.gob.mx`), plataforma de *hosting* (`vercel.app`, `github.io`…), marca imitada | se calculan en los Planes 2 y 3 |

### 4.6 Texto no estructurado

Los nombres de dominio (`subject_cn` y `sans`) son texto libre que elige quien registra el dominio, dentro de las reglas del DNS. Ahí está la señal de suplantación:

- **Tokens.** El nombre se parte por puntos y guiones: `sat-pagos-mx.example` da `sat`, `pagos`, `mx` y `example`.
- **Punycode.** Los nombres con caracteres fuera de ASCII llegan codificados como `xn--…` y se decodifican antes de compararlos.
- **Homoglifos.** Las letras de otros alfabetos que se ven iguales, como la `а` cirílica y la `a` latina, se normalizan con una tabla de confusables.
- **Comodines y plataformas.** `*.` cubre todos los subdominios. En las plataformas de *hosting* gratuito la marca se busca en el subdominio (Nowak et al., 2026).

`issuer_dn` es texto semiestructurado: pares `CN=…`, `O=…` y `C=…`. El detector que usa todo esto se construye en el Plan 2.

### 4.7 Series temporales

Cada evento trae tres relojes:

| Reloj | Quién lo pone | Para qué sirve |
|---|---|---|
| `log_timestamp` | el log, con su firma | Base de las tasas y de las series: es el orden real de llegada |
| `not_before` | la CA | Cuándo empieza a valer el certificado; puede venir atrasado |
| `ingest_ts` | el consumidor | Latencia y salud del pipeline |

Con ellos se construyen los eventos por segundo de cada log (sección 5), los certificados por marca imitada por día y los subdominios `gob.mx` nuevos por dependencia por semana. Un log tiene hasta 24 horas para incorporar un certificado (*maximum merge delay*), así que las últimas 24 horas de cualquier serie pueden estar incompletas.

### 4.8 Consideraciones éticas

Reglas vigentes (diseño, sección 7):

- Solo se trabaja con metadatos de certificados.
- Nunca se visitan los sitios detectados, y se habla de "señales de suplantación", no de fraude confirmado.
- El tablero público muestra solo agregados, nunca listas de dominios activos ni acusaciones contra proveedores concretos.
- Para la lista 69-B se respeta la situación de cada contribuyente ("presunto" no es "definitivo").
- Los RFC de personas físicas son datos personales y no se publican.
- No se versionan dominios activos con señal ni los feeds de phishing.

Pendiente de decisión del equipo: el plazo de supresión de lo que no caduca solo (las tablas `entradas` y `por_dominio` caducan a las 24 horas) y el manejo de la divulgación responsable.

## 5. Caudal medido

La tasa se calcula con la hora firmada de cada cabeza del log, en ventanas de al menos 120 segundos entre cabezas distintas ([`pruebas/carga/medir_tasa.py`](pruebas/carga/medir_tasa.py)). El reloj local no sirve: Elephant publica una cabeza nueva cada ~2 minutos y daría ventanas de 0 eventos.

| Log | Corrida de prueba (16-nov, 5 min) | Medición oficial de la tarde (17-nov, 60 min) | Medición oficial de madrugada (18-nov, 60 min) |
|---|---|---|---|
| elephant2027h1 | 188.3 eventos/s | 226.0 eventos/s | 239.2 eventos/s |
| parcelyard2027h1 | 276.9 eventos/s | 246.5 eventos/s | 256.9 eventos/s |
| **Total** | **465.2 eventos/s** | **472.5 eventos/s** | **496.1 eventos/s** |

Cada celda es la media de las ventanas de ese log, y el total es la suma de las medias.

La medición de la tarde fue el martes 17 de noviembre de 16:23 a 17:26, hora del centro de México (22:23 a 23:26 UTC). Llegaron las 121 lecturas esperadas de cada log, sin ninguna fallida ([resumen](pruebas/resultados/2026-11-17-2223Z-tasa-resumen.md)). En eventos por segundo:

| Log | Media | Mediana | p95 | Mínimo | Ventanas |
|---|---|---|---|---|---|
| elephant2027h1 | 226.0 | 223.2 | 268.6 | 183.4 | 24 |
| parcelyard2027h1 | 246.5 | 246.0 | 284.0 | 210.2 | 30 |

La medición de madrugada fue el miércoles 18 de noviembre de 03:00 a 04:02, hora del centro de México (09:00 a 10:02 UTC). También llegaron las 121 lecturas de cada log ([resumen](pruebas/resultados/2026-11-18-0900Z-tasa-resumen.md)):

| Log | Media | Mediana | p95 | Mínimo | Ventanas |
|---|---|---|---|---|---|
| elephant2027h1 | 239.2 | 237.4 | 275.5 | 192.3 | 30 |
| parcelyard2027h1 | 256.9 | 254.2 | 282.9 | 229.6 | 30 |

La madrugada en México no fue la hora más tranquila: el total salió 5 % arriba del de la tarde. Los logs reciben certificados de todo el mundo, y las 09:00 UTC son media mañana en Europa.

El mínimo de la rúbrica es 1 evento por segundo en promedio, y hasta la ventana más lenta de las dos mediciones (183.4 eventos/s, en Elephant, en la tarde) lo rebasa por mucho. Las lecturas crudas y las ventanas de cada medición están en CSV en [`pruebas/resultados/`](pruebas/resultados/).

## 6. Publicación en Datos México

El resultado público es un tablero de **solo agregados** en datosmexico.org, el observatorio de datos abiertos creado por integrantes de este equipo. Tiene que estar completo, con gráficas y mapa por estado, para la presentación final.

- Este repo producirá `publico/agregados.json` (todavía no existe; es de las etapas siguientes): conteos por marca y por día, campañas, subdominios `gob.mx` nuevos por dependencia y los agregados de las consultas 4 y 5.
- El sitio solo lee ese JSON; nunca se conecta a Cassandra ni a Neo4j.
- Nunca se publican dominios, RFC ni nombres. Las celdas con menos de 5 casos se suprimen (propuesta).

## 7. Arquitectura (etapa 2)

```mermaid
flowchart LR
  L[Logs de CT] --> C[Consumidores<br>uno por log]
  C --> K[(Cassandra 5.0.9<br>3 nodos, RF 3)]
  K --> V[Verificador<br>de cobertura]
  K --> N[(Neo4j + GDS<br>bajo demanda)]
  K --> E[Export]
  N --> E
  E --> A[agregados.json]
  A --> T[Tablero en<br>datosmexico.org]
```

Hoy existen los consumidores, Cassandra, el verificador y Neo4j con GDS (sin el grafo real). La carga del grafo, el export, `agregados.json` y el tablero están planeados; el detalle está en [`docs/arquitectura.md`](docs/arquitectura.md).

- **Ingesta.** Cassandra 5.0.9 con 3 nodos y factor de replicación 3. Lee y escribe con `LOCAL_QUORUM`, así que aguanta un nodo caído. La tabla `entradas` vive 24 horas (TTL) y compacta por ventanas de una hora (TWCS). En `por_dominio`, la partición más grande midió como mucho 7.0 MB en una hora, en producción; en un día serían unos 170 MB, repartidos en 24 ventanas. Cassandra procesa cada ventana por separado, y el umbral que fijamos para ese pedazo es de ~100 MB. La primera página del dominio más caliente se lee en ~7 ms y su partición completa (~345,000 filas) en menos de 6 s ([medición](pruebas/resultados/2026-11-22-1816Z-particion-por-dominio.md); en dev había dado 14.5 MB por hora, [medición](pruebas/resultados/2026-11-18-particion-por-dominio.md)).
- **Producción.** Una VM de Azure for Students (`Standard_B4ps_v2`: 4 vCPU ARM64 y 16 GB) corre todo en Docker Compose: los 3 nodos, los dos consumidores, el verificador y Neo4j bajo demanda. La ingesta real corre desde el 21-nov. La compuerta de capacidad pasó con una hora de ingesta y Neo4j prendidos: sin OOM ni reinicios, p95 de CPU de 37 % y al menos 9.1 GB de memoria libre ([resultado](pruebas/resultados/2026-11-21-2146Z-capacidad-resumen.md)). La guía para crearla y operarla está en `infra/azure.md`.
- **Sharding.** Con RF 3 en 3 nodos, cada nodo guarda todo y el reparto no se ve. Para mostrarlo, un keyspace `demo` con RF 2 y 10,000 dominios reales: cada dominio vive en exactamente 2 nodos y cada nodo guarda la parte del anillo que le toca (59 a 76 %). El anillo y `nodetool status` dan lo mismo (64.7 / 59.3 / 76.0 %), y lo que quedó en el disco de cada nodo coincide dentro del 1 % que se equivoca el estimador de `tablestats` ([resultado](pruebas/resultados/2026-11-22-0049Z-sharding.md)).
- **Alta disponibilidad.** Con la ingesta real corriendo, se mató un nodo con SIGKILL y se dejó caído 10 minutos. La ingesta no se detuvo (292,617 entradas confirmadas con el nodo caído) y no hubo un solo error. Al volver, los otros dos nodos le entregaron 152 MiB de hints en unos 4 minutos, y las particiones escritas quedaron iguales en las 3 réplicas: 0 faltantes y 655,360 de 655,360 índices leídos en `ALL` ([resultado](pruebas/resultados/2026-11-22-0335Z-caida-nodo.md)).
- **Sin pérdida.** Cada consumidor guarda su avance solo después de que Cassandra confirmó las escrituras, y un verificador detecta huecos en los índices. La prueba de caos (matar al consumidor con SIGKILL a mitad de un bloque) dio 0 huecos en los dos logs, primero en desarrollo y después en producción, donde Docker lo reinició solo y retomó desde su checkpoint ([elephant](pruebas/resultados/2026-11-22-1732Z-caos-elephant2027h1.md), [parcelyard](pruebas/resultados/2026-11-22-1736Z-caos-parcelyard2027h1.md)). En producción, el verificador lleva 155 buckets (~10.1 millones de entradas) sin un solo faltante ([conteo](pruebas/resultados/2026-11-22-0406Z-conteos-bucket.csv)).
- **Control de accesos.** Roles separados en Cassandra (`ingestor`, `analista` y `ct_admin`, más un administrador). Neo4j Community no tiene roles (`SHOW ROLES` responde "Unsupported administration command"), así que el control es del servidor: contraseña obligatoria y la base en solo lectura, que solo se abre al reiniciar Neo4j para cargar. En solo lectura fallan `CREATE`, `MERGE`, `SET`, `DELETE`, `CREATE INDEX` y `gds.wcc.write`, y GDS sí corre en modos `stream` y `mutate`, que trabajan en memoria. Lo prueban 11 tests contra el Neo4j de producción ([resultado](pruebas/resultados/2026-11-22-0018Z-neo4j-acceso.txt)).
- **Procesamiento (OLAP).** Neo4j Community 5.26 con GDS 2.13.15 (el jar va fijado por checksum en la imagen), prendido solo cuando se analiza. Lo distribuido es la ingesta en Cassandra; Neo4j corre en una sola instancia porque el grafo previsto es de miles de nodos.
- **CAP.** Tolerancia a particiones siempre. Cassandra es AP con consistencia ajustable, y aquí se ajustó con quórum (RF 3 y `LOCAL_QUORUM`): con 1 de 3 nodos caído el sistema sigue disponible y consistente; con 2, se prefiere consistencia a disponibilidad. Neo4j, en una sola instancia, es CP en la práctica.
- **Detalle.** Diagramas, tablas, roles, la justificación con el teorema CAP y la del motor OLAP y el procesamiento distribuido: [`docs/arquitectura.md`](docs/arquitectura.md).

**Cómo probarlo en una Mac**

Requisitos: una Mac con Apple Silicon (es donde se probó), [uv](https://docs.astral.sh/uv/) y Docker Desktop prendido, con al menos 3 GB de memoria para Docker y el puerto 9042 libre. `uv` instala solo la versión de Python. Los comandos se corren desde la raíz del repo, recién clonado.

```bash
infra/generar_env.sh                                              # crea .env con contraseñas aleatorias
uv run pytest                                                     # pruebas unitarias: 104 pasan
docker compose up -d --build --wait --wait-timeout 300 cassandra  # Cassandra de desarrollo
uv run --env-file .env python infra/init_db.py --rf 1 --ttl 7200 --gc-grace 3600  # roles, keyspace y tablas (solo en la Mac)
uv run --env-file .env pytest -m 'not neo4j'                        # suite completa: 136 pasan (Neo4j se prueba en la VM)
docker compose down -v                                            # al terminar: apaga Cassandra y borra los datos de prueba
```

## 8. Limitaciones conocidas

- **Es una muestra, no un censo.** Se leen 2 logs. Cada certificado público va a varios logs, pero no necesariamente a estos dos.
- **Los shards son por semestre.** Los 2027h1 solo reciben certificados que vencen en el primer semestre de 2027. Desde mediados de diciembre una parte de los certificados nuevos se va a los shards 2027h2, que habrá que agregar.
- **Elephant puede pasar a solo lectura.** Si pasa, se cambia a Monument con el procedimiento del spec, sección 5.1.
- **Las últimas 24 horas pueden estar incompletas**, por el plazo que tienen los logs para incorporar un certificado.
- **Una señal no es un fraude.** CT dice que existe un certificado, no qué contiene el sitio, y los sitios nunca se visitan.
- **Tres nodos en un solo servidor.** Demuestran replicación y sharding, no tolerancia a la caída del servidor físico.
- **Neo4j Community no separa permisos.** Cualquier usuario autenticado puede administrar usuarios, así que solo existe `neo4j`, su contraseña vive en el `.env` de la VM y el puerto solo escucha en la propia VM. Enterprise daría roles de solo lectura por usuario.

## Referencias

C2SP. (s. f.). *Static CT API*. https://c2sp.org/static-ct-api

Eastlake, D. y Panitz, A. (1999). *Reserved Top Level DNS Names* (RFC 2606). Internet Engineering Task Force. https://www.rfc-editor.org/rfc/rfc2606

Google. (s. f.-a). *Certificate Transparency log list (v3)*. https://www.gstatic.com/ct/log_list/v3/log_list.json

Google. (s. f.-b). *Chrome Certificate Transparency Policy*. https://googlechrome.github.io/CertificateTransparency/ct_policy.html

Google. (s. f.-c). *Certificate Transparency Log Policy*. https://googlechrome.github.io/CertificateTransparency/log_policy.html

Laurie, B., Langley, A. y Kasper, E. (2013). *Certificate Transparency* (RFC 6962). Internet Engineering Task Force. https://www.rfc-editor.org/rfc/rfc6962

Nowak, M., Mazurczyk, W. y Syta, E. (2026). *Phishing in the noise: Analysis of CT-based phishing detection performance on free hosting platforms* (Cryptology ePrint Archive, Paper 2026/1501). https://eprint.iacr.org/2026/1501

Sectigo. (2025, 9 de julio). *Improving Sectigo's RFC6962 logs and introducing CF_CTile* [Publicación en foro]. Grupo ct-policy de Chromium. https://groups.google.com/a/chromium.org/g/ct-policy/c/-N1YTYNeVl4
