/**
 * Prueba de lib/calcular.ts. El frontend no tiene corredor de tests, así que
 * esto se corre a mano:  node lib/pruebas/calcular.prueba.mjs
 *
 * Vale la pena igual: el parser decide cuánta plata se guarda en el checkbook,
 * y un error suyo no se ve — devuelve un número plausible.
 */
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../calcular.ts", import.meta.url), "utf8")
  .replace(/: *(number|string|boolean)/g, "")
  .replace(/^export /gm, "");
const { calcular } = await import(
  "data:text/javascript," + encodeURIComponent(src + "\nexport { calcular };")
);

const casos = [
  // lo que pidió el owner
  ["170*12", 2040],
  ["170 * 12", 2040],
  ["$170*12", 2040],
  ["170×12", 2040],
  // números pelados: tienen que seguir funcionando igual que antes
  ["2040", 2040],
  ["1,234.56", 1234.56],
  ["-100", -100],
  ["1 2", 12],            // los espacios se tiran, como hacía el Number() viejo
  // aritmética de verdad
  ["12*100+50", 1250],
  ["(100+70)*12", 2040],
  ["170*12*1.13", 2305.2],
  ["1000/4", 250],
  ["3*(2+2)", 12],
  // lo que tiene que rechazar
  ["", NaN], ["abc", NaN], ["170*", NaN], ["1.2.3", NaN],
  ["2)", NaN], ["()", NaN], ["170**12", NaN],
  ["alert(1)", NaN],      // no es eval: nada se ejecuta
];

let mal = 0;
for (const [txt, esp] of casos) {
  const r = calcular(txt);
  const ok = Number.isNaN(esp) ? Number.isNaN(r) : Math.abs(r - esp) < 1e-9;
  if (!ok) { mal++; console.log(`MAL  ${JSON.stringify(txt)} -> ${r} (esperaba ${esp})`); }
}
console.log(mal ? `${mal} de ${casos.length} FALLAN` : `los ${casos.length} pasan`);
process.exit(mal ? 1 : 0);
