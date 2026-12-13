# Notas de lectura: trabajos relacionados

Lectura del 15 de noviembre de 2026 para la sección de trabajos relacionados del README y de la presentación de "La huella digital del dinero público".

**Cómo leer estas notas**

- Cada ficha sale del texto completo, salvo donde se indica otra cosa. Las cifras se copiaron del documento original. Cuando el documento se contradice, se señala.
- Las líneas marcadas **(inferencia nuestra)** son interpretación para el proyecto, no afirmaciones de los autores.
- Entregables: **E1** es el detector de suplantación en CT, **E2** compara subdominios `*.gob.mx` con compras de TI y **E3** es la proporción del gasto de TI que fue a proveedores en la lista 69-B.

**Correcciones al documento `2026-11-15-convocatorias-y-trabajos-previos.md`**

1. Medina-Hernández et al. **no** dicen que su modelo "detecta 32 % más casos que las señales de alerta solas". El 32 % es la *ganancia promedio* (*average gain*) **frente a una selección al azar**. Contra el índice de riesgo tradicional (CRI) la diferencia es mayor: ordenar contratos por CRI dio un *lift* promedio de 0.63, **peor que el azar**, mientras que el mejor modelo (HDSRF) dio 2.3.
2. "Phishing in the Noise" tiene tres autores: Nowak, Mazurczyk **y Syta** (Trinity College Hartford).

---

## 1. Medina-Hernández, Kertész y Fazekas (2025): aprendizaje PU y redes en compras públicas de México

**Referencia (APA).** Medina-Hernández, M., Kertész, J., & Fazekas, M. (2025). *Learning from sanctioned government suppliers: A machine learning and network science approach to detecting fraud and corruption in Mexico* (arXiv:2512.19491v2). arXiv. https://arxiv.org/abs/2512.19491

**¿Texto completo?** Sí. Se leyó la versión 2 (26 de diciembre de 2025) con sus 46 páginas, incluidos los anexos A a K.

**Pregunta de investigación.** ¿Se pueden usar las sanciones públicas a proveedores como etiquetas positivas para ordenar contratos por riesgo de fraude o corrupción? El problema se trata como aprendizaje *positive-unlabeled* (PU): solo hay positivos conocidos y no existen negativos confirmados. También preguntan si los atributos de red aportan más que las señales de alerta clásicas.

**Datos**

- **Contratos:** 2,301,278 contratos de 2011 a 2022, firmados con fondos federales por gobiernos federal, estatal y municipal. Son 5,304 compradores y 259,534 proveedores. Se armaron con tres fuentes de CompraNet: contratos, "Expedientes publicados" (1,847,730 procedimientos) y OCDS (830,841 procedimientos).
  - El cruce entre fuentes es irregular por año. Contratos con expedientes: 0.0002 en 2011, ~0.9 en 2017, 2019, 2021 y 2022, y solo 0.03 en 2018 y 2020. Contratos con OCDS: ~0.74 a 0.84 de 2018 a 2022.
- **Sanciones:** 14,535 empresas. De ellas, 12,396 son EFOS (lista 69-B del SAT, versión de febrero de 2023) y 2,139 son proveedores sancionados por la SFP (PCS; publicaciones de marzo de 2021, abril de 2023 y febrero de 2024). Las listas de la SFP no son acumulativas porque algunas empresas ganaron litigios y salieron.
  - Solo 1,673 empresas sancionadas tienen contratos en la base: 748 EFOS y 925 PCS.
  - **No especifican** si usan EFOS presuntos o definitivos, ni si el cruce se hizo por RFC o por nombre.
- **Positivos por año:** entre 2.2 % y 5 % de los contratos.
- **Concentración:** el 5 % de los proveedores tiene casi el 64 % de los contratos (Gini 0.77). El 74.8 % de los contratos son adjudicaciones directas.

**Método**

- **Etiquetas:** todos los contratos de una empresa sancionada son positivos, sin importar si se firmaron antes o después de la sanción. Lo justifican en el anexo B:
  - Solo 283 de las 1,673 empresas (16 %) tienen contratos después de la sanción.
  - Las señales de alerta no cambian entre antes y después.
  - La distancia coseno entre contratos de la misma empresa en distintos años es menor que 0.25.
- **Atributos:** 60, que pasan a 69 tras el *one-hot encoding*. Todos se calculan por año.
  - *Conocimiento del dominio:*
    - Precio, marco legal, tamaño del proveedor y tipo de suministro.
    - Ley de Benford medida con MAD, calculada solo para compradores por encima del cuantil 0.75 de número de contratos (≈42–62 contratos según el año).
    - Periodo de decisión, periodo de presentación, tipo de procedimiento y oferente único. Oferente único tiene más de 85 % de valores faltantes.
    - Ausencia en el RUPC y "Fragmented Contract Odds".
    - Semanas activas comprador–proveedor, contratos por semana y **gasto por semana activa**.
  - *Red:*
    - Grafo bipartito comprador–proveedor, con peso igual al número de contratos.
    - *Coreness* (k-shell por grado promedio, por fuerza y por grado ponderado), *edge betweenness* y *competitive clustering*.
    - En las proyecciones de compradores y de proveedores: *betweenness*, *closeness*, grado, eigenvector y fuerza, calculados con igraph y normalizados.
- **Recodificación útil.** Las autoridades les confirmaron que muchos contratos registrados como "directos" en realidad eran licitaciones fallidas. Por eso separan *post-direct* (directo tras licitación fallida) de *real-direct* (directo desde el inicio).
- **CRI:** regresión logística con oferente único como variable dependiente (272,641 contratos de 2017 a 2022; pseudo-R² 0.1725). Los umbrales salen de gráficas de residuos:
  - Periodo de presentación: 0–5, 6–11 y 12–365 días.
  - Periodo de decisión: 0, 1–4, 5–13 y 14–365 días.
  - Benford (MAD): <0.006 conformidad cercana; 0.006–0.012 aceptable; 0.012–0.016 marginal; ≥0.016 sin conformidad.
- **Partición:** por empresa, 70 % y 30 %, así que ninguna empresa aparece en entrenamiento y prueba a la vez. En entrenamiento, al 5 % de proveedores más grandes se les recortan los contratos hasta el cuantil 0.95 (≈22 contratos). El conjunto de prueba no se balancea.
- **Modelos:** dos, con código de Ortega Vázquez et al. (2023).
  - **HDSRF** (*Hellinger Distance Stratified Random Forest*): *class prior* 0.05, profundidad máxima 8, √p = 13 atributos por división y 1,000 árboles.
  - **PU Bagging con SVM:** RBF aproximado (γ = 0.01, 200 componentes), SGD con pérdida *hinge* y 500 estimadores.
  - Validación cruzada de 4 particiones, más un quinto conjunto para calibrar.
- **Escenarios:** *transductivo* (detectar contratos pasados) e *inductivo*. En el inductivo se entrena con los primeros años de un sexenio, se predice el penúltimo (2017 con EPN, 2021 con AMLO) y se ocultan las sanciones futuras.
- **Métrica nueva:** suma acumulada "consciente de empates" C_R(k), que solo cuenta la ganancia después de recorrer todo un bloque de probabilidades iguales. De ahí salen la ganancia y el *lift* promedio. La significancia se prueba con permutaciones. No usan AUC, precisión ni *recall* porque no hay negativos.
- **Interpretación:** valores SHAP.

**Resultados clave**

- **Transductivo, HDSRF:** ganancia promedio 0.32 y *lift* promedio 2.3. PU Bagging tuvo *lift* de 0.55 y ordenar por CRI, 0.63; los dos quedaron por debajo del azar.
- PU Bagging da la misma probabilidad máxima a cerca del 50 % de la prueba, así que no sirve para ordenar.
- **Inductivo, HDSRF:** con EPN, ganancia 0.31 y *lift* 2.31; con AMLO, 0.29 y 1.81. PU Bagging: −0.05 y 0.62 con EPN, −0.2 y 0.36 con AMLO.
- **Importancia SHAP:**
  - Los tres primeros atributos son *coreness* del proveedor (grado ponderado), centralidad de eigenvector del proveedor y proporción de procedimientos directos del proveedor.
  - 7 de los 10 primeros son de red.
  - Los tres escenarios comparten 22 de los 30 atributos principales.
