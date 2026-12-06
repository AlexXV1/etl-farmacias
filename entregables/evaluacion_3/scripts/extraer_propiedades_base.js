// Extrae las propiedades iniciales de los objetos nativos de Qlik Sense (componentes nebula.js instalados con
// Qlik Sense Desktop) y las guarda en qlik/propiedades_base.json.
//
// Por qué: un objeto creado por la Engine API solo tiene las propiedades que se le envían. Los gráficos nativos
// esperan además sus propiedades por defecto (ejes, cuadrícula, tooltip, versión...): si faltan, el objeto existe
// y calcula, pero no se dibuja. La interfaz de Qlik las agrega al crear un objeto; el script de construcción las
// combina igual: propiedades_base[tipo] <- propiedades propias.
//
// Uso:  node entregables/evaluacion_3/scripts/extraer_propiedades_base.js [carpeta @nebula.js] [salida.json]
"use strict";
const fs = require("fs");
const path = require("path");

const NEBULA = process.argv[2] ||
  path.join(process.env.LOCALAPPDATA || "", "Programs", "Qlik", "Sense", "Client", "qmfe", "@nebula.js");
const SALIDA = process.argv[3] || path.join(__dirname, "..", "qlik", "propiedades_base.json");

// componente nebula -> qType del objeto en la app. Ojo: el tipo "table" es la tabla antigua del cliente
// (otras propiedades); la tabla nativa moderna es "sn-table".
const TIPOS = {
  "sn-bar-chart": "barchart", "sn-line-chart": "linechart", "sn-combo-chart": "combochart",
  "sn-scatter-plot": "scatterplot", "sn-pivot-table": "pivot-table", "sn-table": "sn-table", "sn-kpi": "kpi",
  "sn-filter-pane": "filterpane", "sn-action-button": "action-button", "sn-text": "sn-text",
};

function literal(t, inicio) {  // objeto literal balanceado que empieza en t[inicio] === "{"
  let prof = 0, enStr = null;
  for (let j = inicio; j < t.length; j++) {
    const c = t[j];
    if (enStr) { if (c === "\\") { j++; continue; } if (c === enStr) enStr = null; continue; }
    if (c === '"' || c === "'" || c === "`") { enStr = c; continue; }
    if (c === "{") prof++;
    else if (c === "}" && --prof === 0) return t.slice(inicio, j + 1);
  }
  throw new Error("literal sin cerrar");
}

function evaluar(t, lit) {
  // Evalúa el literal. Si usa constantes del bundle (p. ej. hn.LABEL del botón), define la constante con su
  // propio literal; si no se puede, la deja como objeto vacío (esa propiedad queda sin valor por defecto).
  const previas = {};
  for (let intento = 0; intento < 10; intento++) {
    const codigo = Object.entries(previas).map(([k, v]) => `const ${k}=${v};`).join("");
    try {
      return new Function(codigo + "return (" + lit + ");")();
    } catch (err) {
      const m = /^(\w+) is not defined/.exec(err.message) || /^Cannot access '(\w+)' before/.exec(err.message);
      if (!(err instanceof ReferenceError) || !m) throw err;
      const nombre = m[1];
      const def = new RegExp("[,;{(\\s]" + nombre + "=\\{").exec(t);
      let valor = "{}";
      if (def && previas[nombre] === undefined) {
        const candidato = literal(t, def.index + nombre.length + 2);
        try { new Function("return (" + candidato + ");")(); valor = candidato; } catch (e2) { /* se deja vacía */ }
      }
      previas[nombre] = valor;
    }
  }
  throw new Error("demasiadas constantes externas");
}

const resultado = { _origen: "Qlik Sense Desktop: " + NEBULA, _generado: new Date().toISOString(), tipos: {} };
for (const [sn, tipo] of Object.entries(TIPOS)) {
  const carpeta = path.join(NEBULA, sn);
  const version = fs.readdirSync(carpeta).sort().pop();
  const archivo = path.join(carpeta, version, "dist", sn + ".js");
  const t = fs.readFileSync(archivo, "utf8");
  const m = /\{version:(?:"[\d.]+"|JSON\.stringify\("[\d.]+"\))/.exec(t);
  if (!m) throw new Error("sin propiedades iniciales en " + archivo);
  const props = evaluar(t, literal(t, m.index));
  resultado.tipos[tipo] = props;
  console.log(`${tipo.padEnd(14)} <- ${sn}@${version} (${Object.keys(props).length} propiedades)`);
}
fs.writeFileSync(SALIDA, JSON.stringify(resultado, null, 1) + "\n");
console.log("guardado:", SALIDA);
