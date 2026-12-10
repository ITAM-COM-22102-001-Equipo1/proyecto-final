"""Valores inventados para las pruebas: RFC, nombres de proveedores y dominios.

Ninguno existe. Son la única excepción de `analisis.fugas`: el patrón de RFC no los cuenta como fuga. Las pruebas
usan estos y nunca un RFC, un nombre ni un dominio real.
"""

RFC_UNO = "AAA010101AA1"
RFC_DOS = "BBB020202BB2"
RFC = (RFC_UNO, RFC_DOS)

PROVEEDOR_UNO = "PROVEEDOR FICTICIO UNO"
PROVEEDOR_DOS = "PROVEEDOR FICTICIO DOS"
PROVEEDORES = (PROVEEDOR_UNO, PROVEEDOR_DOS)

DOMINIO_UNO = "zq1banco.com"
DOMINIO_DOS = "zq2banco.com"
DOMINIOS = (DOMINIO_UNO, DOMINIO_DOS)
