# Convocatorias y trabajos previos

Investigación del 15 de noviembre de 2026. Las fechas sin fuente directa dicen **(sin confirmar)**. Hay que verificar cada fecha en la fuente oficial antes de planear con ella.

## 1. Dónde presentar

| Lugar | Encaja con | Formato | Fecha | Confianza |
|---|---|---|---|---|
| [OECD Anti-Corruption Research Challenge 2027](https://www.oecd.org/en/events/2026/09/oecd-anti-corruption-research-challenge-2027.html) | Entregable 3 + Public Integrity Indicators (PII) de la OCDE | Artículo de hasta 2,000 palabras en inglés, con al menos una visualización original hecha con los PII. Se manda a PublicIntegrityIndicators@oecd.org | **8 de enero de 2027**. El premio es presentar en el Global Anti-Corruption & Integrity Forum (marzo de 2027) | Media-alta |
| [APWG eCrime](https://apwg.org/events) (IEEE) | Entregable 1 (CT y phishing) | Artículo con revisión por pares | La edición 2026 cerró en mayo y junio. Para 2027 sería entre mayo y junio **(sin confirmar)** | Alta en el ciclo, baja en la fecha |
| [ACM IMC 2027](https://conferences.sigcomm.org/imc/2026/cfp) | Medición de CT | Artículo corto; hay Student Workshop | Dos rondas: la primera a fines de noviembre de 2026 y la segunda entre abril y mayo de 2027 **(sin confirmar)** | Media |
| [LACNIC 47 / LACNOG 2027](https://www.lacnic.net) | Presentación técnica | Charla, sin artículo | LACNIC 47 es en mayo de 2027; LACNOG del 4 al 8 de octubre de 2027, con convocatoria hacia mayo | Alta |
| [MICAI](https://micai.org) / COMIA (México) | Detector y grafo | Artículo o póster | Otoño de 2027; la convocatoria todavía no sale | Media |
| [Datatón Anticorrupción SESNA](https://www.sesna.gob.mx) | Entregables 2 y 3 | Hackatón | Es anual desde 2018; todavía no hay convocatoria para 2026 o 2027 | Media |
| [Data & Policy (Cambridge)](https://www.cambridge.org/core/journals/data-and-policy) | Todo el proyecto | Artículo o *data paper* | Recibe en cualquier momento | Alta |
| [TMA (IFIP)](https://tma.ifip.org) | Medición de CT | Póster | Anual | Media |
| Premios estatales (OSFEM Edomex, Maratón Anticorrupción de Michoacán) | Entregables 2 y 3 | Varía | Convocatorias anuales entre agosto y octubre | Media |
| Data Science for Social Good (por ejemplo, [SUDS Toronto](https://datasciences.utoronto.ca/suds/)) | Formación | Programa de verano | Toronto cierra el 25 de enero de 2027 | Baja-media |

**Descartados o sin convocatoria vigente:**
- IACC: la edición 2026 ya cerró y suele ser bienal.
- OCP Lift: es para gobiernos y equipos.
- PAM 2027: probablemente ya cerró.
- Concurso de ensayo del TEPJF: es un ensayo, no un proyecto de datos.
- No se encontraron concursos 2026–27 de IMCO, MCCI, Transparencia Mexicana ni Codeando México.
- Falta revisar UNODC y FIRST.

## 2. Trabajos previos: CT para detectar phishing

- **Scheitle et al., IMC 2018, "The Rise of Certificate Transparency…"** ([arXiv](https://arxiv.org/abs/1809.08325)). Un piloto encontró unos 126 mil dominios candidatos a phishing, incluidos subdominios que imitaban a agencias fiscales (ATO, HMRC, IRS), y los reportaron a los CERT. Es el antecedente más cercano a la suplantación del SAT.
- **Drichel et al., ARES 2021, "Finding Phish in a Haystack"** ([arXiv](https://arxiv.org/abs/2106.12343), [código](https://gitlab.com/rwth-itsec/ctl-pipeline)). Pipeline modular para clasificar entradas de CT, históricas y en vivo.
- **Fasllija et al., "Phish-Hook"** ([PDF](https://pure.tugraz.at/ws/portalfiles/portal/25394076/156259641564590.pdf)). Aprendizaje automático sobre atributos de los certificados.
- **x0rz/phishing_catcher** ([GitHub](https://github.com/x0rz/phishing_catcher)). Score por palabras clave sobre CertStream, con umbral de 65. Es la línea base clásica contra la cual comparar el detector.
- **Tian et al., IMC 2018, "Needle in a Haystack"** ([DOI](https://doi.org/10.1145/3278532.3278569)). Confirmaron 1,175 dominios de phishing por *squatting*, y más del 90 % evadió las listas negras durante al menos un mes. Justifica medir en tiempo casi real.
- **Nowak y Mazurczyk 2026, "Phishing in the Noise"** ([ePrint](https://eprint.iacr.org/2026/1501)). Los servicios de hosting gratuito distorsionan los atributos de CT. Va en la sección de limitaciones.

## 3. Trabajos previos: datos e IA contra la corrupción en compras públicas

- **Medina-Hernández, Kertész y Fazekas 2025** ([arXiv 2512.19491](https://arxiv.org/abs/2512.19491)). Analizan 2.3 millones de contratos federales de México (2011–2022) con aprendizaje *positive-unlabeled*, usando como positivos a los proveedores sancionados. Los atributos de la red comprador–proveedor fueron los más importantes. *Corrección tras la lectura completa:* el 32 % es la ganancia promedio frente al azar, no frente a las señales de alerta. Ordenar contratos con el índice clásico de riesgo (CRI) dio un *lift* de 0.63, peor que el azar, contra 2.3 de su mejor modelo. Detalle en `2026-11-15-lectura-papers.md`. **Idea a tomar:** usar la 69-B como etiquetas positivas y aprovechar GDS.
- **Quinto Elemento Lab y OCI-UNAM, 2025** ([nota](https://grupoanimal.mx/politica/empresas-fantasma-erario-corrupcion-fox-pena-calderon-amlo)). Cruzaron CompraNet 2002–2022 con las EFOS definitivas: 3,529 contratos con 834 EFOS, por unos 11,492 millones de pesos. Las EFOS operaron en promedio 8.1 años antes de ser detectadas. **Es el antecedente directo del entregable 3. Idea a tomar:** medir el desfase entre la fecha del contrato y la fecha de inclusión en la lista.
- **IMCO, Índice de Riesgos de Corrupción** ([reporte 2024](https://imco.org.mx/wp-content/uploads/2024/12/ReporteIRC.pdf)). 27 indicadores por unidad compradora, en escala de 0 a 100. **Idea a tomar:** el diseño de un puntaje por dependencia.
- **Fazekas y Kocsis, BJPS 2020, Corruption Risk Index** ([CEU](https://research.ceu.edu/en/publications/an-objective-corruption-risk-index-using-public-procurement-data/)). **Idea a tomar:** validar los indicadores con regresión, no solo enunciarlos.
- **OCP, guía *Red Flags* 2024 y la librería Cardinal** ([OCP](https://www.open-contracting.org/2024/06/12/cardinal-an-open-source-library-to-calculate-public-procurement-red-flags/)). 73 indicadores sobre datos OCDS. **Idea a tomar:** nombrar los indicadores propios con esa nomenclatura.
- **Aldana, Falcón-Cortés y Larralde 2022** ([arXiv](https://arxiv.org/abs/2211.01478)). *Random forest* sobre CompraNet; las relaciones entre comprador y proveedor pesan más que los atributos de cada contrato.
- **MCCI y Animal Político, "La Estafa Maestra"** ([nota](https://grupoanimal.mx/noticias/la-estafa-maestra)). Contexto y validación cualitativa de casos.

## 4. Novedad

No se encontró ningún proyecto que combine CT u otras señales de infraestructura web con datos de compras públicas o de anticorrupción (confianza media). Lo más cercano:
- El piloto de Scheitle et al. con agencias fiscales, que no se liga al gasto público.
- La señal de alerta del IACRC "proveedor sin presencia en directorios ni en internet" ([guía](https://guide.iacrc.org/detection/red-flags-of-corruption-bid-rigging-and-other-schemes/red-flag-bidder-not-listed-in-directories-or-on-internet)).
- Notas de prensa sobre dominios falsos del SAT y de la SRE.

**No hay ningún estudio sistemático sobre la suplantación de dominios gob.mx o de programas sociales en México. Parece un hueco real.**