- La correlación entre *coreness* y eigenvector del proveedor es 0.68: el riesgo se concentra en el núcleo de la red.
- Todos los atributos de red del proveedor tienen relación positiva con el riesgo. Del lado del comprador, grado, fuerza y *closeness* tienen relación negativa.
- **Adjudicación directa:** la proporción de directas del proveedor sube el riesgo solo cuando es menor que 0.5 (ρ = 0.55). Por debajo de 0.9, ρ = 0.36; por encima de 0.9, la relación se vuelve negativa. Lo interpretan como sesgo de auditoría: las adjudicaciones directas dejan menos rastro y se sancionan menos.
- El gasto por semana activa tiene relación positiva, sobre todo en proveedores del núcleo.

**Limitaciones que reconocen**

- No se cumple el supuesto SCAR: los positivos observados no son una muestra aleatoria de todos los positivos.
- Las sanciones pueden tener sesgo político o administrativo, y las adjudicaciones directas son menos auditables.
- Etiquetar todos los contratos de la empresa es un supuesto fuerte.
- El submuestreo solo es válido si los contratos de cada proveedor se parecen entre sí.
- SHAP no separa bien atributos muy correlacionados (por ejemplo, las variantes de *competitive clustering*).
- Oferente único tiene más de 85 % de faltantes.
- Para usarlo en otro país hay que reentrenar.
- Los datos solo están disponibles "a solicitud".

**Qué tomar**

- **E3:** usar el *lift* consciente de empates (C_R(k)) para evaluar cualquier ordenamiento de agencias o proveedores, comparado contra el azar y no contra la exactitud.
- **E3:** partir y agregar por empresa, nunca por contrato, para que los proveedores grandes no dominen el resultado.
- **E2 y E3:** recodificar las adjudicaciones directas en *post-direct* y *real-direct* antes de comparar agencias.
- **E3:** atributos de red en Neo4j GDS sobre el subgrafo de TI: *k-core*, eigenvector y fuerza en la proyección de proveedores. GDS 2.x reciente incluye *K-Core Decomposition*; hay que confirmarlo en la versión instalada. Se usarían como **descripción** de dónde están las EFOS en la red, no como acusación.
- **E3:** el indicador "gasto por semana activa" por par agencia–proveedor.

**Qué no hacer**

- No presentar el CRI ni otras señales de alerta como "detector": en México ordenó peor que el azar.
- No tratar a los proveedores sin sanción como "limpios". Eso convierte un problema PU en uno de positivos contra negativos.
- No comparar agencias sin tomar en cuenta que la 69-B y las sanciones de la SFP están sesgadas hacia procedimientos auditables. Una agencia con casi puras adjudicaciones directas puede verse "limpia" solo porque nadie la auditó.

---

## 2. Scheitle et al. (2018): el auge de Certificate Transparency

