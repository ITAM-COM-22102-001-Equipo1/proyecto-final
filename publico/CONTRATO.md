# Contrato de `agregados.json`

Versión del contrato: **3.0.0** (`VERSION_CONTRATO` en `analisis/contrato.py`).

Este archivo describe el JSON público del proyecto. El esquema formal es `agregados.schema.json` (JSON Schema 2020-12). El tablero lee solo este JSON.

## Archivos

- `agregados.schema.json`: el esquema. Toda clave de primer nivel es obligatoria.
- `agregados.ejemplo.json`: un ejemplo con datos sintéticos, para construir el tablero antes de tener los datos reales. Trae `sintetico: true`.
- `agregados.json`: el real. Sale de la VM con `analisis.exportar_agregados` (Tarea 12) y trae `sintetico: false`.

**El tablero no publica un archivo con `sintetico: true`.** El ejemplo usa los ids reales de marcas y entidades (el tablero los necesita), pero cada `nombre` termina en «(sintético)», las autoridades certificadoras se llaman «CA de ejemplo A…E» y las dependencias «Dependencia de ejemplo N» (siglas `EJN`). El ejemplo usa N de 1 a 6; `validar` acepta de 1 a 8 en un documento sintético (`DEL_EJEMPLO`).

## Reglas de publicación

- Solo agregados. Nunca dominios, RFC ni nombres de proveedores o personas.
- Un conteo de 1 a 4 sale como `"<5"`.
- En un desglose cuyo total se publica, otra celda sale como `"x"` si la resta del total despejaría una celda oculta. `"x"` vale 5 o más. En un desglose común, la `"x"` que acompaña a un `"<5"` es la menor de las celdas grandes; pero no toda `"x"` lo es: `estados.sin_estado` sale `"x"` con cualquier valor, un total oculto es `"x"` y es mayor que sus partes, y en el mapa la otra celda grande de una fila puede ser la mayor. `despejes` sí supone «la menor» en cada desglose con total visible: es lo que haría quien la crea, y así peca de precavido (puede avisar de un despeje que no existe, nunca callar uno que sí).
- Esa `"x"` de primera etapa acompaña a un solo `"<5"`. Si un desglose necesitara una segunda `"x"`, o no hubiera cómo ocultar sin que se despeje, el export se detiene sin escribir nada: esa `"x"` de más solo aparece cuando el resto era forzado, así que verla lo despejaría. La regla para esos casos está pendiente de decisión.
- En el mapa, si un nivel tiene de 1 a 4 y el total de la entidad es menor que 10, el total también sale `"x"` (y la otra celda grande también). Si los dos niveles se despejarían del total, pasa lo mismo.
- Un monto sale `null` si su celda tiene menos de 5 proveedores distintos. Si un monto queda `null` y el total se publica, el menor de los otros montos también sale `null`.
- Una tasa, proporción o mediana sale `null` si su conteo publicado no es un entero, o si su grupo tiene menos de 5.
- Cada bloque lleva una nota de método en `notas`.
- Las fuentes se citan por nombre (por ejemplo, «INEGI, Censo de Población y Vivienda 2020»), nunca por dirección web ni por ruta de archivo. En los textos solo pasan los literales `gob.mx` y `*.gob.mx`.
- Las palabras de acusación no se usan. Se dice «señales» y «candidatos a campaña». Las listas viven en `analisis/contrato.py` (`VOCABULARIO_PROHIBIDO`, `SUBCADENAS_PROHIBIDAS` y `RAICES_PROHIBIDAS`, que desde el 13-dic incluyen el vocabulario del contexto de la 69-B; no se copian aquí para que este archivo pase su propia compuerta) y son las mismas del tablero. Antes de buscarlas, las letras cirílicas y griegas que se ven como latinas se vuelven latinas (`CONFUNDIBLES`).

### Tipos de valor

| Tipo | Valores | Qué quiere decir |
|---|---|---|
| conteo | `0`, entero ≥ 5, `"<5"`, `"x"` | Casos (dominios, subdominios, contratos, proveedores, candidatos a campaña). Ningún conteo de casos usa otro tipo. |
| `"<5"` | texto | Hubo de 1 a 4 casos. |
| `"x"` | texto | Se oculta para que no se despeje otra celda restando. Casi siempre es 5 o más; un total oculto puede ser menor (ver reglas). |
| número o `null` | real ≥ 0 o `null` | Tasa, mediana o monto. `null` = no se publica (ver reglas). |
| entero | entero ≥ 0 | Métrica de operación (entradas leídas, faltantes, errores). No es un caso y no se suprime. |

