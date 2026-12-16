"""El actuarial a Excel, con el formato del «Reporte de obligaciones laborales»."""
from __future__ import annotations

import io
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app import rh_servicio as srv

_T = PatternFill("solid", fgColor="1F3A4D")
_P = PatternFill("solid", fgColor="E8EEF2")


def _hoja(wb, nombre, titulo, encabezados, filas, sumar=(), formatos=None):
    ws = wb.create_sheet(nombre)
    ws["A1"], ws["A1"].font = titulo, Font(bold=True, size=13)
    for c, h in enumerate(encabezados, 1):
        x = ws.cell(3, c, h)
        x.font, x.fill = Font(bold=True, color="FFFFFF"), _T
        x.alignment = Alignment(wrap_text=True, vertical="center")
    for i, f in enumerate(filas, 4):
        for c, v in enumerate(f, 1):
            x = ws.cell(i, c, v)
            if isinstance(v, date):
                x.number_format = "dd/mm/yyyy"
            elif not isinstance(v, (str, type(None), int)):
                x.number_format = (formatos or {}).get(c, "#,##0.00")
    n = 4 + len(filas)
    ws.cell(n, 1, "TOTAL")
    for c in sumar:
        L = get_column_letter(c)
        x = ws.cell(n, c, f"=SUM({L}4:{L}{n - 1})" if filas else 0)
        x.number_format = "#,##0.00"
    for c in range(1, len(encabezados) + 1):
        ws.cell(n, c).font, ws.cell(n, c).fill = Font(bold=True), _P
        ancho = max([len(str(encabezados[c - 1])) // 2 + 4] + [
            len(f"{f[c-1]:,.2f}" if hasattr(f[c-1], "quantize") else str(f[c-1] or "")) for f in filas] or [10])
        ws.column_dimensions[get_column_letter(c)].width = min(44, max(11, ancho + 2))
    ws.freeze_panes = "C4"
    return ws


def libro(d: srv.Datos, corte: date) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    filas = sorted(d.al_corte(corte), key=lambda f: (f["departamento"] or "", f["nombre"]))
    al = corte.strftime("%d/%m/%Y")
    _hoja(wb, "Actuarial", f"Obligaciones laborales al {al} (CRC)", [
        "Trabajador", "Identificación", "Puesto", "Departamento", "Ingreso", "Antigüedad",
        "Salario diario", "Vac. (días)", "Monto vac.", "Días cesantía", "Monto cesantía",
        "Días preaviso", "Monto preaviso", "Aguinaldo", "Aguinaldo período anterior",
        "Total obligaciones", "Avisos"],
        [[f["nombre"], f["cedula"], f["puesto"], f["departamento"], f["ingreso"],
          f"{f['anios']} años, {f['meses']} meses, {f['dias']} días", f["salario_diario"],
          f["vacaciones_dias"], f["vacaciones"], f["cesantia_dias"], f["cesantia"],
          f["preaviso_dias"], f["preaviso"], f["aguinaldo"], f["aguinaldo_anterior"],
          None, ", ".join(AVISOS.get(a, a) for a in f["avisos"])] for f in filas],
        sumar=(8, 9, 11, 13, 14, 15, 16))
    ws = wb["Actuarial"]
    for r in range(4, 4 + len(filas)):
        ws.cell(r, 16, f"=I{r}+K{r}+M{r}+N{r}+O{r}").number_format = "#,##0.00"
    for nombre, campo in (("Por departamento", "departamento"), ("Por puesto", "puesto")):
        _hoja(wb, nombre, f"Personas y obligaciones al {al}", [
            campo.capitalize(), "Personas", "Salario base", "Vacaciones", "Cesantía", "Preaviso",
            "Aguinaldo", "Aguinaldo período anterior", "Total"],
            [[g["grupo"] or "Sin asignar", g["personas"], g["salario_base"], g["vacaciones"],
              g["cesantia"], g["preaviso"], g["aguinaldo"], g["aguinaldo_anterior"], g["total"]]
             for g in srv.agrupar(filas, campo)], sumar=range(2, 10))
        wb[nombre].cell(4 + len(srv.agrupar(filas, campo)), 2).number_format = "0"
    meses = sorted({am for s in d.salarios.values() for am in s if am <= (corte.year, corte.month)})
    _hoja(wb, "Salarios", f"Salarios acumulados al {al}",
          ["Código", "Trabajador"] + [f"{m:02d}/{a}" for a, m in meses],
          [[e.codigo, e.nombre] + [(d.salarios[e.id].get(am) or (None,))[0] for am in meses]
           for e in d.gente if d.salarios.get(e.id)], sumar=range(3, 3 + len(meses)))
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


