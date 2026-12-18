"""Valores inventados para las pruebas: RFC, nombres de proveedores y dominios.

Ninguno existe. Son la única excepción de `analisis.fugas`: el patrón de RFC no los cuenta como fuga. Las pruebas
usan estos y nunca un RFC, un nombre ni un dominio real.
"""

RFC_UNO = "AAA010101AA1"
RFC_DOS = "BBB020202BB2"
RFC = (RFC_UNO, RFC_DOS)
# Los de los fixtures de limpieza (Tarea 4): personas morales de 12, y una física de 13 que debe descartarse.
RFC_LIMPIEZA = ("CCC030303CC3", "DDD040404DD4", "EEE050505EE5", "AAAA010101AA1", "FFF060606FF6")

PROVEEDOR_UNO = "PROVEEDOR FICTICIO UNO"
PROVEEDOR_DOS = "PROVEEDOR FICTICIO DOS"
PROVEEDORES = (PROVEEDOR_UNO, PROVEEDOR_DOS)

DOMINIO_UNO = "zq1banco.com"
DOMINIO_DOS = "zq2banco.com"
DOMINIOS = (DOMINIO_UNO, DOMINIO_DOS)