## Campos

### Metadatos

| Campo | Tipo | Origen | Nota |
|---|---|---|---|
| `version` | texto | `VERSION_CONTRATO` | Siempre `"3.0.0"` en este contrato. |
| `sintetico` | booleano | export | `true` solo en el ejemplo. |
| `generado` | fecha y hora UTC | export | Formato `AAAA-MM-DDTHH:MM:SSZ`. |
| `fuente_commit` | 40 hexadecimales | `VERSION_CODIGO` de la VM | Commit del código que armó el JSON. |
| `regimenes[]` | lista | `analisis/regimenes.yaml` | Un régimen por combinación de reglas del detector y número de logs: `id`, `desde`, `hasta` (`null` si sigue), `detector_version`, `logs`, `niveles` y `senales` (conteo de certificados con señal del régimen; es el total de la consulta 3 de ese régimen, que cuenta certificados, no dominios). |
| `ventana_gob_mx` | objeto | tabla `gob_mx` | `desde`, `hasta` y `zona` (siempre `"UTC"`). |
| `fuentes[]` | lista | manifiesto de descargas | 69-B (`lista69b`) y contratos de 2023 a 2026 (`contratos_2023`…`contratos_2026`, uno por archivo): `id`, `nombre`, `corte`, `descargado`, `sha256`. Se citan por nombre, sin dirección web. El `corte` de la 69-B es el de su preámbulo; el de los contratos, el día de la descarga. |
| `notas[]` | lista | export | `{id, texto}`; una por bloque. |
| `preguntas` | objeto | `analisis/preguntas.yaml` | Las 5 preguntas, con claves `"1"` a `"5"`. |

### `kpis[]`

Cada KPI es `{id, nombre, valor, unidad}`. La unidad dice el tipo del valor: `dominios`, `subdominios` y `contratos` son conteos; `entradas` y `errores` son enteros sin suprimir; `por_ciento` es un número de 0 a 100. `entradas` y `errores` solo valen para `entradas`, `faltantes` y `parse_errors`, y `por_ciento` solo para `celdas_ocultas_pct.*` (`validar` lo revisa): así un KPI de casos no puede salir sin suprimir.

| `id` | Unidad | Qué cuenta |
|---|---|---|
| `senales` | dominios | Dominios distintos con nivel señal, cada uno una vez. Es el total del mapa: entidades más `sin_estado`. |
| `menciones` | dominios | Dominios con nivel mención. Aparte: no suman a las señales. |
| `entradas` | entradas | Entradas de CT leídas. |
| `faltantes` | entradas | Entradas que el verificador no encontró. |
| `parse_errors` | errores | Entradas que no se pudieron leer. |
| `senales_con_servicio` | dominios | Total de `estados.por_servicio`. Cada señal cuenta en un solo servicio. |
| `subdominios_gobmx` | subdominios | Total de `consulta_4[].subdominios` (el renglón «Dependencias sin dominio revisado» no tiene). |
| `subdominios_gobmx_estatal` | subdominios | Total de `estados.gobmx_estatal`. |
| `contratos_ti` | contratos | Total de `consulta_4[].contratos_ti`. |
| `celdas_ocultas_pct.<bloque>` | por_ciento | Qué parte de las celdas del bloque salió como `"<5"`, `"x"` o `null`. En las consultas 4 y 5 solo cuentan las celdas que podrían publicarse: no cuentan los subdominios no revisados, los montos de renglones con 0 contratos ni la proporción del conjunto fuera de TI. |

Los KPI de una consulta sin renglones en la corrida (`subdominios_gobmx` y `contratos_ti` sin la consulta 4, y `celdas_ocultas_pct` de esa consulta) no salen.

### `validacion`

