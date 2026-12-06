// Chat web del agente «Farmacias Chile DAR».
// Todo texto que viene del modelo o de la base se inserta como texto (textContent / nodos de texto), nunca como HTML.
"use strict";

(() => {
  const TOKEN = document.querySelector('meta[name="token"]').content;
  const $ = (id) => document.getElementById(id);

  // ------------------------------------------------------------------------------------------------ construcción del DOM
  function el(tag, opciones = {}, ...hijos) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(opciones)) {
      if (v === undefined || v === null || v === false) continue;
      if (k === "clase") n.className = v;
      else if (k === "texto") n.textContent = v;
      else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
      else n.setAttribute(k, v === true ? "" : String(v));
    }
    agregar(n, hijos);
    return n;
  }
  function agregar(n, hijos) {
    for (const h of hijos.flat(3)) {
      if (h === null || h === undefined || h === false) continue;
      n.append(h instanceof Node ? h : String(h));
    }
  }
  const NS = "http://www.w3.org/2000/svg";
  function sv(tag, attrs = {}, ...hijos) {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) n.setAttribute(k, String(v));
    for (const h of hijos.flat(3)) if (h !== null && h !== undefined) n.append(h instanceof Node ? h : document.createTextNode(String(h)));
    return n;
  }

  // ------------------------------------------------------------------------------------------------ formato (es-CL)
  const num = (v) => (v === null || v === undefined || v === "" || isNaN(Number(v)) ? null : Number(v));
  function fmt(x, dec = 0) {
    const [e, d] = Math.abs(x).toFixed(dec).split(".");
    return (x < 0 ? "−" : "") + e.replace(/\B(?=(\d{3})+(?!\d))/g, ".") + (d ? "," + d : "");
  }
  const pct = (v) => (num(v) === null ? "—" : fmt(num(v), 2) + "\u00a0%");
  const entero = (v) => (num(v) === null ? "—" : fmt(num(v), 0));
  function pp(v) {
    const x = num(v);
    if (x === null) return "—";
    return (x > 0 ? "+" : x < 0 ? "−" : "") + fmt(Math.abs(x), 2) + "\u00a0pp";
  }
  const fecha = (iso) => (iso ? String(iso).slice(0, 10).split("-").reverse().join("-") : "—");
  function fechaHora(s) {
    if (!s) return "—";
    const [d, h] = String(s).split(" ");
    return fecha(d) + (h ? " a las " + h : "");
  }
  const corto = (iso) => (iso ? fecha(iso).slice(0, 5) : "");
  const plural = (n, uno, varios) => `${fmt(n)} ${n === 1 ? uno : varios}`;

  // ------------------------------------------------------------------------------------------------ íconos y estado
  function icono(tipo) {
    const s = sv("svg", { viewBox: "0 0 16 16", width: 14, height: 14, "aria-hidden": "true", class: "icono" });
    const trazo = { fill: "none", stroke: "currentColor", "stroke-width": 2.2, "stroke-linecap": "round", "stroke-linejoin": "round" };
    if (tipo === "ok") s.append(sv("path", { d: "M3.5 8.5l3 3 6-7", ...trazo }));
    else if (tipo === "no") s.append(sv("path", { d: "M4.5 4.5l7 7M11.5 4.5l-7 7", ...trazo }));
    else s.append(sv("circle", { cx: 8, cy: 8, r: 6.5, fill: "none", stroke: "currentColor", "stroke-width": 1.6 }),
      sv("path", { d: "M8 4.8v3.8M8 11.2v.1", ...trazo, "stroke-width": 1.8 }));
    return s;
  }
  function estadoChip(cumple, si = "Cumple", no = "No cumple") {
    return el("span", { clase: "estado " + (cumple ? "estado-ok" : "estado-no") }, icono(cumple ? "ok" : "no"), cumple ? si : no);
  }

  // ------------------------------------------------------------------------------------------------ tooltip
  const tooltip = $("tooltip");
  function mostrarTooltip(x, y, valor, ...lineas) {
    tooltip.replaceChildren(el("strong", { texto: valor }), ...lineas.filter(Boolean).map((l) => el("div", { texto: l })));
    tooltip.hidden = false;
    const r = tooltip.getBoundingClientRect();
    const left = Math.min(window.innerWidth - r.width - 8, x + 14);
    const top = y - r.height - 10 < 8 ? y + 16 : y - r.height - 10;
    tooltip.style.left = left + "px";
    tooltip.style.top = top + "px";
  }
  const ocultarTooltip = () => { tooltip.hidden = true; };
  window.addEventListener("scroll", ocultarTooltip, true);

  // ------------------------------------------------------------------------------------------------ texto del modelo
  // Markdown mínimo y seguro: párrafos, listas con «-», «*» o «1.», **negrita** y `código`.
  function enLinea(texto) {
    texto = texto.replace(/ (%|pp)(?=[\s.,;:)]|$)/g, "\u00a0$1");
    const nodos = [];
    const re = /(\*\*[^*]+\*\*|`[^`]+`)/g;
    let ultimo = 0, m;
    while ((m = re.exec(texto))) {
      if (m.index > ultimo) nodos.push(texto.slice(ultimo, m.index));
      const t = m[0];
      nodos.push(t.startsWith("**") ? el("strong", { texto: t.slice(2, -2) }) : el("code", { texto: t.slice(1, -1) }));
      ultimo = m.index + t.length;
    }
    if (ultimo < texto.length) nodos.push(texto.slice(ultimo));
    return nodos;
  }
  function textoModelo(texto) {
    const cont = el("div", { clase: "respuesta" });
    let lista = null, tipoLista = null;
    for (const cruda of String(texto).split("\n")) {
      const linea = cruda.trim();
      const vi = linea.match(/^[-*•]\s+(.*)$/), nu = linea.match(/^\d+[.)]\s+(.*)$/);
      if (vi || nu) {
        const tipo = vi ? "ul" : "ol";
        if (!lista || tipoLista !== tipo) { lista = el(tipo); tipoLista = tipo; cont.append(lista); }
        lista.append(el("li", {}, enLinea((vi || nu)[1])));
        continue;
      }
      lista = null;
      if (!linea) continue;
      if (/^#{1,6}\s/.test(linea)) { cont.append(el("p", {}, el("strong", { texto: linea.replace(/^#+\s*/, "") }))); continue; }
      cont.append(el("p", {}, enLinea(linea)));
    }
    return cont;
  }

  // ------------------------------------------------------------------------------------------------ datos de la base
  const NOMBRES = {
    consultar_kpi: "valor de los KPI", ficha_kpi: "ficha del KPI", evolucion_kpi: "evolución del KPI",
    cobertura_regiones: "cobertura por región", comunas: "comunas", estado_carga: "estado de la carga",
    listar_cortes: "cortes disponibles",
  };
  const ROTULOS = { codigo: "", corte: "corte", region: "región", condicion: "condición", comuna: "comuna" };
  function parametrosLegibles(p) {
    return Object.entries(p || {}).map(([k, v]) => (ROTULOS[k] ? `${ROTULOS[k]} ${v}` : String(v))).join(", ");
  }

  function tablaVista(encabezados, filas) {
    return el("details", { clase: "tabla-vista" }, el("summary", { texto: "Ver como tabla" }),
      el("table", {}, el("thead", {}, el("tr", {}, encabezados.map((h) => el("th", { texto: h })))),
        el("tbody", {}, filas.map((f) => el("tr", {}, f.map((c) => el("td", { texto: c })))))));
  }

  function bloqueKpi(r) {
    const lista = r.kpi || [];
    const grande = lista.length === 1;
    const bloque = el("div", { clase: "datos-bloque" });
    if (!grande) bloque.append(el("h4", { texto: `${lista.length} indicadores` }));
    const rejilla = el("div", { clase: "kpis" + (grande ? " kpis-uno" : "") });
    for (const k of lista) {
      const cumple = k.estado_meta === "Cumple";
      const menorMejor = String(k.meta || "").trim().startsWith("≤");
      const v = num(k.variacion_pp);
      let variacion = null;
      if (v !== null) {
        const mejora = menorMejor ? v < 0 : v > 0;
        variacion = v === 0 ? "sin cambio" :
          el("span", { clase: mejora ? "delta-mejora" : "delta-empeora" },
            el("span", { clase: "flecha", texto: v > 0 ? "▲ " : "▼ " }), pp(v), k.corte_anterior ? ` desde el ${fecha(k.corte_anterior)}` : "");
      }
      const valor = k.unidad === "%" ? pct(k.valor) : `${entero(k.valor)} ${k.unidad || ""}`;
      rejilla.append(el("div", { clase: "kpi" + (grande ? " kpi-grande" : "") },
        el("div", { clase: "kpi-cabeza" }, el("span", { clase: "kpi-codigo", texto: k.codigo }), el("span", { clase: "kpi-nombre", texto: k.kpi_nombre })),
        el("div", {},
          el("div", { clase: "kpi-valor", texto: valor }),
          el("div", { clase: "kpi-meta" }, estadoChip(cumple), el("span", { texto: `Meta ${k.meta}` }))),
        el("dl", { clase: "kpi-detalle" },
          el("dt", { texto: "Numerador / denominador" }), el("dd", { texto: `${entero(k.numerador)} / ${entero(k.denominador)}` }),
          el("dt", { texto: "Brecha a la meta" }), el("dd", { texto: pp(k.brecha_pp) }),
          variacion ? [el("dt", { texto: "Variación" }), el("dd", {}, variacion)] : null,
          k.region_minima ? [el("dt", { texto: "Región que lo determina" }), el("dd", { texto: k.region_minima })] : null)));
    }
    bloque.append(rejilla);
    return { bloque, corte: r.corte, fuente: r.fuente };
  }

  function bloqueEvolucion(r) {
    const serie = (r.serie || []).filter((p) => num(p.valor) !== null);
    const bloque = el("div", { clase: "datos-bloque" },
      el("h4", { texto: serie.length === 1 ? `${r.codigo} en el único corte cargado` : `${r.codigo} en los ${serie.length} cortes` }),
      el("p", { clase: "sub", texto: `${r.kpi_nombre}. Meta ${r.meta}.` }));
    if (!serie.length) return { bloque, fuente: r.fuente };
    const W = 640, H = 230, m = { t: 14, r: 64, b: 30, l: 40 };
    const ancho = W - m.l - m.r, alto = H - m.t - m.b;
    const x = (i) => m.l + (serie.length === 1 ? ancho / 2 : (i * ancho) / (serie.length - 1));
    const y = (v) => m.t + ((100 - v) * alto) / 100;
    const meta = num(String(r.meta || "").replace(/[^\d.,]/g, "").replace(",", "."));
    const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", tabindex: 0,
      "aria-label": `${r.codigo}: de ${pct(serie[0].valor)} el ${fecha(serie[0].corte)} a ${pct(serie.at(-1).valor)} el ${fecha(serie.at(-1).corte)}. Usa las flechas para recorrer los cortes.` });
    const eje = sv("g", { class: "eje" });
    for (const t of [0, 25, 50, 75, 100]) {
      eje.append(sv("line", { class: "grilla", x1: m.l, x2: W - m.r, y1: y(t), y2: y(t) }),
        sv("text", { x: m.l - 8, y: y(t) + 4, "text-anchor": "end" }, `${t} %`));
    }
    const paso = serie.length > 8 ? Math.ceil(serie.length / 8) : 1;
    serie.forEach((p, i) => {
      if (i % paso === 0 || i === serie.length - 1) eje.append(sv("text", { x: x(i), y: H - 8, "text-anchor": "middle" }, corto(p.corte)));
    });
    svg.append(eje);
    if (meta !== null) {
      svg.append(sv("line", { class: "linea-meta", x1: m.l, x2: W - m.r, y1: y(meta), y2: y(meta) }),
        sv("text", { class: "etiqueta-meta", x: W - m.r + 6, y: y(meta) + 4 }, `Meta ${String(r.meta).replace(/\s*%$/, "")}\u00a0%`));
    }
    svg.append(sv("path", { class: "linea-serie", d: serie.map((p, i) => `${i ? "L" : "M"}${x(i)},${y(num(p.valor))}`).join("") }));
    const cruz = sv("line", { class: "cruz", y1: m.t, y2: H - m.b, visibility: "hidden" });
    svg.append(cruz);
    const puntos = serie.map((p, i) => sv("circle", { class: "punto", cx: x(i), cy: y(num(p.valor)), r: 4.5 }));
    svg.append(...puntos);
    const ultimo = serie.at(-1);
    const yUlt = y(num(ultimo.valor));
    const choca = meta !== null && Math.abs(yUlt - y(meta)) < 14;
    svg.append(sv("text", { class: "etiqueta-valor", x: x(serie.length - 1) + 9, y: yUlt + (choca ? (yUlt < y(meta) ? -6 : 14) : 4) }, pct(ultimo.valor)));

    const caja = el("div", { clase: "grafico" }, svg);
    let activo = -1;
    function activar(i) {
      activo = Math.max(0, Math.min(serie.length - 1, i));
      puntos.forEach((c, j) => c.classList.toggle("punto-activo", j === activo));
      cruz.setAttribute("x1", x(activo)); cruz.setAttribute("x2", x(activo)); cruz.setAttribute("visibility", "visible");
      const p = serie[activo];
      const b = svg.getBoundingClientRect(), esc = b.width / W;
      mostrarTooltip(b.left + x(activo) * esc, b.top + y(num(p.valor)) * esc, pct(p.valor),
        p.etiqueta_corte || fecha(p.corte), `${entero(p.numerador)} / ${entero(p.denominador)}`, p.estado_meta,
        p.region_minima ? `Región mínima: ${p.region_minima}` : null);
    }
    function desactivar() { cruz.setAttribute("visibility", "hidden"); puntos.forEach((c) => c.classList.remove("punto-activo")); ocultarTooltip(); }
    svg.addEventListener("pointermove", (e) => {
      const b = svg.getBoundingClientRect(), px = (e.clientX - b.left) * (W / b.width);
      let mejor = 0;
      serie.forEach((_, i) => { if (Math.abs(x(i) - px) < Math.abs(x(mejor) - px)) mejor = i; });
      activar(mejor);
    });
    svg.addEventListener("pointerleave", desactivar);
    svg.addEventListener("focus", () => activar(activo < 0 ? serie.length - 1 : activo));
    svg.addEventListener("blur", desactivar);
    svg.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight") { activar(activo + 1); e.preventDefault(); }
      if (e.key === "ArrowLeft") { activar(activo - 1); e.preventDefault(); }
    });
    bloque.append(caja, tablaVista(["Corte", "Valor", "Numerador", "Denominador", "Estado"],
      serie.map((p) => [p.etiqueta_corte || fecha(p.corte), pct(p.valor), entero(p.numerador), entero(p.denominador), p.estado_meta || ""])));
    return { bloque, fuente: r.fuente };
  }

  function barrasHorizontales(filas, { umbral = null, maximo = 100, formato, clase, tooltipDe, etiquetaAria }) {
    const cont = el("div", { clase: "barras", role: "list" });
    for (const f of filas) {
      const barra = el("div", { clase: "barra " + (clase ? clase(f) : "") });
      const pista = el("div", { clase: "pista" }, barra);
      if (umbral !== null) pista.style.setProperty("--umbral", `${(umbral / maximo) * 100}%`);
      else pista.classList.add("sin-umbral");
      const fila = el("div", { clase: "fila" + (umbral === null ? " secuencial" : ""), role: "listitem", tabindex: 0, "aria-label": etiquetaAria(f) },
        el("span", { clase: "fila-nombre", title: f.nombre }, f.icono ? icono(f.icono) : null, el("span", { clase: "recorte", texto: f.nombre })), pista, el("span", { clase: "fila-valor", texto: formato(f.valor) }));
      const ver = (e) => {
        const b = fila.getBoundingClientRect();
        const t = tooltipDe(f);
        mostrarTooltip(e && e.clientX ? e.clientX : b.left + b.width / 2, b.top, ...t);
      };
      fila.addEventListener("pointermove", ver);
      fila.addEventListener("focus", () => ver(null));
      fila.addEventListener("pointerleave", ocultarTooltip);
      fila.addEventListener("blur", ocultarTooltip);
      cont.append(fila);
      requestAnimationFrame(() => requestAnimationFrame(() => { barra.style.width = `${Math.max(0, Math.min(100, (f.valor / maximo) * 100))}%`; }));
    }
    return cont;
  }

  function bloqueRegiones(r) {
    const regiones = r.regiones || [];
    const bloque = el("div", { clase: "datos-bloque" });
    if (regiones.length === 1) {
      const g = regiones[0];
      const cumple = g.cumple_umbral_ind03 === "Sí";
      bloque.append(el("h4", { texto: `Región ${g.region}` }),
        el("div", { clase: "region-resumen" },
          el("div", { clase: "cifra" }, el("div", { clase: "valor", texto: pct(g.pct_cobertura_comunal) }),
            el("div", { clase: "rotulo" }, "Cobertura comunal ", estadoChip(cumple, "sobre el umbral", "bajo el umbral"))),
          el("div", { clase: "cifra" }, el("div", { clase: "valor", texto: `${entero(g.comunas_con_establecimiento)} de ${entero(g.comunas_total)}` }),
            el("div", { clase: "rotulo", texto: "comunas con al menos un establecimiento" })),
          el("div", { clase: "cifra" }, el("div", { clase: "valor", texto: entero(g.comunas_con_turno_vigente) }),
            el("div", { clase: "rotulo", texto: "comunas con turno vigente" })),
          el("div", { clase: "cifra alerta" }, el("div", { clase: "valor", texto: entero(g.comunas_con_oferta_sin_turno) }),
            el("div", { clase: "rotulo", texto: "comunas con oferta y sin turno vigente" })),
          el("div", { clase: "cifra" }, el("div", { clase: "valor", texto: entero(g.n_establecimientos) }),
            el("div", { clase: "rotulo", texto: `establecimientos (${pct(g.pct_del_total_nacional)} del país)` }))));
      return { bloque, corte: r.corte, fuente: r.fuente };
    }
    const umbral = num(regiones[0] && regiones[0].umbral_ind03) ?? 50;
    const bajo = regiones.filter((g) => num(g.pct_cobertura_comunal) < umbral).length;
    bloque.append(el("h4", { texto: "Cobertura comunal por región" }),
      el("p", { clase: "sub", texto: `${plural(bajo, "región queda", "regiones quedan")} bajo el umbral de ${umbral} % (meta de IND03). De norte a sur.` }),
      el("div", { clase: "leyenda" },
        el("span", {}, el("i", { clase: "muestra muestra-ok" }), `${umbral} % o más`),
        el("span", {}, el("i", { clase: "muestra muestra-no" }), `Menos de ${umbral} %`),
        el("span", {}, el("i", { clase: "muestra muestra-umbral" }), `Umbral de IND03 (${umbral} %)`)),
      barrasHorizontales(regiones.map((g) => ({ ...g, nombre: g.region, valor: num(g.pct_cobertura_comunal), icono: num(g.pct_cobertura_comunal) < umbral ? "no" : null })), {
        umbral, formato: pct,
        clase: (f) => (f.valor >= umbral ? "ok" : "no"),
        etiquetaAria: (f) => `${f.nombre}: ${pct(f.valor)}, ${f.valor >= umbral ? "sobre" : "bajo"} el umbral`,
        tooltipDe: (f) => [pct(f.valor), f.nombre, `${entero(f.comunas_con_establecimiento)} de ${entero(f.comunas_total)} comunas con establecimientos`,
          `${entero(f.comunas_con_oferta_sin_turno)} con oferta y sin turno vigente`],
      }),
      el("div", { clase: "escala", "aria-hidden": "true" }, el("span"), el("div", {}, el("span", { texto: "0 %" }), el("span", { texto: "50 %" }), el("span", { texto: "100 %" })), el("span")),
      tablaVista(["Región", "Cobertura", "Comunas con establecimiento", "Comunas", "Con oferta sin turno"],
        regiones.map((g) => [g.region, pct(g.pct_cobertura_comunal), entero(g.comunas_con_establecimiento), entero(g.comunas_total), entero(g.comunas_con_oferta_sin_turno)])));
    return { bloque, corte: r.corte, fuente: r.fuente };
  }

  const CONDICIONES = {
    todas: "comunas", sin_oferta: "comunas sin establecimientos", con_oferta_sin_turno: "comunas con oferta y sin turno vigente",
    turno_fecha_antigua: "comunas con turnos publicados con fecha antigua",
  };
  function bloqueComunas(r, parametros) {
    const lista = r.comunas || [];
    const total = num(r.total_comunas) ?? lista.length;
    const donde = parametros.region ? ` en ${parametros.region}` : parametros.comuna ? "" : " en el país";
    const bloque = el("div", { clase: "datos-bloque" }, el("h4", { texto: `${plural(total, "comuna", "comunas")}: ${CONDICIONES[r.condicion] || "comunas"}${donde}` }));
    const mostrar = lista.slice(0, 40);
    const conConteo = r.condicion !== "sin_oferta";
    bloque.append(el("ul", { clase: "chips" }, mostrar.map((c) => el("li", {}, c.comuna,
      conConteo ? el("span", { texto: entero(c.n_establecimientos), title: "establecimientos" }) : null))));
    if (total > mostrar.length) bloque.append(el("p", { clase: "mas", texto: `Se muestran ${mostrar.length} de ${fmt(total)}. El resto está en la consulta del bloque «Origen».` }));
    else if (conConteo && mostrar.length) bloque.append(el("p", { clase: "mas", texto: "El número junto a cada comuna es su cantidad de establecimientos." }));
    return { bloque, corte: r.corte, fuente: r.fuente };
  }

  function bloqueFicha(r) {
    const f = r.ficha || {};
    const filas = [["Fórmula", f.formula], ["Meta", f.meta], ["Usuario responsable", f.usuario_responsable],
      ["Decisión que apoya", f.decision], ["Fuente", f.fuente], ["Periodicidad", f.periodicidad]].filter(([, v]) => v);
    return {
      bloque: el("div", { clase: "datos-bloque" }, el("h4", { texto: `Ficha de ${f.codigo}: ${f.nombre || ""}` }),
        el("dl", { clase: "ficha" }, filas.map(([k, v]) => [el("dt", { texto: k }), el("dd", { texto: v })]))),
      fuente: r.fuente,
    };
  }

  function bloqueCarga(r) {
    const a = r.actualizacion || {};
    const ejec = (r.ultimas_ejecuciones || []).slice(0, 5);
    return {
      bloque: el("div", { clase: "datos-bloque" }, el("h4", { texto: "Estado de la carga" }),
        el("dl", { clase: "ficha" },
          el("dt", { texto: "Última carga del MINSAL" }), el("dd", { texto: fechaHora(a.ultima_carga_minsal_chile) }),
          el("dt", { texto: "Último cálculo de KPI" }), el("dd", { texto: fechaHora(a.ultimo_calculo_kpi_chile) }),
          el("dt", { texto: "Cortes disponibles" }), el("dd", { texto: entero(a.cortes_disponibles) })),
        ejec.length ? el("ul", { clase: "ejecuciones" }, ejec.map((e) => el("li", {},
          el("code", { texto: e.dag_id }), estadoChip(e.estado_final === "Éxito", "Éxito", e.estado_final || "Falló"),
          el("span", { texto: `inicio ${fechaHora(e.inicio_chile)}` })))) : null),
      fuente: r.fuente,
    };
  }

  function bloqueCortes(r) {
    const cortes = r.cortes || [];
    const maximo = Math.max(...cortes.map((c) => num(c.n_establecimientos) || 0), 1);
    return {
      bloque: el("div", { clase: "datos-bloque" }, el("h4", { texto: `${cortes.length} cortes disponibles` }),
        el("p", { clase: "sub", texto: "Establecimientos publicados en cada corte." }),
        barrasHorizontales(cortes.map((c) => ({ ...c, nombre: c.etiqueta_corte || fecha(c.corte), valor: num(c.n_establecimientos) || 0 })), {
          maximo, formato: entero,
          etiquetaAria: (f) => `${f.nombre}: ${entero(f.valor)} establecimientos`,
          tooltipDe: (f) => [entero(f.valor), f.nombre, f.tipo_dia, f.tiene_kpi ? "Con KPI calculados" : "Sin KPI"],
        })),
      fuente: r.fuente,
    };
  }

  const DIBUJOS = {
    consultar_kpi: bloqueKpi, evolucion_kpi: bloqueEvolucion, cobertura_regiones: bloqueRegiones,
    comunas: bloqueComunas, ficha_kpi: bloqueFicha, estado_carga: bloqueCarga, listar_cortes: bloqueCortes,
  };

  function seccionDatos(datos) {
    const bloques = [];
    const fuentes = new Set(), cortes = new Set();
    for (const d of datos || []) {
      const r = d.resultado || {};
      if (r.sin_datos || !DIBUJOS[d.herramienta]) continue;
      try {
        const b = DIBUJOS[d.herramienta](r, d.parametros || {});
        if (!b) continue;
        bloques.push(b.bloque);
        if (b.fuente) fuentes.add(String(b.fuente).split(" (")[0]);
        if (b.corte) cortes.add(fecha(b.corte));
      } catch (e) { console.error("No se pudo dibujar", d.herramienta, e); }
    }
    if (!bloques.length) return null;
    const detalle = [cortes.size ? `Corte ${[...cortes].join(" y ")}` : null, fuentes.size ? `Fuente: ${[...fuentes].join(", ")}` : null].filter(Boolean).join(". ");
    return el("section", { clase: "datos", "aria-label": "Datos de la base" },
      el("div", { clase: "datos-cabecera" }, el("h3", { texto: "Datos de la base" }),
        el("p", { texto: detalle ? `${detalle}. Dibujados por el programa con el resultado de la consulta.` : "Dibujados por el programa con el resultado de la consulta." })),
      bloques);
  }

  // ------------------------------------------------------------------------------------------------ origen
  function seccionOrigen(origen, resumen) {
    const vistas = [...new Set(origen.flatMap((o) => o.vistas || []))];
    const n = origen.reduce((a, o) => a + (o.consultas || []).length, 0);
    const titulo = origen.length
      ? [el("strong", { texto: "Origen" }), `: ${plural(n, "consulta SQL", "consultas SQL")} sobre ${vistas.join(", ") || "bi"}`]
      : [el("strong", { texto: "Origen" }), ": el modelo no consultó la base; la respuesta no contiene datos"];
    const cuerpo = el("div", { clase: "origen-cuerpo" },
      el("p", { clase: "origen-aclaracion", texto: "Este bloque lo escribe el programa con lo que realmente ejecutó; el modelo no lo redacta." }));
    for (const o of origen) {
      cuerpo.append(el("div", { clase: "consulta-herramienta" },
        el("code", { texto: o.herramienta }),
        el("span", { texto: parametrosLegibles(o.parametros) || "sin parámetros" }),
        (o.vistas || []).length ? el("span", { clase: "vistas", texto: o.vistas.join(", ") }) : null));
      if (o.error) cuerpo.append(el("p", { clase: "consulta-error", texto: `Error devuelto al modelo: ${o.error}` }));
      for (const c of o.consultas || []) {
        const boton = el("button", { type: "button", clase: "copiar", texto: "Copiar SQL" });
        boton.addEventListener("click", async () => {
          try { await navigator.clipboard.writeText(c.sql); boton.textContent = "SQL copiado"; }
          catch { boton.textContent = "Selecciona y copia"; }
          setTimeout(() => { boton.textContent = "Copiar SQL"; }, 1800);
        });
        cuerpo.append(el("pre", { clase: "sql", texto: c.sql }),
          el("div", { clase: "sql-pie" }, el("span", { texto: plural(c.filas, "fila", "filas") }), boton));
      }
    }
    if (resumen) {
      const espera = resumen.espera_cuota ? ` Incluye ${resumen.espera_cuota} s de espera por el límite por minuto.` : "";
      cuerpo.append(el("p", { clase: "origen-resumen", texto:
        `Modelo ${resumen.modelo}, capa gratuita de Gemini. ${plural(resumen.llamadas, "llamada", "llamadas")} a la API, ` +
        `${fmt(resumen.tokens_entrada)} tokens de entrada y ${fmt(resumen.tokens_salida)} de salida, ${fmt(resumen.segundos, 1)} s.${espera}` }));
    }
    return el("details", { clase: "origen" }, el("summary", {}, el("span", {}, titulo)), cuerpo);
  }

  // ------------------------------------------------------------------------------------------------ conversación
  let sesion = sessionStorage.getItem("sesion");
  if (!sesion) { sesion = crypto.randomUUID(); sessionStorage.setItem("sesion", sesion); }
  const conversacion = $("conversacion"), desplazable = $("desplazable");
  const campo = $("pregunta"), enviar = $("enviar"), bienvenida = $("bienvenida");
  let ocupado = false;

  const bajar = (nodo) => requestAnimationFrame(() => nodo.scrollIntoView({ block: "start", behavior: "smooth" }));

  function aviso(texto) {
    return el("div", { clase: "aviso", role: "alert" }, icono("alerta"), el("div", { texto }));
  }

  function nuevoPaso(lista, texto, codigo) {
    lista.querySelectorAll("li:not(.hecho)").forEach((li) => li.classList.add("hecho"));
    lista.append(el("li", {}, el("span", { clase: "marcador", "aria-hidden": "true" }), el("span", {}, texto, codigo ? [" ", el("code", { texto: codigo })] : null)));
  }

  function fijarOcupado(v) {
    ocupado = v;
    enviar.disabled = v; campo.disabled = v;
    document.querySelectorAll(".sugeridas button, .inicio-rapido button, .lista-kpi button").forEach((b) => { b.disabled = v; });
    enviar.textContent = v ? "Respondiendo…" : "Preguntar";
    if (!v) campo.focus();
  }

  async function preguntar(texto) {
    texto = texto.trim();
    if (!texto || ocupado) return;
    bienvenida.hidden = true;
    fijarOcupado(true);
    const pregunta = el("div", { clase: "pregunta-usuario", texto });
    const turno = el("article", { clase: "turno", "aria-live": "polite" });
    const pasos = el("ol", { clase: "pasos" });
    turno.append(pasos);
    conversacion.append(pregunta, turno);
    nuevoPaso(pasos, "Interpretando la pregunta");
    bajar(pregunta);
    campo.value = ""; ajustarAltura();

    let final = null;
    try {
      const resp = await fetch("/api/preguntar", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Token": TOKEN },
        body: JSON.stringify({ sesion, pregunta: texto }),
      });
      if (!resp.ok) {
        const j = await resp.json().catch(() => ({}));
        throw new Error(j.error || `El servidor respondió ${resp.status}.`);
      }
      const lector = resp.body.getReader(), dec = new TextDecoder();
      let buf = "";
      for (;;) {
        const { value, done } = await lector.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let i;
        while ((i = buf.indexOf("\n")) >= 0) {
          const linea = buf.slice(0, i); buf = buf.slice(i + 1);
          if (!linea.trim()) continue;
          const ev = JSON.parse(linea);
          if (ev.tipo === "consulta") nuevoPaso(pasos, `Consultando ${NOMBRES[ev.herramienta] || ev.herramienta}${parametrosLegibles(ev.parametros) ? " (" + parametrosLegibles(ev.parametros) + ")" : ""}`, ev.herramienta);
          else if (ev.tipo === "espera") nuevoPaso(pasos, `Límite por minuto de la capa gratuita: esperando ${ev.segundos} s`);
          else if (ev.tipo === "respuesta") final = ev;
        }
      }
      if (!final) throw new Error("La conexión con el servidor local se cortó antes de la respuesta.");
    } catch (e) {
      pasos.remove();
      const msg = e instanceof TypeError
        ? "No se pudo conectar con el servidor local. Revisa que la ventana de PowerShell con chat_web.py siga abierta."
        : e.message;
      turno.append(aviso(msg));
      fijarOcupado(false);
      return;
    }
    pasos.remove();
    if (final.error) {
      turno.append(aviso(final.error));
    } else {
      turno.append(el("div", { clase: "autor", texto: `Respuesta de ${final.resumen.modelo}` }), textoModelo(final.texto));
    }
    const datos = seccionDatos(final.datos);
    if (datos) turno.append(datos);
    if (final.origen.length || !final.error) turno.append(seccionOrigen(final.origen, final.resumen));
    fijarOcupado(false);
  }

  // ------------------------------------------------------------------------------------------------ panel y arranque
  function botonPregunta(texto, contenido) {
    return el("button", { type: "button", onclick: () => preguntar(texto) }, contenido || texto);
  }

  async function cargarEstado() {
    const nota = $("nota-kpi");
    try {
      const r = await fetch("/api/estado", { headers: { "X-Token": TOKEN } });
      const e = await r.json();
      if (!r.ok) throw new Error(e.error || `Error ${r.status}`);
      const ctx = $("contexto");
      const par = (dt, dd, clase) => el("div", { clase }, el("dt", { texto: dt }), el("dd", { texto: dd }));
      ctx.replaceChildren(
        e.demo ? par("Base", "Demostración (aislada)", "demo") : par("Base", "Producción"),
        par("Usuario", `${e.usuario}, ${e.solo_lectura ? "solo lectura" : "lectura y escritura"}`),
        par("Último corte", e.ultimo_corte ? fecha(e.ultimo_corte) : "sin datos"),
        par("Modelo", e.modelo));
      ctx.title = `Base ${e.base}`;
      if (e.ultimo_corte) $("titulo-kpi").textContent = `Indicadores al ${fecha(e.ultimo_corte)}`;
      nota.textContent = e.kpi.length ? "Leídos de bi.v_kpi_valor al abrir la página. Haz clic para preguntar por uno."
        : "Las vistas bi están vacías: hay que ejecutar el ETL y recargar la página.";
      $("lista-kpi").replaceChildren(...e.kpi.map((k) => {
        const cumple = k.estado_meta === "Cumple";
        return el("li", {}, botonPregunta(`¿Cuánto vale ${k.codigo} en el último corte y cumple la meta?`, [
          el("span", { clase: "codigo", texto: k.codigo }),
          el("span", { clase: "nombre", texto: k.kpi_nombre }),
          el("span", { clase: "valor" }, pct(k.valor), el("span", { clase: "estado-mini " + (cumple ? "ok" : "no") }, icono(cumple ? "ok" : "no"), cumple ? " Cumple" : " No cumple")),
        ]));
      }));
      $("sugeridas").replaceChildren(...e.ejemplos.map((t) => el("li", {}, botonPregunta(t))));
      $("inicio-rapido").replaceChildren(...e.ejemplos.slice(0, 3).map((t, i) => botonPregunta(t, [el("span", { clase: "n", texto: String(i + 1) }), el("span", { texto: t })])));
    } catch (err) {
      nota.textContent = "";
      $("lista-kpi").replaceChildren(el("li", {}, aviso(err.message)));
    }
  }

  function ajustarAltura() {
    campo.style.height = "auto";
    campo.style.height = Math.min(campo.scrollHeight + 2, 160) + "px";
  }

  $("formulario").addEventListener("submit", (e) => { e.preventDefault(); preguntar(campo.value); });
  campo.addEventListener("input", ajustarAltura);
  campo.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); preguntar(campo.value); }
  });
  $("nueva").addEventListener("click", async () => {
    if (ocupado) return;
    await fetch("/api/nueva", { method: "POST", headers: { "Content-Type": "application/json", "X-Token": TOKEN }, body: JSON.stringify({ sesion }) }).catch(() => {});
    conversacion.replaceChildren(bienvenida);
    bienvenida.hidden = false;
    desplazable.scrollTop = 0;
    campo.focus();
  });

  cargarEstado();
  campo.focus();
})();
