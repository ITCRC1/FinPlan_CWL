# Hoja «Auditoría externa» — se ejecuta dentro de libro_budget.py (exec), con su namespace.
#
# Registro de la revisión externa del Cash Flow 2027 (13/14-dic-2026): qué se cambió en
# FinPlan, con qué evidencia, cuánto movió la caja, qué se validó sin cambio y qué queda
# pendiente. Los ANTES y los efectos son los medidos el día de la auditoría (no cambian);
# la columna «hoy» es fórmula viva contra el Resumen, así el libro dice si algo se movió
# después. Solo va en el paquete del Budget 2027 · Working: los ajustes se cargaron en
# ese escenario (las versiones Draft heredan los criterios pero no la fila de ajuste).
#
# Ninguna referencia a Supuestos lleva un número de fila escrito a mano: salen de
# P_ROW / MAN / MATRIZ_R0, igual que el resto del generador.

AUD_ACTIVA = KEY == "W" and int(SC.get("year") or 0) == 2027

if AUD_ACTIVA:
    AU = wb.create_sheet("Auditoría externa")
    title(AU, "Auditoría externa del Cash Flow 2027 — cambios cargados en FinPlan",
          "Revisión externa de 11 puntos (13-dic-2026). Cada cambio está cargado en FinPlan (Budget 2027 · Working) y se ve en Supuestos con su nota. "
          "ANTES y efecto = medidos el día de la auditoría; la columna «hoy» es fórmula contra el Resumen.")
    _ren = P_ROW["Retención Renta sobre tarjeta"]
    _nov = MATRIZ_R0 + 11               # fila de noviembre de la matriz
    _aj = MAN["OTH_ADJUST"]
    _lag = P_ROW["Rezago pago del servicio (meses)"]
    _open = P_ROW["Caja inicial 1-ene-2027"]
    WRAP = Alignment(wrap_text=True, vertical="top")

    def _fila(_ra, vals, bold=False, fmts=None, alto=None):
        for k, v in enumerate(vals):
            c = put(AU, f"{L(2 + k)}{_ra}", v, bold=bold, fmt=(fmts or {}).get(k))
            c.alignment = WRAP
        if alto:
            AU.row_dimensions[_ra].height = alto

    _ra = 4
    put(AU, f"B{_ra}", "1. Resultado", bold=True)
    _ra += 1
    hdr_row(AU, _ra, ["", "", "Antes de la auditoría", "Después (13-dic-2026)", "Hoy (este libro)", "Diferencia hoy − antes"])
    for lab, antes, desp, hoy in (
        ("Caja final dic-2027", 1118295.93, 1039986.74, "=Resumen!N42"),
        ("Caja mínima de cierre de mes (enero)", 493997.88, 475905.85, "=MIN(Resumen!C42:N42)"),
        ("Caja inicial 1-ene-2027", 297526.29, 290549.44, f"=Supuestos!C{_open}"),
    ):
        _ra += 1
        _fila(_ra, [lab, antes, desp, hoy, f"=E{_ra}-C{_ra}"], fmts={1: NUM, 2: NUM, 3: NUM, 4: NUM})
    _ra += 1
    note(AU, f"B{_ra}", "La caja bajó 78,309: la evidencia no sostenía la cifra anterior. Contra 2026 real (ene–oct) el modelo sigue siendo conservador: genera 286k menos caja que la realidad.")

    _ra += 2
    put(AU, f"B{_ra}", "2. Cambios cargados en FinPlan", bold=True)
    _ra += 1
    hdr_row(AU, _ra, ["", "Qué (dónde se ve)", "Antes", "Después", "Evidencia", "Efecto en caja dic-27 (día de la auditoría)"])
    cambios = [
        (f"Retención de renta sobre tarjeta (Supuestos C{_ren})", "0%", "1.67%",
         "Existe y el modelo la tenía en 0: cuenta 1000-0002-020-002-001-01 'BAC - Ret. impuesto renta de afiliados', ago-26 2,460 · sep-26 2,722 · oct-26 5,129. Es anticipo de renta: sale de caja y reduce la renta de mar-2028.",
         "−50,083 (mínima −5,578)"),
        (f"Matriz de cobro, fila Nov (Supuestos C{_nov}:F{_nov})", "7.0% / 13.3% / 16.0% / 15.5%", "7.7% / 4.1% / 6.7% / 33.4%",
         "Llegadas de nov-2026 (journal de Opera): el 51.5% de sus depósitos entró en octubre. Se conserva el total de anticipo (51.85%); solo cambia cuándo entra.",
         "0 en dic; ago −47,224, sep −98,938"),
        (f"Ajuste manual (Supuestos fila {_aj})", "0", "−21,248.95 repartido por mes",
         "(a) Depósitos cobrados hasta el 31-oct-2026 que la matriz volvía a cobrar en 2027, medido reserva por reserva en Opera: neto −12,786. (b) Cuentas por pagar reales de oct-26 que el modelo no pagaba (200,232 vs 191,769 reconstruido): −8,462.95 en enero.",
         "−21,249"),
        (f"Rezago del pago del servicio 10% (Supuestos C{_lag})", "Fijo en 1 (no se podía cambiar)", "Conectado a Ventana fila 43",
         "Parecía editable y no movía nada. Con 1 da exactamente lo mismo; con 2 meses: +6,003.", "0"),
        (f"Caja inicial 1-ene-2027 (Supuestos C{_open})", "297,526.29", "290,549.44",
         "La retención de tarjeta también aplica a nov–dic 2026: el cierre de 'Forecast November CF' bajó 6,977. Re-anclado en cadena 2027 → 2028 → 2029 (owner, 13-dic-2026).",
         "−6,977"),
        ("Textos (Supuestos D6; Criterios)", "—", "Corregidos",
         "El depósito del mismo mes no mueve la caja (0% y 20% dan lo mismo); la factura de planilla de dic-26 es 181,403.33 (no 185,825); la renta 2026 es 0 (no 10,000).", "0"),
    ]
    for c_ in cambios:
        _ra += 1
        _fila(_ra, list(c_), alto=62)

    _ra += 2
    put(AU, f"B{_ra}", "3. Los 11 puntos de la revisión", bold=True)
    _ra += 1
    hdr_row(AU, _ra, ["", "Punto", "Estado", "Qué se encontró", "Sensibilidad (caja dic-27 / mínima)"])
    puntos = [
        ("01 · Matriz de cobro", "Ajustado (fila Nov)", "Las 12 filas suman 100%. Contra 2026: sesgo −24.7% (cobra más tarde que la realidad: conservador). Factor bruto medido 1.09–1.14 (se conserva 1.11).", "Factor 1.00: +3.5k / +7.6k"),
        ("02 · Saldos de apertura", "Ajustado", "Los 214k de diferencia del balance son de balance, no de caja (depósitos de más de 4 meses y diferencia contabilidad vs Opera). Efecto real en 2027: −12,786.", "—"),
        ("03 · Agencias", "Validado · falta antigüedad de saldos", "El mayor respalda 8 días (8.3 ponderados ago–sep). Los saldos ene–may 2026 quedan entre 8 y 30 días.", "30 días: −91k / −160k"),
        ("04 · Octubre y 2028", "Validado", "Los 442,671 de anticipos de octubre están respaldados por lo cobrado para dic-2026. ≈795k de la caja de dic-27 son anticipos de estadías 2028.", "Anticipos 2028 −10%: −77k"),
        ("05 · Inventario", "Validado", "La comida no se inventaría; el inventario es A&B. Compras = consumo.", "Inventario como 2026: −45k / −5k"),
        ("06 · Proveedores 60/40", "Validado (conservador) · ajustado el residuo", "Pago real medido: ~30% el mismo mes. CRÍTICO: la CxP del mayor subió ₡203M (~450k) en noviembre.", "80/20: −1.7k / −18.5k"),
        ("07 · Factura de planilla", "Validado · falta fecha bancaria", "Cada factura de diciembre sale una sola vez (dic-26 en ene-27; dic-27 en 2028). Lleva IVA.", "Pago quincenal: −107k / −107k"),
        ("08 · Aguinaldo, vacaciones, servicio", "Validado · rezago conectado", "Aguinaldo en diciembre respaldado por el mayor. Vacaciones inmateriales.", "Aguinaldo completo: −4.6k"),
        ("09 · IVA y renta", "Ajustado (retención) · falta crédito de IVA", "Ni 85,090 ni 183,220 son el crédito de IVA: el mayor da ≈206k a favor (mitad de la obra de villas). El 13% sobre todas las compras es conservador.", "Crédito 0: −60k · renta completa: −121k"),
        ("10 · Contratos, seguro, moneda", "Validado · riesgo cambiario", "Seguro semestral es conservador. 69% de los pagos en colones. Fee pagado el mismo mes en ago–nov 2026.", "TC ±5%: −180k / +163k · TC 445: −112k"),
        ("11 · Reserva 4% y liquidez", "Validado", "La reserva (252,563) sale de caja. La caja propia (caja − depósitos de huéspedes) es negativa en ene-27 y en oct–nov.", "Reserva en el banco: +253k (restringida)"),
    ]
    for p_ in puntos:
        _ra += 1
        _fila(_ra, list(p_), alto=48)

    _ra += 2
    put(AU, f"B{_ra}", "4. Decisiones del owner y pendientes", bold=True)
    _ra += 1
    hdr_row(AU, _ra, ["", "Tema", "Estado", "Qué falta", "Responsable"])
    pend_aud = [
        ("Tipo de cambio", "DECIDIDO 14-dic-2026: se queda en 460", "Mostrar a los dueños la sensibilidad a ≈445 (−111,947).", "Owner"),
        ("Presentación a los dueños", "DECIDIDO 14-dic-2026: después del cierre de noviembre", "Re-anclar con banco real y CxP real al 30-nov, repetir las pruebas y regenerar este libro.", "Contabilidad, Tesorería"),
        ("CxP de noviembre (~450k)", "Crítico", "Auxiliar de CxP al cierre con tipo (operación / capex / planilla) y plan de pago. Si ~408k se pagan en enero y la caja inicial no lo refleja, la mínima bajaría a ≈86k.", "Cuentas por Pagar, Tesorería"),
        ("Fecha de pago de la factura de planilla", "Pendiente", "Pagos bancarios al proveedor ago–nov 2026 y contrato.", "Planilla, Tesorería"),
        ("Crédito de IVA y pérdidas fiscales", "Pendiente", "D-104 jul–nov y saldo a favor certificado; uso de las pérdidas contra la renta 2027.", "Asesor fiscal, Contabilidad"),
        ("Antigüedad de saldos de agencias", "Pendiente", "Cuenta 3773 a la fecha de cierre.", "Cuentas por Cobrar"),
        ("Management fee", "Pendiente", "Contrato: ¿se paga el mismo mes? (así se pagó ago–nov 2026; hasta −33k).", "Owner"),
        ("Caja mínima y reserva 4%", "Pendiente", "Fijar un piso de caja operativa y decidir si la reserva va a una cuenta separada.", "Owner, Contraloría"),
    ]
    for p_ in pend_aud:
        _ra += 1
        _fila(_ra, list(p_), alto=40)

    for col, w in zip("ABCDEFG", (3, 34, 24, 24, 70, 30, 18)):
        AU.column_dimensions[col].width = w

    # Nota en la fila de noviembre de la matriz: el valor cambió y tiene que decir por qué.
    S[f"B{_nov}"].comment = Comment(
        "Auditoría externa 13-dic-2026: fila recalibrada con las llegadas de nov-2026 (journal de Opera). "
        "Antes 7.0/13.3/16.0/15.5%; ahora 7.7/4.1/6.7/33.4% (el 51.5% de los depósitos de noviembre entró en octubre). "
        "Mismo total de anticipo. Ver hoja 'Auditoría externa'.", "FinPlan")