Precisión en K del detector, de una muestra etiquetada a mano: `{precision_en_k, ic95_bajo, ic95_alto, k, etiquetadas, fecha, detector_version}`. El intervalo es de Wilson al 95 %. `validar` exige k ≥ 5, `etiquetadas` ≥ k, `precision_en_k` × k entero (aciertos entre k, con el redondeo a 4 decimales) y la precisión dentro de su intervalo. Sin etiquetas suficientes (menos de 5) el bloque es `null` y la nota dice «precisión no medida».

### `marcas_por_dia` y `consulta_2`

Series de dominios con señal por marca, las dos por día UTC (D38, decidida el 13-dic: un solo régimen y la consulta 2 día a día). `consulta_2` sale de Cassandra y `marcas_por_dia` de las mismas filas en memoria: cuentan lo mismo.

- `tiempos[]`: `{t, regimen, completa}`. `t` es el día UTC. `completa: true` = el día entero cae dentro del régimen y de la corrida. El último día sigue llenándose: un certificado tarda horas en aparecer en los logs.
- Si después de juntar las marcas chicas más de la mitad de las celdas siguen ocultas, la serie baja a un punto por régimen (`t` = primer día del régimen; el punto es la suma de los conteos diarios) y su nota lo dice.
- Una marca con menos de 5 dominios en más de la mitad de los días de un régimen va a la serie `otras` («Otras marcas»). Qué marcas van a `otras` y si la serie baja a un punto por régimen se decide una sola vez para los dos bloques: `marcas_por_dia` y `consulta_2` traen siempre los mismos `tiempos` y las mismas series, en el mismo orden (`validar` lo revisa).
- `series[]`: `{id, nombre, puntos[]}`. `id` es el de la marca en el catálogo, u `otras` para las marcas chicas juntas. `puntos` son conteos, uno por tiempo.
- Un dominio con dos marcas cuenta en las dos. Por eso las series no suman el total y estos bloques no publican total.
- Ninguna serie une dos regímenes del detector.
- `detectado_en` es el inicio de vigencia del certificado, no la fecha en que se vio.

### `consulta_1`: candidatos a campaña

Grupos de 3 o más dominios con señal que comparten certificado o llave.

| Campo | Tipo | Nota |
|---|---|---|
| `total` | conteo | Candidatos a campaña. Es el total de `por_tamano`. |
| `por_tamano[]` | `{rango, n}` | `rango` como `"3-4"`, `"5-9"` o `"200+"`. |
| `por_marca[]` | `{marca, n, mediana_dominios, mediana_duracion_dias}` | Ordenado por `marca`, no por `n`. Cada candidato trae al menos una marca, así que cada `n` cabe en `total` y `total` cabe en la suma de los `n`. Si `total` sale oculto, todo `n` de 5 o más sale `"x"`. Las medianas salen `null` si `n` no es un entero o es menor que 5. No publica total. |
| `componente_mayor` | conteo | Dominios del grupo más grande. |
| `excluidos_por_revision` | conteo | Grupos que la revisión a mano marcó como artefacto. |
| `revisado_a_mano` | booleano | `true` solo si algún grupo pasó de 200 dominios con señal y la revisión a mano le dio veredicto. Sin grupos tan grandes es `false`: no hizo falta revisar. |

### `consulta_3`

Un renglón por régimen y autoridad certificadora: `{regimen, ca, senales, entradas, por_millon}`, ordenados por régimen y por nombre de la autoridad, con «Otras» y `sin_mapa` al final (nunca por conteo: el orden acotaría una celda oculta entre sus vecinas). `senales` cuenta certificados con señal. Las autoridades con 1 a 4 certificados con señal se juntan en «Otras» (con `por_millon: null`) si son dos o más. `ca` es el nombre público de la autoridad, «Otras» o `sin_mapa` (certificados cuyo emisor todavía no tiene nombre público en el mapa de emisores). `entradas` es un entero sin suprimir. `por_millon` es señales por millón de entradas, y sale `null` si `senales` no es un entero. Por régimen, la suma de `senales` es `regimenes[].senales`.

### `consulta_4`

Subdominios de `gob.mx` con certificado nuevo en la ventana, por dependencia de la APF, junto a sus contratos de TI de 2023 a 2026. Las dos cifras van juntas, nunca como cociente. Un renglón por dependencia: `{dependencia, siglas, subdominios, contratos_ti, proveedores_ti, monto_ti_mxn}`.