MOTIVO = {
    "DESPIDO_CON_RESPONSABILIDAD": "Despido con responsabilidad patronal", "RENUNCIA": "Renuncia",
    "DESPIDO_SIN_RESPONSABILIDAD": "Despido sin responsabilidad",
    "FIN_DE_CONTRATO": "Fin de contrato", "PENSION_O_FALLECIMIENTO": "Pensión o fallecimiento",
}


def libro_grupo(filas: list[dict], fecha: date, motivo: str) -> bytes:
    """Las personas escogidas en «Terminar por departamento», con su liquidación."""
    wb = Workbook()
    wb.remove(wb.active)
    filas = sorted(filas, key=lambda f: (f["departamento"] or "", f["nombre"]))
    tit = f"{MOTIVO.get(motivo, motivo)} al {fecha.strftime('%d/%m/%Y')} (CRC)"
    _hoja(wb, "Terminaciones", tit, [
        "Trabajador", "Identificación", "Puesto", "Departamento", "Ingreso", "Antigüedad",
        "Salario base", "Salario diario", "Vac. (días)", "Monto vac.", "Días cesantía",
        "Monto cesantía", "Días preaviso", "Monto preaviso", "Aguinaldo",
        "Aguinaldo período anterior", "Total a pagar", "Avisos"],
        [[f["nombre"], f["cedula"], f["puesto"], f["departamento"], f["ingreso"],
          f"{f['anios']} años, {f['meses']} meses, {f['dias']} días", f["salario_base"],
          f["salario_diario"], f["vacaciones_dias"], f["vacaciones"], f["cesantia_dias"],
          f["cesantia"], f["preaviso_dias"], f["preaviso"], f["aguinaldo"],
          f["aguinaldo_anterior"], None, ", ".join(AVISOS.get(a, a) for a in f["avisos"])]
         for f in filas], sumar=(7, 9, 10, 12, 14, 15, 16, 17))
    ws = wb["Terminaciones"]
    for r in range(4, 4 + len(filas)):
        ws.cell(r, 17, f"=J{r}+L{r}+N{r}+O{r}+P{r}").number_format = "#,##0.00"
    gs = srv.agrupar(filas, "departamento")
    _hoja(wb, "Por departamento", tit, [
        "Departamento", "Personas", "Salario base", "Vacaciones", "Cesantía", "Preaviso",
        "Aguinaldo", "Aguinaldo período anterior", "Total"],
        [[g["grupo"] or "Sin asignar", g["personas"], g["salario_base"], g["vacaciones"],
          g["cesantia"], g["preaviso"], g["aguinaldo"], g["aguinaldo_anterior"], g["total"]]
         for g in gs], sumar=range(2, 10)).cell(4 + len(gs), 2).number_format = "0"
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


AVISOS = {
    "SIN_INGRESO": "sin fecha de ingreso", "SIN_PUESTO": "sin puesto",
    "SIN_VACACIONES": "sin saldo de vacaciones", "SALARIO_ESTIMADO": "meses estimados con salario base",
    "SALARIO_CONTRACTUAL": "meses con salario contractual",
    "SALARIOS_ANTES_DEL_INGRESO": "reingreso",
}
