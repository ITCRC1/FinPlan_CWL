# -*- coding: utf-8 -*-
"""Arma la presentación de junta: python armar_pptx.py plantilla.pptx data.json salida.pptx

Ejecuta laminas.py por bloques (`# <n> · <nombre>`). En CWL cualquier error corta:
la presentación de CWL es la referencia y tiene que salir completa. En los otros
hoteles:
  * los bloques de SOLO_CWL no se arman (texto, precios y cifras propias de Corcovado);
  * un bloque que falla por falta de datos se quita entero y se avisa al final.
"""
import os, re, sys, traceback

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.stdout.reconfigure(encoding="utf-8")

# Láminas con contenido propio de Corcovado (Villas SH07, precios del paquete que dio
# el owner, Strategy 2027 & Vision 2028, presupuesto de mercadeo por evento, riesgos).
SOLO_CWL = {"2", "3", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "14b", "14v", "14w", "14x", "14y", "15-17", "18-29", "47"}
# Versiones genéricas de bloques de CWL: solo para los otros hoteles.
SOLO_OTROS = {"2g", "3g", "6g", "7g", "9g", "10g", "11g", "12g", "14g", "14bg", "18g"}

ENC = re.compile(r"^# (\d+[a-z]{0,2}(?:-\d+)?) · ", re.M)


def bloques(src):
    cortes = [(m.start(), m.group(1)) for m in ENC.finditer(src)]
    pre = src[:cortes[0][0]]
    out = []
    for i, (ini, clave) in enumerate(cortes):
        fin = cortes[i + 1][0] if i + 1 < len(cortes) else len(src)
        out.append((clave, src[ini:fin]))
    return pre, out


def quitar_desde(prs, n0):
    lst = prs.slides._sldIdLst
    for sid in list(lst)[n0:]:
        prs.part.drop_rel(sid.rId)
        lst.remove(sid)


def main():
    ruta = os.path.join(AQUI, "laminas.py")
    src = open(ruta, encoding="utf-8").read()
    pre, bl = bloques(src)
    g = {"__name__": "laminas", "__file__": ruta}
    exec(compile(pre, ruta, "exec"), g)
    cwl = g["HOTEL"] == "CWL"
    D = g["D"]
    saltadas, fallas = [], []
    for clave, code in bl:
        if cwl and clave in SOLO_OTROS:
            continue
        if not cwl and clave in SOLO_CWL:
            saltadas.append(clave)
            continue
        if clave in ("46", "46b") and not g["M"].get("otb"):
            saltadas.append(clave + " (sin pacing de Opera)")
            continue
        n0 = len(D.prs.slides._sldIdLst)
        try:
            exec(compile("\n" * src[:src.index(code)].count("\n") + code, ruta, "exec"), g)
        except Exception as e:
            if cwl:
                raise
            quitar_desde(D.prs, n0)
            D.n = len(D.prs.slides._sldIdLst)
            fallas.append((clave, f"{type(e).__name__}: {e}"))
            traceback.print_exc(limit=1)
    D.save(g["OUT"])
    print("slides", D.n, "->", g["OUT"])
    if saltadas:
        print("no se armaron (solo CWL o sin datos):", ", ".join(saltadas))
    for clave, err in fallas:
        print(f"FALTA lámina {clave}: {err}")


if __name__ == "__main__":
    main()