- Solo salen las dependencias de la APF con al menos un dominio revisado a mano en el catálogo (D31), ordenadas por nombre. `siglas` es `null` si la dependencia no tiene.
- **«Dependencias sin dominio revisado»**: un solo renglón con los contratos, los proveedores distintos y el monto de las dependencias de la APF que no tienen dominio revisado. Sus `subdominios` son `null` («no revisado»): nadie buscó sus dominios, y un 0 diría que no crearon ninguno. Sus `siglas` son `null`. No entra al total de subdominios, pero sí al de contratos.
- **«Sin dependencia asignada»**: subdominios de dominios de `gob.mx` sin fila revisada (sobre todo organismos municipales y estatales, y dependencias federales sin revisar). `siglas` es `null` y no lleva contratos (0).
- Los subdominios de los gobiernos estatales no van aquí: van en `estados.gobmx_estatal`.
- `monto_ti_mxn` sale `null` con menos de 5 proveedores con contratos en pesos. Con un monto visible, `proveedores_ti` es un entero de 5 o más.
- Cada proveedor tiene al menos un contrato en su renglón (`proveedores_ti` ≤ `contratos_ti`). Si `contratos_ti` sale `"x"`, `proveedores_ti` de 5 o más también sale `"x"` (y el monto `null`): si no, acotaría los contratos ocultos.

### `consulta_5`

Gasto en contratos de la APF con proveedores (personas morales) de la lista 69-B, solo la cifra nacional (D40): `{dependencia, conjunto, situacion, momento, contratos, proveedores, monto_mxn, proporcion_gasto_ti}`.

- `conjunto`: `"ti"` (Contratos APF de TI) o `"fuera_ti"` (Contratos APF fuera de TI). Los dos no se traslapan y su unión nunca se publica: un conjunto junto con otro que lo contiene dejaría despejar una celda oculta restando. El tablero no los suma.
- `dependencia` es siempre `"Nacional"`. Hay un renglón por conjunto, situación y momento (12), también en 0; un renglón repetido no pasa `validar`.
- `situacion`: `"definitivo"` o `"presunto"`. Presunto no es definitivo. Desvirtuado y Sentencia Favorable no cuentan.
- `momento`: `"despues"`, `"antes"` o `"sin_fecha"` frente al listado. La fecha del contrato es la de firma o, si falta, la de inicio. Describe fechas, nada más.
- `momento: "despues"` con `contratos: 0` se publica como `0`, no se omite.
- `monto_mxn` sale `null` con menos de 5 proveedores con contratos en pesos («menos de 5 proveedores; no se publica el monto»). `proporcion_gasto_ti` es el monto entre todo el gasto en TI de la APF; solo va en `"ti"` (en `"fuera_ti"` siempre es `null`) y sale `null` si el monto no se publica.

### `estados`: mapa por entidad

El mapa dice a qué estado apuntan las señales, no desde dónde operan ni dónde hay víctimas.

- **`nivel1`**: atribución por dominio oficial estatal imitado. La señal imita un dominio oficial de un gobierno estatal.
- **`nivel2`**: atribución textual. El nombre trae un estado junto con un servicio estatal (predial, tenencia, placas…).
- Las demás señales no se atribuyen y cuentan en `sin_estado`.

| Campo | Tipo | Nota |
|---|---|---|
| `fuente_poblacion` | texto | «INEGI, Censo de Población y Vivienda 2020». |
| `filas[]` | `{cve, nombre, nivel1, nivel2, total, por_100k}` | `cve` es la clave INEGI de dos dígitos. `total` = `nivel1` + `nivel2`. Con un nivel de 1 a 4 y un total menor que 10, el total sale `"x"`. `por_100k` es `total` por 100 mil habitantes, y sale `null` si `total` no es un entero. |
| `sin_estado` | conteo | Señales sin estado. Las filas más `sin_estado` dan el KPI `senales`. |
| `por_servicio[]` | `{servicio, n}` | Señales por servicio estatal. Su total es el KPI `senales_con_servicio`. Casi todo nivel 2 trae servicio, así que la suma de `nivel2` suele caber en ese KPI; si con ese supuesto un `nivel2` oculto quedara en un solo valor, el KPI sale `"x"` y `por_servicio` sale vacío (`[]`). |
| `gobmx_estatal[]` | `{cve, n}` | Subdominios nuevos de gobiernos estatales en `gob.mx`. Capa aparte: no son señales. Su total es el KPI `subdominios_gobmx_estatal`. |