**Referencia (APA).** Scheitle, Q., Gasser, O., Nolte, T., Amann, J., Brent, L., Carle, G., Holz, R., Schmidt, T. C., & Wählisch, M. (2018). The rise of Certificate Transparency and its implications on the Internet ecosystem. En *Proceedings of the Internet Measurement Conference 2018 (IMC '18)* (pp. 343–349). ACM. https://doi.org/10.1145/3278532.3278562 (preprint: https://arxiv.org/abs/1809.08325)

**¿Texto completo?** Sí. Son 7 páginas. Los datos y el código están en https://mediatum.ub.tum.de/1452291.

**Pregunta de investigación.** ¿Cómo evolucionó CT entre CAs, logs y servidores? ¿Qué implicaciones de seguridad y privacidad tiene exponer nombres DNS? Esto incluye la fuga de subdominios, la detección de phishing y si alguien vigila los logs para escanear.

**Datos**

- Todos los logs de CT.
- Tráfico pasivo de UC Berkeley del 26 de abril de 2017 al 23 de mayo de 2018: 26.5 mil millones de conexiones TLS.
- Escaneo activo de HTTPS sobre ≈423 millones de dominios (corte del 18 de mayo de 2018).
- Nombres DNS de todos los certificados en CT al 26 de abril de 2018.
- Rapid7 Sonar FDNS: 1.3 mil millones de FQDN.
- *Honeypot* activo del 12 de abril al 15 de mayo de 2018.

**Método**

- **Fuga de subdominios:** extraen los nombres de los campos CN y SAN, los validan con RFC 1035 y separan el dominio registrable con la Public Suffix List (PSL).
  - Arman FQDN nuevos poniendo etiquetas frecuentes (≥100 mil apariciones) delante de dominios de los 10 sufijos más comunes para cada etiqueta, y los verifican con massdns.
  - **Control de comodines:** para cada FQDN prueban también uno con una etiqueta pseudoaleatoria de 16 caracteres. Así descartan zonas que responden a cualquier nombre.
- **Piloto de phishing:**
  - Expresiones regulares que buscan el nombre del servicio, o un subconjunto de las etiquetas de su FQDN (por ejemplo, `login.live`), excluyendo los dominios legítimos de la marca.
  - Inspección visual.
  - Cinco servicios: Apple, PayPal, Microsoft, Google y eBay.
- ***Honeypot*:**
  - 11 subdominios aleatorios de 12 caracteres, publicados solo a través de CT.
  - Servidor DNS autoritativo propio.
  - Una IPv6 única por subdominio, sin DNS inverso.
  - Se descartan las consultas de validación de la propia CA.

**Resultados clave**

- **Adopción:** el 32.61 % de las conexiones llevaban SCT. En el escaneo activo, 29.5 millones de 42.8 millones de certificados (68.7 %) tenían SCT embebido. Encontraron 16 certificados de 4 CAs con SCT inválido.
- **Subdominios:** `www` es el 95 % de las apariciones. 17.7 millones de FQDN descubiertos gracias a CT no estaban en Sonar. La etiqueta más común bajo el sufijo `gov` es `sip`.
- **Phishing:**
  - 63 mil dominios con "appleid"; 42 mil de ellos bajo `com`, `ga`, `info`, `tk` y `ml`.
  - Más de **126 mil** dominios únicos probablemente de phishing: Apple 63 mil, PayPal 58 mil, Microsoft 4 mil, Google mil y eBay menos de mil.
  - El 28 % de los de eBay usan los sufijos `.bid` y `.review`, y el 4 % de los de Microsoft Live usan `.live`. Concluyen que el sufijo se elige según la víctima.
- **Agencias fiscales:** hallaron subdominios que imitan a agencias tributarias:
  - `ato.gov.au.eng-atorefund.com` (Australia)
  - `hmrc.gov.uk-refund.cf` (Reino Unido)
  - `refund.irs.gov.my-irs.com` (EE. UU.)
- Reportaron los dominios a los CERT y a las empresas afectadas.
- ***Honeypot*:**
  - Las primeras consultas DNS llegaron **entre 73 segundos y ≈3 minutos** después de publicarse el certificado.
  - Google, 1&1, Amazon y DigitalOcean consultaron los 11 dominios.
  - La primera conexión HTTP(S) llegó entre 59 minutos y 19 días después.
  - Un equipo en Quasi Networks escaneó 30 puertos.

**Limitaciones que reconocen**

- El análisis de phishing es un piloto: expresiones regulares e inspección visual, sin medir precisión ni hacer análisis a fondo.
- La validación DNS solo da cotas inferiores.
- Una vez consultado un nombre, puede filtrarse por otras vías, como DNSDB.

**Qué tomar**

- **E1:** el patrón **"FQDN legítimo como prefijo de un dominio del atacante"** encaja directo con el SAT. Por ejemplo `sat.gob.mx-<algo>.<tld>` o `gob.mx.<algo>.com`.
  - Regla base: buscar `sat.gob.mx`, `gob.mx` o etiquetas de la marca **fuera** del dominio registrable legítimo, que se calcula con la PSL.
  - Así se describe su piloto, y es una línea base reproducible.
- **E1:** guardar la distribución de sufijos por campaña, porque el atacante elige el TLD según la víctima.
- **E1:** si se valida que un dominio exista o tenga DNS, usar el control de etiqueta aleatoria para detectar comodines.
- **E2:** CT revela subdominios que no aparecen en otras fuentes. Esto respalda medir subdominios `*.gob.mx` nuevos por agencia como la "huella digital" observable.
- **Justificación de tiempo casi real (E1):** terceros reaccionan a CT en minutos.

**Qué no hacer**

- **E2:** no publicar listas de subdominios `*.gob.mx` nuevos (por ejemplo `dev`, `staging`, `webmail` o `cpanel`). El *honeypot* demuestra que CT se vigila para escanear en minutos. Publicar solo agregados por agencia, como ya está previsto. **(inferencia nuestra, basada en el *honeypot*)**
- No reportar sus 126 mil como "phishing confirmado": nunca se midió su precisión.

---

## 3. Drichel, Drury, von Brandt y Meyer (2021): "Finding Phish in a Haystack"

**Referencia (APA).** Drichel, A., Drury, V., von Brandt, J., & Meyer, U. (2021). Finding phish in a haystack: A pipeline for phishing classification on Certificate Transparency logs. En *Proceedings of the 16th International Conference on Availability, Reliability and Security (ARES 2021)*. ACM. https://doi.org/10.1145/3465481.3470111 (preprint: https://arxiv.org/abs/2106.12343)

**¿Texto completo?** Sí. Son 12 páginas con apéndices. El código está en https://gitlab.com/rwth-itsec/ctl-pipeline (GPL-3.0, 1 *commit*); la página del repositorio no mostró el README.

**Pregunta de investigación.** ¿Cómo evaluar clasificadores de certificados de phishing sobre datos **reales** de CT, en lugar de conjuntos balanceados de laboratorio? ¿Qué tan bien funcionan los clasificadores existentes y los nuevos?

**Datos**

- **Positivos para entrenar:** 56,479 certificados únicos. Se descargaron con OpenSSL de URLs de PhishTank (diario durante 2019), y de PhishTank y PhishStats (cada hora) más OpenPhish (cada 12 h) de enero a mayo de 2020.
- **Negativos para entrenar:** 70,889 certificados del log Google Xenon de abril de 2020. Se eligieron al azar 56,479, para un conjunto balanceado de 112,958.
- **Prueba:** la primera semana de mayo de 2020 en Xenon 2020 a 2023, ≈**22.5 millones** de certificados únicos. Se validó en diciembre de 2020.

**Método**

- **Pipeline:** cuatro módulos.
  - *Base de datos:* fuentes, normalización, quitar duplicados y etiquetar.
  - *Entrenamiento.*
  - *Clasificación:* histórica o en vivo.
  - *Inteligencia:* verificación con la base de URLs de phishing, Google Safe Browsing y VirusTotal; capturas de pantalla; análisis de umbrales a una FPR dada.
- **Limpieza de etiquetas:**
  - Los benignos se filtran contra PhishTank, PhishStats, OpenPhish y los prefijos de hash de GSB. Prefieren perder benignos antes que contaminar.
  - Los maliciosos se filtran contra 177 servicios benignos (acortadores de URL y *hosting*) y el top 1,000 de Alexa y de Tranco.
- **Atributos:** 126 en total: 22 del certificado, 55 del dominio y 49 de palabras clave (47 palabras sacadas de PhishTank, más "alguna palabra" y "conteo").
  - Un subconjunto de 50 atributos, elegido por MDI con un RF, sin palabras clave.
- **Clasificadores:**
  - RF de 200 árboles.
  - RNN: LSTM sobre los caracteres del dominio (*embedding* de 128) y BiLSTM sobre los atributos.
  - *Meta-clasificador por certificado:* se clasifica cada dominio del SAN y se combina con mínimo, máximo, promedio o mediana. La variante `-cert` promedia los vectores.
  - Líneas base: Sakurai et al. (expresiones regulares generadas automáticamente) y **Phishing Catcher** (reglas).
- **Métrica:** TPR estimada a FPR fija de 10⁻³ y 10⁻⁴, que equivalen a 22,510 y 2,251 falsos positivos en la semana.

**Resultados clave** (tabla 1)

| Clasificador | TP con FPR 10⁻³ | TPR | TP con FPR 10⁻⁴ | TPR |
|---|---|---|---|---|
| **Phishing Catcher (reglas)** | **1,102** | 0.01692 | 110 | 0.00170 |
| Sakurai et al. | 242 | 0.00373 | **117** | 0.00180 |
| RNN-avg | 366 | 0.00563 | 36 | 0.00056 |
| RF (todos los atributos)-min | 272 | 0.00418 | 55 | 0.00086 |

- **Las reglas superaron al aprendizaje automático.** Los autores lo atribuyen a etiquetas ruidosas: entre 62 % y 73 % del phishing se aloja en infraestructura comprometida, cuyos certificados son legítimos.
- El mejor resultado a 10⁻⁴ fueron 117 certificados maliciosos contra 2,251 falsos positivos en una semana.
- Combinar por mínimo o promedio funcionó mejor que por máximo.
- Procesar una semana de logs tomó ≈1 día con 24 núcleos y 55 GB de RAM.

**Limitaciones que reconocen**

- No hay verdad de referencia, así que la TPR es una cota inferior.
- No detectan phishing en servidores comprometidos.
- Los certificados comodín ocultan subdominios, y el *path* de la URL no está en el certificado.
- La verificación manual encuentra muchas páginas vacías o de relleno, y requiere volver a visitar el sitio.
- No midieron cuánto tiempo se gana frente a las listas negras; lo dejan como trabajo futuro.

**Qué tomar**

- **E1:** reportar el desempeño como **alertas falsas esperadas por día a una FPR fija**, no como exactitud.
- **E1:** empezar con reglas curadas. En CT real, Phishing Catcher le ganó a RF y RNN. Las reglas pueden ser marca más palabras de contexto, sufijos y homoglifos.
- **E1: validación diferida.** Guardar cada detección y revisarla a los 7, 30 y 90 días contra GSB, VirusTotal, PhishTank y OpenPhish.
  - Métricas: porcentaje confirmado (cota inferior) y **ventaja temporal mediana** sobre las listas negras.
  - Esto llena un hueco que los autores dejaron explícitamente abierto.
- **E1:** quitar duplicados entre precertificado y certificado y entre logs, porque el mismo certificado aparece en dos o más.
- **E1:** usar listas de exclusión: legítimos de la marca, *hosting* y acortadores, y Tranco top-N.

**Qué no hacer**

- No entrenar con certificados descargados de URLs de phishing. Incluye certificados de sitios comprometidos que son legítimos.
- No reportar métricas sobre conjuntos balanceados.
- No prometer detectar phishing alojado en sitios comprometidos ni detrás de comodines.

---

## 4. Fasllija, Enişer y Prünster (2019): "Phish-Hook"

**Referencia (APA).** Fasllija, E., Enişer, H. F., & Prünster, B. (2019). Phish-Hook: Detecting phishing certificates using Certificate Transparency logs. En *Security and Privacy in Communication Networks: SecureComm 2019* (LNICST, Vol. 305, pp. 320–334). Springer. https://doi.org/10.1007/978-3-030-37231-6_18 (versión de autor: https://pure.tugraz.at/ws/portalfiles/portal/25394076/156259641564590.pdf)

**¿Texto completo?** Sí. Es la versión de autor de TU Graz, 14 páginas.

**Pregunta de investigación.** ¿Basta un conjunto pequeño de atributos sacados **solo** de entradas de CT para clasificar el riesgo de phishing en tiempo casi real, con una salida graduada en lugar de binaria?

**Datos**

- Flujo de CertStream: ≈600 mil entradas de CT, sin fechas reportadas.
- Clases asignadas por su propia heurística: 223 *highly-suspicious*, 230 *suspicious*, 251 *likely*, 719 *potential* y 602,676 *legitimate*.
- Evaluación sobre el **UCI Phishing Websites dataset** (Mohammad et al.): 11,055 sitios con 30 atributos, muchos sacados del código HTML. **No son datos de CT.**

**Método**

- **Ocho atributos**, tomados del CN, de `all_domains` y del emisor de la cadena:
  - F1: distancia de Levenshtein pequeña entre sub-palabras del dominio y palabras clave populares. **No dan el umbral.**
  - F2: subdominios muy anidados.
  - F3: emitido por una CA gratuita.
  - F4: TLD sospechoso (`.ga`, `.gq`, `.tk`, `.ml`, `.xyz`, `.top`, etc.).
  - F5: TLD interno dentro del subdominio.
  - F6: palabras clave sospechosas.
  - F7: entropía de Shannon alta.
  - F8: muchos guiones.
- La lista de palabras y TLD sale de *phishing_catcher*. Incluye patrones de gobierno como `.gov-`, `.gov.`, `.gouv-`, `-gouv-` y `.gouv.`.
- Un puntaje heurístico da 5 niveles: *legitimate*, *potential*, *likely*, *suspicious* y *highly-suspicious*.
- Balanceo con SMOTE (sobremuestreo de minorías) y submuestreo de legítimos.
- Clasificadores DT, SVM, KNN y MLP en scikit-learn. Para el binario, el umbral es *suspicious*.

**Resultados clave**

- SVM lineal con C = 0.03: exactitud 91.62 %, precisión 91.68 %, *recall* 91.62 % y F1 91.58 %.
- DT con profundidad 5: 91.42 %. KNN: 86–87 %. MLP: 89–90 %.
- Concluyen que más de 90 % de los sitios se identifican "en tiempo casi real".

**Limitaciones que reconocen**

- Casi ninguna. Solo proponen agregar atributos de periodo de validez y de extensiones.
- **Nuestra lectura crítica:**
  - Las etiquetas de entrenamiento las genera su propia heurística sobre los mismos atributos. El clasificador, en esencia, aprende a reproducir la heurística: es circular.
  - El 90 % se midió sobre un conjunto que no es de CT.
  - Drichel et al. señalan que Phish-Hook nunca se evaluó en CT real.

**Qué tomar**

- **E1:** el **puntaje interpretable de 8 señales** y la **salida en niveles**. Encaja con un reporte agregado del tipo "N dominios de severidad alta y M de severidad media".
- **E1:** F5 (TLD interno) y los patrones `.gov-`/`.gouv-` se traducen directo a `gob.mx-`, `.gob-` y `-gob-mx`.
- **E1:** F1 con Levenshtein por **token** (separando por `.` y `-`), no sobre la cadena completa.
- **E1:** F3, CA gratuita, como **atributo de contexto**, no como señal de culpa.

**Qué no hacer**

- No entrenar un modelo con etiquetas generadas por nuestra propia heurística y presentar su exactitud como validación.
- No reportar exactitud sobre datos balanceados con SMOTE.
- No reportar números de un conjunto ajeno a CT como si fueran desempeño en CT.

---

## 5. Tian, Jan, Hu, Yao y Wang (2018): "Needle in a Haystack"

**Referencia (APA).** Tian, K., Jan, S. T. K., Hu, H., Yao, D., & Wang, G. (2018). Needle in a haystack: Tracking down elite phishing domains in the wild. En *Proceedings of the Internet Measurement Conference 2018 (IMC '18)* (pp. 429–442). ACM. https://doi.org/10.1145/3278532.3278569

**¿Texto completo?** Sí. Es la versión de acceso público de NSF: https://par.nsf.gov/servlets/purl/10092810. Las páginas 7 y 11 son imagen y se leyeron convirtiéndolas a PNG. La herramienta está en https://github.com/SquatPhish.

**Pregunta de investigación.** ¿Qué tan común es el phishing "de élite", que suplanta a la marca en el dominio (*squatting*) y en el contenido? ¿Qué técnicas de evasión usa y qué tanto escapa a las listas negras?

**Datos**

- **Marcas:** 702. Salen del top 50 de Alexa en 17 categorías (850 dominios) más 204 marcas de PhishTank, fusionadas.
- **DNS:** instantánea de ActiveDNS del 6 de septiembre de 2017, con 224,810,532 registros.
- **Rastreo:** del 1 al 8 de abril de 2018, versiones web y móvil. Hubo tres instantáneas semanales más hasta el 29 de abril.
- **Verdad de referencia:** PhishTank del 2 de febrero al 10 de abril de 2018, con 6,755 URLs de 138 marcas.

**Método**

- **Cinco tipos de *squatting*:** homógrafo (incluye IDN/punycode, con mapeo completo de *confusables* de Unicode), *typo*, *bits*, *combo* (con guion) y *wrongTLD*. Los subdominios se ignoran al buscar coincidencias.
- **Rastreador:** Puppeteer (Chrome sin interfaz), con *user-agent* de iPhone 6 y de Chrome 65. Sigue redirecciones y toma captura de pantalla.
- **Evasión medida:**
  - De diseño: distancia de *image hash*.
  - De cadenas: la marca no aparece en el HTML.
  - De código: indicadores de FrameHanger sobre el AST de JavaScript.
- **Clasificador:**
  - OCR (Tesseract) sobre capturas, sobre todo de logotipos y formularios de acceso.
  - Atributos léxicos de las etiquetas `h`, `p`, `a` y `title`.
  - Atributos de formularios: `type`, `name`, `submit`, `placeholder` y número de formularios.
  - Son 987 dimensiones dispersas.
  - Se probaron Naive Bayes, KNN y RF.
- **Verificación manual** de todo lo marcado. La regla: la página imita la marca **y** tiene un formulario que pide datos.

**Resultados clave**

- **Dominios de *squatting*:** 657,663. *Combo* 371,354 (56 %), *typo* 166,152, *bits* 48,097, *wrongTLD* 39,414 y homógrafo 32,646.
- Las 20 marcas principales concentran más del 30 % de esos dominios. Las marcas que son palabras genéricas o muy cortas generan ruido: `vice` 39,343, `bt` 16,159 y `apple` 13,465.
- **Sitios vivos y redirecciones:**
  - El 55 % de los dominios estaba vivo.
  - El 1.7 % redirige a la marca original: son registros defensivos.
  - El 3 % redirige a mercados de dominios (22 mercados conocidos).
- **PhishTank:**
  - El 91 % de sus URLs **no** usan *squatting*.
  - El 70 % está fuera del top 1 millón de Alexa.
  - 000webhostapp es el *hosting* más usado (914 URLs).
  - Solo 1,731 de 4,004 URLs (43.2 %) seguían siendo phishing al rastrearlas, así que la vida del phishing es muy corta.
- **Validación cruzada de 10 particiones:** RF con FPR 0.03, FNR 0.06, AUC 0.97 y exactitud 0.90. Se usaron 1,731 phishing y 3,838 benignos "difíciles".
- **En la red:**
  - Se marcaron 1,741 dominios y se confirmaron **1,175** (67.4 %): 857 con versión web, 908 con versión móvil y 281 marcas. Son el 0.2 % de los dominios de *squatting*.
  - 318 dominios mostraban phishing solo a móviles y 267 solo a la web.
- **Listas negras:**
  - **91.5 %** no fue detectado por PhishTank, VirusTotal (más de 70 listas) ni eCrimeX durante al menos un mes.
  - Alrededor del 80 % seguía vivo después de un mes.
  - En septiembre de 2018, 1,075 seguían en línea y solo 60 (5.1 %) estaban en listas negras.
  - *Inconsistencia interna:* la tabla 12 dice VirusTotal 100 (8.5 %), PhishTank 0 y eCrimeX 2. El texto dice VirusTotal 110 (8.2 %), PhishTank 2 y eCrimeX 4.
- **Evasión:** el 68 % de las páginas de *squatting* ocultan la marca en el HTML, contra el 35.9 % de las que no usan *squatting*.

**Limitaciones que reconocen**

- Solo dos perfiles de navegador, así que puede faltar *cloaking* para otros navegadores.
- Solo marcas populares. **Proponen explícitamente extender el estudio a agencias de gobierno**, militares, universidades y hospitales.
- Robustez de OCR ante ataques adversarios.
- No se comparan con Cantina ni Cantina+.
- Precisión del clasificador en la red de ≈67–72 %: los formularios legítimos y los *plugins* de terceros (botones de PayPal, de "Like", etc.) confunden al modelo.

**Qué tomar**

- **E1: taxonomía de 5 tipos** para generar y etiquetar variantes de SAT, bancos, programas sociales y `gob.mx`. *Combo* será el tipo dominante.
- **E1: descartar registros defensivos.** Si el dominio redirige a `sat.gob.mx` o al banco, se excluye o se etiqueta aparte.
- **E1: el problema de las marcas cortas.** "SAT" tiene 3 letras, igual que `bt`, y genera ruido enorme (por ejemplo `satelital` o `saturno`).
  - Exigir límites de token y palabras de contexto como `gob`, `mx`, `cfdi`, `rfc`, `factura`, `devolucion` o `buzon`.
  - Usar listas blancas.
- **E1: métrica de latencia.** Medir qué porcentaje de nuestras detecciones aparece en listas negras a los 30 días y con qué retraso.
- **Posicionamiento:** su propio trabajo futuro (agencias de gobierno) es lo que nosotros hacemos para México.

**Qué no hacer**

- No rastrear ni visitar páginas de forma masiva sin necesidad. Nuestro producto es agregado y no requiere contenido. Si se rastrea para verificar, que sean 1–2 solicitudes por sitio, como ellos.
- No suponer que un clasificador validado en el laboratorio mantiene su precisión en la red: bajó de "FPR 0.03" a ≈70 % de precisión.

---

## 6. Aldana, Falcón-Cortés y Larralde (2022): bosques aleatorios sobre CompraNet

**Referencia (APA).** Aldana, A., Falcón-Cortés, A., & Larralde, H. (2022). *A machine learning model to identify corruption in México's public procurement contracts* (arXiv:2211.01478v2). arXiv. https://arxiv.org/abs/2211.01478. Datos: https://doi.org/10.5281/zenodo.7187067

**¿Texto completo?** Sí. Es la versión 2, 17 páginas.

**Pregunta de investigación.** ¿Un ensamble de bosques aleatorios puede distinguir contratos "corruptos" de "no corruptos" en CompraNet? ¿Qué variables importan más?

**Datos**

- **Contratos:** CompraNet de 2013 a 2020. Eran 1.6 millones y quedaron 1.54 millones tras la limpieza; se eliminaron ~60 mil (≈4 %) por campos faltantes.
- **Etiquetas:** la lista 69-B del SAT, **definitivos y presuntos**, más los proveedores sancionados de datos.gob.mx. El cruce se hizo **por nombre del proveedor**.
- **Clases:** 33,494 corruptos (C, 2.2 %) contra 1,506,892 no corruptos (NC). Razón 45:1.

**Método**

- **19 variables** (5 categóricas y 14 numéricas):
  - Del contrato: tipo, procedimiento, tamaño, semanas, gasto en USD PPP.
  - De la relación comprador–proveedor: número de contratos, gasto total, número de adjudicaciones directas, semanas activas.
  - Del comprador: máximo de contratos y máximo de gasto por proveedor.
  - Factores de riesgo:
    - **RAD** = directas / contratos.
    - **Favoritismo (fórmula de IMCO 2018)** = 0.33·(T.Cont/T.Cont.Max) + 0.66·(T.Spending/T.Spending.Max).
    - **CPW** = contratos por semana activa.
    - **SPW** = gasto por semana activa.
- **Partición aleatoria por contrato:** 50 % entrenamiento, 20 % calibración y 30 % prueba.
- **"Hyper-forest":** 45 bosques aleatorios. Cada uno tiene 500 árboles y se entrena con todos los C de entrenamiento más un número igual de NC sin reemplazo.
- La probabilidad es la proporción de votos. El umbral θ se calibra con ROC: θ = 0.61, con TPR 0.92 y FPR 0.13, **tomando NC como la clase positiva**.
- Importancia por permutación y eliminación recursiva de variables.

**Resultados clave**

- **Prueba:** exactitud en C 0.87, en NC 0.92 y balanceada 0.89. Con la eliminación de variables: 0.88, 0.94 y 0.91.
- AUC = 0.94.
- La "precisión 0.99" de la tabla V es **de la clase NC**.
- Su propio ejemplo (nota 6): de 1,000 contratos, el modelo marca 97 y solo 19 son C. **Eso es ≈20 % de precisión para la clase de interés.**
- **Variables más importantes:** SPW y gasto total del par. Las variables de relación y de riesgo dominan, y quitar las del contrato aislado mejora el modelo.
- Concluyen que la corrupción es un comportamiento sistemático entre comprador y proveedor, no algo de contratos individuales.

**Limitaciones que reconocen**

- Las listas cambian: hay apelaciones e investigaciones en curso.
- La clase NC contiene corruptos no detectados.
- El modelo solo aprende patrones ya conocidos.
- Siempre habrá errores y se necesita revisión humana.
- No se sabe qué tan completo es CompraNet; los contratos entre entes de gobierno no se reportan.

**Crítica externa.** Medina-Hernández et al. señalan dos problemas: la partición por contrato filtra información, porque la misma empresa queda en entrenamiento y en prueba; y tratar lo no etiquetado como negativo es incorrecto.

**Qué tomar**

- **E3:** los indicadores **SPW** y **Favoritismo** (fórmula explícita) por par agencia–proveedor. Se calculan fácil en Cypher o GDS.
- **E3:** la distinción entre **definitivos y presuntos**. Nosotros solo usaríamos definitivos, con fecha de corte, y reportaríamos los presuntos aparte.
- **E3:** el dataset de Zenodo sirve para comparar nuestra limpieza de CompraNet en los años que coinciden.

**Qué no hacer**

- No cruzar con la 69-B por nombre: hay homónimos y errores de captura. Usar RFC.
- No presentar exactitud balanceada ni precisión de la clase mayoritaria como si midieran la detección.
- No partir datos por contrato.

---

## 7. IMCO (2024): Índice de Riesgos de Corrupción 2024

**Referencia (APA).** Instituto Mexicano para la Competitividad. (2024, 9 de diciembre). *Índice de Riesgos de Corrupción 2024 (IRC)*. IMCO. https://imco.org.mx/wp-content/uploads/2024/12/ReporteIRC.pdf (página: https://imco.org.mx/riesgos-en-las-compras-publicas-a-nivel-federal/)

**¿Texto completo?** Sí. El reporte tiene 13 páginas y las gráficas se leyeron como imagen. **Pero el reporte no incluye la fórmula, la normalización ni las ponderaciones del puntaje**, y la página web tampoco enlaza un anexo metodológico. Si se necesitan, André tendría que pedirlas a IMCO o buscarlas en ediciones anteriores; el IRC 2022 y el IRC 2023 tienen nota metodológica, pero no es la de 2024.

**Pregunta de investigación.** ¿Qué instituciones de la Administración Pública Federal (APF) muestran más riesgo de corrupción en sus compras de 2023?

**Datos**

- Dos bases de CompraNet: `CONTRATOS_2023` (164,185 registros) y `Contratos_CompraNet_2023` (13,407), descargadas el 8 de marzo de 2024.
- 167,987 procedimientos de 260 instituciones federales.
- Según la página web, suman $676,763 millones.
- CFE y Pemex **no** están en CompraNet.
- No se publicó EDCA (OCDS), así que no se conoce el número de participantes por concurso.

**Método**

- **11 indicadores en 2 ejes**; antes eran 27 en 3 ejes. Se eliminó el eje de transparencia porque la reforma de CompraNet hizo obligatoria la carga de documentos.
  - *Cumplimiento:*
    - Contratación con empresas sancionadas.
    - Contratación con empresas de reciente creación.
    - Adjudicaciones directas que rebasan el máximo permitido.
    - Monto justificado bajo el art. 42 de la LAASSP o el art. 43 de la LOPSRM.
    - Contratos publicados después de su fecha de inicio.
    - Adjudicaciones sin fundamento legal.
  - *Operacionales y de mercado:*
    - Procedimientos por adjudicación directa o invitación restringida.
    - Monto por adjudicación directa o invitación restringida.
    - Índice Herfindahl-Hirschman.
    - Importe promedio por procedimiento.
    - Porcentaje de procedimientos con plazos cortos.
- **Puntaje:** de 0 a 100 por institución, con ranking. Las instituciones se agrupan por gasto:
  - Muy alto: más de 3,000 millones.
  - Alto: de 1,000 a 3,000 millones (24 instituciones).
  - Medio: 27 instituciones.
  - Bajo: menos de 500 millones (184 instituciones).
- **"Sancionadas":** cruce con el Directorio de Proveedores y Contratistas Sancionados de la SFP, descargado en marzo de 2024. **Nota 4:** "no necesariamente la empresa estaba sancionada cuando se firmó o inició el contrato".
- **"Reciente creación":** la empresa existe desde 12 meses o menos antes del inicio del contrato. La fecha se toma del RFC, así que también caen empresas extranjeras registradas hace poco.

**Resultados clave**

- **Las cinco con más riesgo:**

| Institución | Puntaje |
|---|---|
| Patronato de Obras e Instalaciones del IPN | 100 |
| Seguros de Crédito a la Vivienda SHF | 86 |
| Fideicomiso Universidad Marítima y Portuaria (el texto lo llama Fideicomiso de Formación y Capacitación para el Personal de la Marina Mercante Nacional) | 81 |
| Talleres Gráficos de México | 77 |
| IPICYT | 74 |

- **Montos con proveedores riesgosos:** $2,506,966,233 con sancionadas y $3,096,246,769 con empresas de reciente creación.
- **Mayor porcentaje del monto con sancionadas:** INIFAP 65 %, CONANP 45 %, OPIT 41 %, INAOE 35 % y UPN 15 %.
- **Adjudicaciones directas:**
  - 130,032 adjudicaciones directas por $136,240 millones; 43.9 millones no tuvieron justificación.
  - 41,594 excepciones se justificaron por monto bajo, y 326 rebasaron el límite ($1,317 millones).
- El 22 % del monto se asignó por adjudicación directa o invitación restringida: $150,920 millones.
- El 29 % de las licitaciones no cumplió los plazos de ley.
- **13 mil procedimientos sin tipo** ("Otro" 7,586 y "Sin información" 5,586) porque las dos bases no están homologadas.
- **Recomendaciones:**
  - Un "candado" que impida contratar con sancionadas y EFOS.
  - Homologar las bases de contratos, EFOS y sancionadas.
- *A verificar:* el texto atribuye a FIDENA un gasto de "$77 mil 346 millones", que parece alto frente al total de $676,763 millones.

**Limitaciones que reconocen**

- No corrigen la información publicada.
- CompraNet se puede editar, así que los resultados dependen de la fecha de descarga.
- Las dos bases de 2023 no están homologadas.
- Sin EDCA no se puede medir competencia.
- Faltan CFE y Pemex.

**Qué tomar**

- **E3:** el **formato del indicador**, "porcentaje del monto de cada institución contratado con proveedores de la lista". Es justo lo que mide E3, aplicado al subconjunto de TI y a la 69-B. Se adoptaría también su **nota de temporalidad**: el cruce se hace con la lista vigente a una fecha y no implica que la empresa estuviera listada al firmar.
- **E2 y E3:** **estratificar las agencias por nivel de gasto** antes de compararlas, como sus cuatro categorías.
- **E3:** el indicador de **reciente creación a partir del RFC** (los caracteres AAMMDD de las personas morales) como variable de contexto.
- **E2 y E3:** documentar que 2023 tiene dos bases y tipos de procedimiento faltantes. Cualquier serie que cruce 2023 tiene que homologarlas.

**Qué no hacer**

- No publicar un "ranking de corrupción" de agencias. IMCO habla de *riesgo* y lo matiza.
- No mezclar las sancionadas de la SFP con las EFOS del SAT sin distinguirlas. IMCO usa solo la SFP para el indicador y menciona las EFOS solo en las recomendaciones.

---

## 8. Quinto Elemento Lab y OCI-UNAM (2025): "Fantasmas del Erario"

**Referencias (APA)**

- Santiago, V., Valencia, R., Morales, F., Durón, E., & Cárdenas, P. (2025, 28 de abril). *Fantasmas del Erario: Cuatro sexenios de destinar recursos públicos a empresas inexistentes*. Quinto Elemento Lab; Observatorio de la Corrupción e Impunidad, IIJ-UNAM. https://quintoelab.org/project/fantasmas-del-erario/
- Catálisis, Quinto Elemento Lab. (2025). *Metodología de las bases de datos [Fantasmas del Erario]*. https://quintoelab.org/metodologia-de-la-base-de-datos-de-fantasmas-del-erario
- Base de datos: https://quintoelab.org/project/fantasmas-del-erario-base-de-datos
- Republicación: https://grupoanimal.mx/politica/empresas-fantasma-erario-corrupcion-fox-pena-calderon-amlo

**¿Texto completo?** Sí. Se leyeron la página del proyecto con su sección de metodología, la nota metodológica (PDF de 5 páginas) y la republicación en Animal Político. **No se descargó** la base (`250519-base-completa-efos-contratos-compranet` y la versión simplificada) ni el diccionario de datos.

**Créditos.** La base de contratos y empresas la armaron José R. Nicolás Carlock, Issa Luna Pla y colaboradores del OCI junto con Quinto Elemento Lab. El análisis de datos fue de Violeta Santiago y Efraín Tzuc. La investigación duró de diciembre de 2022 a marzo de 2025.

**Pregunta de investigación.** ¿Cuánto dinero público recibieron, entre 2002 y 2022, empresas que el SAT terminó declarando EFOS definitivas? ¿Hay pruebas de que cumplieron los contratos?

**Datos**

- **Contratos:** CompraNet de 2002 a 2022, de los tres órdenes de gobierno.
- **EFOS:** lista 69-B con estatus **definitivo al 31 de enero de 2023**.
- **Créditos fiscales:** listas del SAT de créditos cancelados o condonados, descargadas el 12 de febrero de 2024 y cruzadas **por RFC**.
- **Solicitudes de transparencia** para una muestra de contratos.

**Método**

- Cruce de CompraNet con las EFOS definitivas.
- **Revisión manual de expedientes:**
  - Se corrigieron el orden de gobierno, fechas y nombres de proveedor faltantes (por ejemplo, 28 contratos con RFC IGO101119FU5 que no tenían nombre).
  - **Se eliminaron coincidencias falsas** donde el contrato lo firmó otra empresa con nombre parecido y otro RFC. Ejemplos: Port & Luev (DCP180227I7) contra Portluev (DCP171026C30), Hinfra contra Infra, y Gluck.
- **Variables creadas:**
  - Sexenio según `fecha_inicio_contrato`.
  - `fecha_rfc_qel`, la fecha de constitución leída del RFC.
  - Año de la publicación como definitivo en el SAT.
  - Institución homologada.
  - Rubro del contrato.
  - Entidad donde se recibió el bien o servicio.
  - `comprobacion_qel`, con tres valores: hay pruebas, no hay o se desconoce.
- **Montos:** los registrados en CompraNet, que son lo contratado, no lo pagado. Hay 18 contratos en USD que se convirtieron con el promedio anual del tipo de cambio FIX de Banxico. **No mencionan ajuste por inflación**, así que los montos parecen nominales.
- **Muestra para verificar:** 1,311 contratos (37 % de los contratos y 66 % del monto) de 87 EFOS. No es aleatoria: se eligió con criterios específicos.

**Resultados clave**

- **3,529 contratos** con **834 EFOS** (823 personas morales y 11 físicas), por **$11,492 millones**, en 486 instituciones.
- Las empresas operaron en promedio **8.1 años** antes de que el SAT las listara. La mayoría de los contratos se firmó **antes** de que la empresa fuera declarada EFOS.
- Diez EFOS concentran casi la mitad del dinero.
- CFE, SICT, IMSS e ISSSTE suman alrededor de una cuarta parte.
- Alrededor del 90 % de las secretarías contrataron EFOS alguna vez, **incluido el SAT**.
- $5,716 millones eran para carreteras, escuelas, hospitales y agua.
- El SAT canceló o condonó $7,239 millones en créditos fiscales a estas empresas.
- **En la muestra:** solo ≈$1,241 millones tienen evidencia de cumplimiento, y el 48.8 % de los contratos (más de $2,698 millones) no tiene ninguna.
- **Por sexenio:** con Calderón hubo más dinero; con Peña Nieto se multiplicaron los contratos; con AMLO siguió la contratación mientras se desplomó la detección de EFOS.

**Limitaciones que reconocen**

- No auditaron los 3,529 contratos.
- La lista del SAT cambia, y una EFOS puede salir si gana ante el TFJA.
- Usan el monto de CompraNet, no las facturas.
- La muestra no es representativa.
- Las respuestas de transparencia fueron incompletas o evasivas.

**Qué tomar**

- **E3:** solo **definitivos**, con fecha de corte explícita y cruce **por RFC**. Las coincidencias por nombre se verifican a mano: ellos tuvieron que eliminar falsos positivos.
- **E3: lógica temporal.** Separar los contratos firmados **antes** de la publicación definitiva (exposición *ex post*) de los firmados **después** (falla en la debida diligencia). Su promedio de 8.1 años implica que casi todo será *ex post*.
- **E3:** comparar nuestro subconjunto de TI contra su base pública en los años que coinciden (2002–2022). Es una validación externa.
- **E3:** reportar montos nominales y reales, porque ellos solo dan nominales. Convertir USD con el FIX promedio anual, como ellos.

**Qué no hacer**

- No decir "corrupción" ni "fraude". Ellos hablan de contratos con empresas que no debían recibir fondos, y la lista 69-B es fiscal.
- No usar "presuntos".
- No dar nombres de empresas. Nuestro producto es solo agregado; ellos sí nombran porque es periodismo con verificación.

---

## 9. Nowak, Mazurczyk y Syta (2026): "Phishing in the Noise"

**Referencia (APA).** Nowak, M., Mazurczyk, W., & Syta, E. (2026). *Phishing in the noise: Analysis of CT-based phishing detection performance on free hosting platforms* (Cryptology ePrint Archive, Paper 2026/1501). https://eprint.iacr.org/2026/1501

**¿Texto completo?** **Sí** (13 páginas, preprint CC BY). André lo consiguió y está en `docs/investigacion/pdf/nowak-mazurczyk-syta-2026-phishing-in-the-noise.pdf`. Lo leyó Claude el 15 de noviembre de 2026.

**Pregunta de investigación.** ¿Qué tan bien funcionan los detectores de phishing basados en CT cuando el sitio está en una plataforma de *hosting* gratuito (FHP: Wix, Blogger, GitHub Pages, Vercel, etc.), donde el proveedor y no el atacante controla el subdominio y el certificado?

**Datos**
- Base de Hranický et al. (2024): phishing de PhishTank y OpenPhish; benignos de Cisco Umbrella y CESNET.
- Los benignos en FHP se completaron con listas Tranco de fines de 2023 al primer semestre de 2024, verificados con Google Safe Browsing. Los certificados se obtuvieron de crt.sh.
- **Nivel de dominio:** 84,899 registros. Son 41,568 de phishing en FHP, 4,155 benignos en FHP, 31,000 de phishing fuera de FHP y 8,176 del Tranco top 50k.
- **Nivel de certificado:** 24,725 certificados, deduplicados por *Subject Key Identifier*. Un comodín que cubre miles de subdominios inflaría las estadísticas si no se deduplica.

**Método**
- **14 atributos.**
  - X.509: CA emisora, país de la CA, validez, extensiones, tipo DV u OV, número de SAN.
  - CT: número de SCT y diferencia entre la inclusión en el log y `notBefore`.
  - URL, calculados sin el sufijo público: entropía, longitud, niveles de subdominio, guiones, TLD y "TLD escondido".
- **Correlación mixta:** Pearson, η y U de Theil.
- **Dos detectores reproducidos sobre datos solo de FHP:**
  - Sakurai et al.: agrupa Common Names con DBSCAN y la distancia de Ratcliff-Obershelp, y genera plantillas regex.
  - Phish-Hook: 8 atributos y DT, SVM, KNN y MLP, entrenados con el dataset UCI.

**Resultados clave**
- **Validez del certificado:** es el atributo X.509 que mejor separa phishing de benigno (η = 0.31). Los dos grupos de phishing tienen mediana de 89 días; los benignos, 364. Pero los autores lo atribuyen a la política de Let's Encrypt (90 días), no a la intención. La diferencia se mantiene aun controlando por número de SCT.
- **Tipo de certificado:** 95–97 % del phishing es solo DV. Los benignos tienen mucho más OV: 37.9 % en FHP y 49.5 % en Tranco.
- **CA:** Let's Encrypt emite el 71 % del phishing fuera de FHP, pero también el 33 % de los sitios populares benignos. **Usar Let's Encrypt no indica phishing.** En FHP, el phishing lo lidera Google Trust Services (57.8 %), por Blogger.
- **Número de SAN y de extensiones:** sin diferencias. Todos los grupos tienen mediana de 2 SAN.
- **Lo que separa FHP de no-FHP pesa más que lo que separa phishing de benigno.** Los niveles de subdominio dan η = 0.54 para FHP, contra 0.31 del mejor atributo de phishing. Los guiones y la entropía también reflejan la plataforma. El "TLD escondido" sale al revés de lo esperado: 41.4 % en benignos de FHP, por nombres de infraestructura de nube (región y servicio de AWS en el nombre).
- **Sakurai en FHP:** agrupa por plataforma, no por campaña. Un cluster de 38,292 certificados mezcló dominios sin relación y el 29.5 % quedó como ruido. Con ajustes, el ruido subió a 50 % y la mayoría de los clusters fueron copias del mismo nombre en dominios regionales de Blogger.
- **Phish-Hook en FHP:** la precisión de phishing es de 0.91 a 0.95, pero el *recall* de benignos es **0.00** en casi todos los modelos. **Marca casi todo como phishing**, porque en FHP los subdominios profundos y la entropía alta son normales. La exactitud global engaña porque hay 10 veces más phishing que benignos en la prueba.

**Limitaciones que reconocen**
- Solo usan CT, certificados y nombres de dominio; no ven contenido, redirecciones ni bajas de sitios.
- Deduplicar por SKI puede juntar certificados distintos con la misma llave.
- El grupo de benignos en FHP es chico (457 certificados).
- No tenían el código de ninguno de los dos detectores y los reprodujeron a partir de los artículos. Su Phish-Hook rinde de 4 a 15 puntos menos que el original.

**Qué tomar para nuestro proyecto**
- **E1, campañas por certificado o llave compartida.** Es la advertencia más directa: agrupar por certificado en plataformas de *hosting* junta dominios por **plataforma**, no por actor (su cluster de 38 mil). Excluir de las aristas de campaña los certificados de FHP y CDN conocidos, mantener una lista de dominios ápice de FHP (su Apéndice B) y vigilar el tamaño del componente más grande.
- **E1, separar niveles.** Contar y agregar a nivel de certificado (deduplicado) y aparte a nivel de dominio, igual que ellos. Encaja con nuestras tablas `certificates` y `por_dominio`.
- **E1, score.** No sumar puntos por "CA gratuita" ni por "Let's Encrypt". No usar la profundidad de subdominio ni la entropía como señales fuertes, porque en FHP son normales. Sí sirven, con peso bajo, la vigencia corta y el tipo DV, entendidos como "sitio desechable", no como prueba.
- **E1, cómo reportar.** Dar métricas por clase y precisión de alertas, nunca solo exactitud global.
- **E1, dominios en FHP** (por ejemplo `sat-devolucion.vercel.app`). El dominio registrado es el del proveedor, así que la marca hay que buscarla en el **subdominio** después de quitar el sufijo de la plataforma. Esto aplica a nuestra regla "el dominio registrado no es oficial".

**Qué no hacer**
- No presentar la validez de 90 días ni Let's Encrypt como "indicador de phishing" en el README.
- No llamar "campaña" a un componente conexo sin revisar que no sea una plataforma.

---

## Síntesis

### (a) Los 5 aprendizajes más útiles para el detector de suplantación (E1)

1. **Empezar con reglas y medir contra ellas.** En CT real, una base de reglas (Phishing Catcher) encontró 4 veces más phishing que RF o RNN a la misma FPR (Drichel et al.). El patrón dominante es incrustar la marca o el FQDN legítimo: *combo* es el 56 % del *squatting* (Tian et al.), y ya hay ejemplos de agencias fiscales como `hmrc.gov.uk-refund.cf` (Scheitle et al.). El detector base debe ser:
   - Reglas de token para SAT, `gob.mx`, bancos y programas sociales.
   - Palabras de contexto en español.
   - Los 5 tipos de *squatting*, incluidos homoglifos y punycode.
   - Exclusión del dominio legítimo con la PSL.
   - El ML solo como capa opcional.
2. **Evaluar como sistema de alertas, no como clasificador de laboratorio.** Reportar alertas falsas esperadas por día a una FPR fija, y la precisión de una muestra verificada a mano. Los números de 90 % sobre datos balanceados o ajenos a CT (Phish-Hook, Aldana) no dicen nada del desempeño real. En la red, la precisión de Tian bajó a ≈70 % y la de Drichel fue de 117 TP contra 2,251 FP por semana.
3. **Validación diferida y ventaja temporal como contribución medible.** Guardar cada detección y revisarla a los 7, 30 y 90 días en GSB, VirusTotal, PhishTank y OpenPhish. Reportar el porcentaje confirmado (cota inferior) y la ventaja mediana. Ambos trabajos lo dejan abierto: Drichel como trabajo futuro, y Tian muestra que el 91.5 % seguía sin listar después de un mes. CT se lee en minutos (*honeypot*: 73 s), así que la ventana existe.
4. **Controlar los confusores de infraestructura antes de agrupar campañas.** El *hosting* gratuito, los CDN, los certificados comodín o multi-inquilino y los sitios comprometidos generan atributos y aristas que no dependen del actor (Nowak et al., Drichel et al., Tian et al.). Para las componentes conexas sobre certificados y SPKI:
   - Separar el nivel de certificado del nivel de dominio.
   - Excluir certificados multi-inquilino.
   - Vigilar el componente gigante.
   - Etiquetar los registros defensivos que redirigen a la marca.
5. **Marcas cortas, salida graduada.** "SAT" tiene 3 letras y genera tanto ruido como `bt` en Tian et al. Hacen falta límites de token, palabras de contexto y listas blancas. Conviene reportar en niveles de severidad, al estilo Phish-Hook, en vez de un sí o no, porque eso se agrega bien en un producto agregado.

### (b) Los 3 aprendizajes más útiles para E2 y E3

1. **La temporalidad y el tipo de lista definen qué significa la métrica.** Hay que usar 69-B **definitivos**, con fecha de corte, y cruzar **por RFC** con verificación manual de los homónimos (Quinto Elemento). Además, conviene separar dos métricas:
   - Contratos **posteriores** a la publicación: falla en la debida diligencia.
   - Contratos **anteriores:** exposición *ex post*. Las EFOS operan en promedio 8.1 años antes de ser listadas, e IMCO aclara que su cruce no implica una sanción vigente al firmar.

   Medina-Hernández y Aldana etiquetan todos los contratos sin distinguir, y Aldana mezcla presuntos con definitivos.
2. **La estructura de red dice más que las señales de alerta por contrato, pero las etiquetas están sesgadas.**
   - Los atributos que más pesan son de red o de relación: *coreness* y eigenvector del proveedor (Medina-Hernández) y gasto por semana activa (Medina-Hernández y Aldana). El CRI ordenó peor que el azar.
   - Las sanciones caen más en procedimientos auditables. Una agencia con casi puras adjudicaciones directas puede verse "limpia" solo por falta de auditoría.
   - Esto se puede calcular en GDS como **descripción** de dónde están las EFOS de TI en la red, y al comparar agencias hay que reportar su proporción de adjudicaciones directas (*post-direct* y *real-direct*).
3. **Higiene de datos y comparabilidad.**
   - Agregar y partir por empresa: el 5 % de los proveedores tiene el 64 % de los contratos.
   - Estratificar las agencias por nivel de gasto (IMCO).
   - Documentar las rupturas de fuente: 2023 tiene dos bases de CompraNet no homologadas y 13 mil procedimientos sin tipo; faltan CFE y Pemex; luego viene la transición a ComprasMX.
   - Validar contra bases externas que ya existen: Quinto Elemento (2002–2022) y Zenodo de Aldana (2013–2020).
   - Para E2, CT revela subdominios que no aparecen en otras fuentes (Scheitle). Es una señal válida de "huella digital" por agencia, pero solo se publica como agregado.

### (c) Cómo posicionar la novedad del proyecto

Los trabajos sobre CT detectan phishing contra marcas globales (Apple, PayPal o Google) y clasifican certificados uno por uno. Ninguno se enfoca en el SAT, en bancos y programas sociales mexicanos ni en `gob.mx`. Scheitle et al. mencionan las agencias fiscales solo como anécdota, y Tian et al. proponen las agencias de gobierno como trabajo futuro. Nuestro detector agrupa campañas como componentes en un grafo de certificados y llaves, y mide la ventaja temporal frente a las listas negras. En compras públicas, los trabajos existentes ordenan contratos por riesgo (Aldana; Medina-Hernández) o miden el dinero que fue a EFOS en todo el gasto (Quinto Elemento; IMCO con sancionadas de la SFP). Ninguno conecta la huella digital observable de cada agencia (subdominios nuevos en CT) con sus compras de TI, ni mide con lógica temporal explícita la exposición del gasto de TI a la 69-B, con resultados solo agregados y una arquitectura de flujo casi en tiempo real (Cassandra + Neo4j/GDS).

### (d) Fuentes no accesibles o parciales

| Fuente | Estado | Dónde conseguirlo |
|---|---|---|
| IMCO (2024), IRC 2024: fórmula, normalización y ponderaciones | El reporte sí se leyó completo, pero **no trae** la metodología del puntaje | Pedirla a IMCO (área de anticorrupción) o revisar las notas metodológicas del IRC 2022 y 2023 en imco.org.mx, sabiendo que no son la versión 2024 |
| Quinto Elemento Lab: base de datos y diccionario | Se leyeron la metodología y el reportaje, pero no se descargaron los archivos | https://quintoelab.org/project/fantasmas-del-erario-base-de-datos |
| Drichel et al.: README del repositorio | El artículo se leyó completo; la página de GitLab no mostró el README | Clonar https://gitlab.com/rwth-itsec/ctl-pipeline |
