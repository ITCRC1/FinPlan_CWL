/**
 * Evalúa una expresión aritmética escrita a mano en un campo de monto.
 *
 * ⚠️ **Existe porque presupuestar es multiplicar.** Owner, 2026-12-30: quería
 * escribir `170*12` en «Repartir parejo» en vez de sacar la cuenta aparte y
 * pegar 2040. Un monto mensual por doce meses, doce personas por un viático,
 * tres licencias por su precio: la cuenta ya estaba en la cabeza de quien
 * presupuesta y el campo la obligaba a pasar por la calculadora.
 *
 * Es un parser, **no `eval` ni `new Function`**: lo que se escribe acá es texto
 * de un formulario y no tiene por qué poder ejecutar nada. Entiende `+ - * / ( )`
 * y nada más; cualquier otro carácter devuelve NaN y el campo se marca malo,
 * igual que hoy con un número ilegible.
 *
 * Las comas se tiran como separador de miles, que es lo que hacía el `Number()`
 * anterior: `1,234.56` → 1234.56. Eso significa que `1,5` da 15 y no 1.5 — era
 * así antes de este archivo y cambiarlo rompería a quien pegue desde Excel.
 */
export function calcular(texto: string): number {
  const s = String(texto ?? "").replace(/[\s,$₡]/g, "").replace(/×/g, "*").replace(/÷/g, "/");
  if (!s) return NaN;
  if (!/^[0-9.+\-*/()]+$/.test(s)) return NaN;

  let i = 0;
  const fin = () => i >= s.length;
  const ver = () => s[i];

  // expr := term (('+' | '-') term)*
  function expr(): number {
    let v = term();
    while (!fin() && (ver() === "+" || ver() === "-")) {
      const op = s[i++];
      const d = term();
      v = op === "+" ? v + d : v - d;
    }
    return v;
  }

  // term := factor (('*' | '/') factor)*
  function term(): number {
    let v = factor();
    while (!fin() && (ver() === "*" || ver() === "/")) {
      const op = s[i++];
      const d = factor();
      v = op === "*" ? v * d : v / d;
    }
    return v;
  }

  // factor := ('-' | '+')* (numero | '(' expr ')')
  function factor(): number {
    if (fin()) return NaN;
    if (ver() === "+") { i++; return factor(); }
    if (ver() === "-") { i++; return -factor(); }
    if (ver() === "(") {
      i++;
      const v = expr();
      if (fin() || ver() !== ")") return NaN;
      i++;
      return v;
    }
    const desde = i;
    while (!fin() && /[0-9.]/.test(ver())) i++;
    if (i === desde) return NaN;
    const trozo = s.slice(desde, i);
    // Un solo punto: "1.2.3" no es un número.
    if ((trozo.match(/\./g) || []).length > 1) return NaN;
    const n = Number(trozo);
    return Number.isFinite(n) ? n : NaN;
  }

  const v = expr();
  // Sobró texto (ej. "2)" o "1 2"): la expresión no es válida.
  if (!fin()) return NaN;
  return Number.isFinite(v) ? v : NaN;
}

/** true si el texto trae una cuenta (y no un número pelado), para mostrar el resultado. */
export function esCuenta(texto: string): boolean {
  const s = String(texto ?? "").replace(/[\s,$₡]/g, "");
  return /[+*/()]/.test(s) || /\d-/.test(s);
}