## Totales y desgloses

`analisis.contrato.RELACIONES` lista cada total publicado y sus partes. `despejes` revisa cada relación y falla si:

1. queda una sola parte oculta con el total visible;
2. el resto de las ocultas solo cabe de una forma (por ejemplo, dos `"<5"` con resto 2 u 8, o un `"<5"` y una `"x"` con resto 6);
3. hay una tasa, proporción, monto o mediana visible cuyo propio conteo está oculto;
4. la resta conjunta de todas las relaciones deja una celda oculta en un solo valor. Un total oculto no vale «1 a 4» o «5 o más» a secas: vale lo que dejan sus partes (una fila con dos niveles `"<5"` tiene un total de 2 a 8, y eso cuenta dentro de la relación nacional). Y un total oculto también acota sus partes: cuatro partes `"<5"` con un total `"<5"` valen 1 cada una;
5. todas las partes se ven y no suman el total.

`despejes` también usa las relaciones que los datos cumplen sin publicarse como total: `proveedores` ≤ `contratos` en cada renglón de las consultas 4 y 5, y cada `por_marca.n` ≤ `consulta_1.total` ≤ la suma de los `n`. La suma de `nivel2` ≤ `senales_con_servicio` es solo un supuesto (el servicio va en la evidencia de la marca estatal, que puede no llegar a señal): sirve para buscar celdas despejadas y se descarta si el documento lo contradice.

Cuando un total oculto despejaría sus partes, el desglose sale como lista vacía (`[]`). Si eso no se puede (el mapa, cuyo `sin_estado` siempre se publica, o una columna de la consulta 4), el export se detiene sin escribir nada.

`validar` corre el esquema, `despejes`, los patrones de dominio y RFC (los de siempre y los del tablero: Unicode, puntos disfrazados como `[.]`, « punto com», «·» o « . », anchos completos, RFC con espacio, guion, guion largo o diagonal entre sus partes y con una fecha plausible en sus seis dígitos), los nombres de proveedores (sin puntuación, con las letras sueltas juntas, «S.A. de C.V.» igual que «SA DE CV», y también sin la razón social), la lista de valores prohibidos de la VM, las palabras de acusación, la coherencia entre la unidad y el id de cada KPI y el vocabulario cerrado (marcas del catálogo, entidades, servicios estatales, autoridades, dependencias revisadas e instituciones compradoras). También revisa lo que el esquema no puede decir: el `id` de cada serie es una marca del catálogo u `otras`; `consulta_5` viene vacía o con sus 12 renglones (conjunto × situación × momento); ninguna `cve` ni id de KPI se repite; el KPI `senales` está; y `validacion` cuadra con su k. Con `sintetico: false` también rechaza cualquier rastro del ejemplo. Una lista vacía quiere decir que el archivo se puede publicar.

## Versiones

- **1.0.0** (Plan 3, Tarea 1): primera versión.
- **2.0.0** (Plan 3, Tarea 10a, 13-dic): `consulta_2.semanas` pasa a `consulta_2.tiempos` y va por día UTC (D38). Cambia la forma, por eso sube el número mayor. `regimenes[].senales` cuenta certificados (ya era así: es el total de la consulta 3). `revisado_a_mano` se define.
- **3.0.0** (Plan 3, Tarea 10b, 13-dic): `consulta_5[]` lleva `conjunto` (`"ti"` o `"fuera_ti"`, D40 opción 1: solo la cifra nacional, en dos conjuntos que no se traslapan); `proporcion_gasto_ti` solo en `"ti"`. `consulta_4[]` trae solo las dependencias con dominio revisado y el renglón «Dependencias sin dominio revisado», cuyos `subdominios` son `null`. Cambia la forma, por eso sube el número mayor. También: `fuentes` se llena (una por archivo), los KPI `subdominios_gobmx` y `contratos_ti` salen, y `validar` revisa la unidad de cada KPI y usa los patrones de fuga del tablero.
