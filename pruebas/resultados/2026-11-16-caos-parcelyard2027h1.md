# Prueba de caos: parcelyard2027h1 (2026-11-16, 19:58 UTC)

SIGKILL al proceso del consumidor desde dentro del contenedor, a mitad de la ingesta, sin intervención manual.

| Medida | Valor |
|---|---|
| Checkpoint antes (A) | 844343040 |
| Checkpoint al matar (K) | 844368640 |
| Checkpoint 120 s después del reinicio (B) | 844393472 |
| RestartCount antes → después | 0 → 1 |
| Entradas verificadas en [A, B) | 50432 |
| Huecos | 0 |

Resultado: **aprobada**: se reinició solo, avanzó y no perdió entradas.
