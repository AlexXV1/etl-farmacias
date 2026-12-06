# Rediseño visual de la app Qlik "Farmacias Chile DAR" (Evaluación 3, INF-522)

Revisión hecha el 2026-12-05 según `Prompt_Visual.txt`. El objetivo era una presentación profesional, limpia y coherente entre las
vistas. **No se cambió** lo siguiente:
- las fórmulas de los KPI;
- las vistas SQL del esquema `bi`, las tablas de PostgreSQL, el ETL, los DAG ni la arquitectura.

Todo el cambio está en la definición de la app (`scripts/qlik_app_definicion.py`). Se aplica con `scripts/construir_app_qlik.py`,
que al final vuelve a comprobar que Qlik coincide con SQL (`evidencia/fase3_construir_app.txt`: **Resultado: TODO OK**).

## 1. Resumen de mejoras

| Antes (capturas en `evidencia/capturas/antes/`) | Después (`evidencia/capturas/`) |
|---|---|
| Los gráficos y tablas creados por script **no se dibujaban** (recuadros vacíos): les faltaban las propiedades por defecto de cada objeto | Todos los gráficos y tablas se dibujan. El script combina las propiedades por defecto de Qlik (`qlik/propiedades_base.json`) con las propias |
| Botón «Limpiar filtros» invisible (el borde tapaba la etiqueta) | Pestañas y botón con borde fino, esquinas redondeadas y texto legible |
| Títulos de hoja genéricos ("Dashboard") en gris | Cada hoja tiene **título con la pregunta que responde** y franja azul marino de la marca |
| Tarjeta "Datos del corte" ocupando el lugar de un KPI, con texto diminuto | Encabezado común: nombre de la solución, corte mostrado, hora de la foto de turnos, hora de la recarga y n.º de cortes |
| Tarjetas KPI con títulos cortados ("Cobertura mínima regio…") y texto azul sin significado | 5 tarjetas del mismo ancho. Cada una tiene nombre completo, descripción, valor, estado, meta, brecha y variación. Rojo/verde solo indican si cumple la meta |
| Columnas de texto alineadas a la derecha (los campos duales parecían números) | Texto a la izquierda y números a la derecha en tablas y filtros |
| Tablas que mostraban filas vacías de comunas sin establecimientos | La tabla de establecimientos solo muestra establecimientos; las comunas sin oferta están en «Detalle por comuna» |

## 2. Paleta de colores

| Uso | Color | Dónde |
|---|---|---|
| Marca (primario) | `#1F3A5F` azul marino | Franja del título de hoja, pestaña activa, título del encabezado |
| Marca (secundario) | `#3E6A9E` azul | Degradado de la franja, barras neutras (Pareto) y puntos "con turno" |
| Fondo suave de marca | `#E6EDF5` | Reservado para resaltes |
| **Cumple / sobre el umbral / con turno** | `#2E7D32` verde | Tarjetas que cumplen la meta, regiones sobre el 50 %, comunas con turno vigente |
| **No cumple / bajo el umbral** | `#C62828` rojo | Tarjetas que no cumplen, regiones bajo el 50 % |
| **Alerta: oferta sin turno** | `#EF6C00` naranjo | Comunas con farmacias y ningún turno vigente (gráfico apilado y dispersión) |
| **Sin datos publicados** | `#9AA5B1` gris | Comunas sin establecimientos publicados |
| Fondos de celda | `#DCEFDD` / `#F9DADA` | Tabla región × corte: verde suave ≥ 50 %, rojo suave < 50 % |
| Texto | `#1F2933` / `#52606D` / `#7B8794` | Título, subtítulo, nota al pie (cursiva) |
| Bordes | `#CBD2D9` | Pestañas y botón |

Reglas de color:
- El color tiene **un solo significado** en toda la app: verde = cumple o está sobre el umbral; rojo = no cumple o está bajo el
  umbral; naranjo = alerta de turnos; gris = sin datos.
- Ningún estado depende solo del color: la tarjeta dice «Cumple / No cumple» y la tabla muestra el porcentaje.
- **Excepción:** en «¿Cómo evolucionan los KPI entre cortes?» el color identifica al **indicador**, no su cumplimiento. El subtítulo
  lo advierte.
- **Tipografía:** la del tema de Qlik, en tres tamaños fijos en todos los objetos (título 15 px en negrita, subtítulo 12 px, nota
  11 px en cursiva).

## 3. Distribución y su justificación

Todas las hojas comparten la misma estructura de arriba hacia abajo. La pantalla de referencia es de 1920 × 1080 y la cuadrícula
tiene 60 columnas × 30 filas por pantalla.

1. **Franja de título de Qlik.** Muestra la pregunta que responde la hoja.
2. **Encabezado común** (3 filas):
   - nombre de la solución y frescura de los datos (a la izquierda);
   - pestañas Dashboard / Analysis / Reporting / Fichas de KPI;
   - «Limpiar filtros»;
   - filtro **Corte**, que está en todas las hojas.
   
   Así se sabe siempre **qué corte se mira y de cuándo son los datos**.
3. **Barra de filtros** (solo en Analysis y Reporting): Región, Provincia, Comuna, Situación de la comuna, Tramo, Tipo de
   establecimiento, Estado del turno, Día de la semana y Tipo de día. Con Corte suman los **10 filtros** de antes; no se eliminó
   ninguno.
4. **Contenido**, ordenado de lo general a lo particular. Cada objeto lleva:
   - un **título en forma de pregunta**;
   - un subtítulo que explica la codificación (qué significa cada color);
   - una nota al pie con la fuente y, cuando aplica, la equivalencia SQL o cómo exportar.

Criterios aplicados:
- **Dashboard en una sola pantalla**, sin desplazamiento: es la vista ejecutiva.
- **Analysis y Reporting son hojas extendidas** (2 pantallas). Ponen arriba lo que más se consulta: brechas por región en Analysis
  y el cálculo de los KPI en Reporting.
- **Pares lado a lado con la misma altura**, para que los bordes queden alineados.

## 4. Cambios por vista

### Dashboard (`evidencia/capturas/1_dashboard.png`)

- **Tarjetas KPI:**
  - 5 tarjetas iguales de 12 columnas;
  - cada una muestra el título con el código y nombre, la descripción, el valor del corte con formato `0,00 %`, el estado
    («Cumple / No cumple») y la meta («Meta ≥ 90 %»);
  - nota al pie: brecha en pp y variación respecto del corte anterior; en IND03, además, la peor región;
  - el valor sale de `mart.indicador_valor` y el color de `cumple_meta` (no se recalcula en Qlik).
- **«¿Qué regiones quedan bajo el umbral de cobertura?»:**
  - barras horizontales ordenadas de menor a mayor, con etiquetas de valor;
  - línea de referencia punteada «Umbral IND03 (50 %)»;
  - rojo bajo el umbral y verde sobre él.
- **«¿Cómo evolucionan los KPI entre cortes?»:**
  - líneas por indicador con leyenda a la derecha y eje fijo de 0 a 100 %, para no exagerar diferencias;
  - la nota advierte que los cortes no son consecutivos.

### Analysis (`2_analysis.png`, `2_analysis_parte2.png`)

- **Situación de las comunas por región:** barras apiladas (verde con turno, naranjo sin turno, gris sin establecimientos) con el
  total al final. Antes no se dibujaba: necesitaba el modo de datos "K".
- **Cobertura región × corte:**
  - tabla dinámica con fondo verde o rojo suave según el umbral;
  - **al filtrar una región muestra solo esa región**; antes dejaba 15 filas vacías con «-».
- **Concentración (Pareto):** barras azules y línea de % acumulado en un segundo eje. El subtítulo ahora dice explícitamente que el
  68,67 % es el **IND02 nacional** y que las barras respetan los filtros. Antes mezclaba un n.º de comunas filtrado con el valor
  nacional.
- **Tramos de establecimientos:**
  - antes eran barras agrupadas por tramo (25 barras); ahora es **una barra apilada por corte** con las 345 comunas repartidas por
    tramo;
  - se lee de un vistazo cómo cambia la distribución entre cortes.
- **Dispersión establecimientos vs turnos:** ejes desde 0, sin leyenda redundante (el subtítulo explica naranjo y azul) y etiquetas
  de las comunas extremas.
- **Comunas sin establecimientos:**
  - tabla nativa ordenada por recurrencia;
  - se quitó la fila de totales, porque sumar «cortes sin establecimientos» de distintas comunas no tiene sentido.

### Reporting (`3_reporting.png`, `3_reporting_parte2.png`)

- **Las 6 tablas** pasaron a la tabla nativa moderna (`sn-table`): encabezados con búsqueda y menú, filas cebra y exportación.
- **Cálculo de los KPI:**
  - la columna Indicador es más ancha (nombre completo en una línea);
  - la tabla es 2 filas más alta, para que se vea el corte completo (5 KPI).
- **Establecimientos:** sin filas de comunas sin establecimientos.
- **Comuna y calidad:** «Detalle por comuna» es más ancho (40 columnas), así la columna Situación ya no queda cortada; «Calidad» usa
  las 20 restantes.
- **Notas al pie:** cada tabla indica cómo exportar (*clic derecho → Descargar como… → Datos*) y su vista de origen.

### Fichas de KPI (`4_fichas.png`)

- Lista de indicadores a la izquierda.
- Ficha en formato vertical (Indicador · Campo · Contenido) con anchos 16/16/68 %.
- Valores por corte con meta y estado.
- Textos alineados a la izquierda.

## 5. Validación

| Revisión pedida | Cómo se comprobó | Resultado |
|---|---|---|
| Alineación y distribución | Capturas reales a 1920 × 1080 (`scripts/capturar_hojas.py`), revisadas una por una | Bordes alineados, alturas iguales en cada par |
| Textos cortados | Mismas capturas | Corregidos los títulos de tarjetas, la columna Situación y la columna Indicador. Quedan con «…» algunos textos largos dentro de celdas (ver §6) |
| Valores legibles | Mismas capturas | Etiquetas de valor en barras; formato `0,0 %` / `0,00 %` uniforme |
| Filtros funcionan | `scripts/probar_interaccion_qlik.py`: elige Región = Maule y comprueba que la tabla región × corte muestra solo Maule | OK (`evidencia/fase3_interaccion.txt`, `evidencia/interaccion/filtro_region_maule.png`) |
| Navegación | La misma prueba pulsa las 4 pestañas y verifica el título de cada hoja | OK |
| Limpiar filtros | La misma prueba | OK: sin selecciones y vuelven las 16 regiones |
| Mismos datos | `construir_app_qlik.py`: tarjetas = SQL, 16 barras regionales = `mart.establecimientos_region`, Pareto en la comuna 35 = IND02, filas por tabla = SQL | TODO OK |
| Exportación | La prueba descarga «Cálculo de los KPI» a Excel desde el menú | OK: 25 filas (5 KPI × 5 cortes) y 12 columnas (`evidencia/interaccion/calculo_kpi_descargado.xlsx`) |
| Consistencia | Mismo encabezado, paleta, tipografía y notas en las 4 hojas | OK |

## 6. Lo que no se pudo corregir por limitaciones de Qlik Sense

- **La barra superior de Qlik** (Activos, Hojas, Marcadores, «Editar hoja») y la **franja de título de la hoja** no se pueden
  ocultar desde la app. Solo se pueden quitar desde las opciones del cliente o en un *mashup*. Se aprovechó la franja de título
  para la pregunta de cada hoja, con los colores de marca.
- **Tarjeta KPI:**
  - el objeto KPI coloca la segunda medida (estado y meta) **al lado** del valor, no debajo; se separaron con un espacio largo;
  - no admite un tercer dato, por eso la brecha y la variación van en la nota al pie;
  - muestra el texto del motor solo si la medida tiene formato numérico propio. Por eso el valor es `valor/100` con formato
    `0,00 %`, y el color usa un límite calculado a partir de `cumple_meta` de SQL.
- **Objetos creados por la Engine API:** sin las propiedades por defecto de cada tipo (versión, ejes, cuadrícula, tooltip…), el
  objeto calcula pero no se dibuja. Las propiedades se extraen de los componentes instalados con Qlik Sense Desktop
  (`scripts/extraer_propiedades_base.js`).
- **La tabla dinámica** lista todos los valores de la dimensión aunque estén excluidos por un filtro. Se resolvió con una dimensión
  `Aggr()`, que mantiene las regiones con 0 %.
- **Celdas largas:** las celdas de texto muy largas (direcciones, `run_id` de Airflow) se cortan en 2–3 líneas con «…». El valor
  completo sigue disponible en la exportación a Excel y en *Copiar valor de celda*.
- **Sin mapa:** las preguntas de la app son de **cobertura comunal**. Para un mapa de comunas faltan los polígonos comunales, que la
  E2 no carga. Un mapa de puntos sería posible con la latitud y longitud de los establecimientos, pero:
  - no muestra cobertura;
  - el mapa base de Qlik depende de un servicio externo;
  - las coordenadas no válidas o vacías (columna «Estado de la coordenada» en Reporting) quedarían fuera.
  
  Por eso se priorizaron barras y tablas.
- **Navegación por pestañas:** los botones no cambian la URL del navegador (Qlik cambia de hoja dentro de la misma página). Para
  enlazar una hoja directamente hay que usar la URL `…/sheet/<id>`.

## 7. Archivos

| Archivo | Cambio |
|---|---|
| `scripts/qlik_app_definicion.py` | Paleta, estilos, encabezado común, barra de filtros, tarjetas, tipos y tamaños de los 52 objetos |
| `scripts/construir_app_qlik.py` | Combina propiedades por defecto, actualiza en su lugar y verifica también el encabezado de cada hoja |
| `scripts/extraer_propiedades_base.js` · `qlik/propiedades_base.json` | Nuevos: propiedades por defecto de los 10 tipos de objeto |
| `scripts/capturar_hojas.py` | Nuevo: capturas de las 4 hojas (incluye la parte desplazada) en una sesión propia |
| `scripts/probar_interaccion_qlik.py` | Nuevo: prueba de navegación, filtro, limpiar y descarga |
| `evidencia/capturas/`, `evidencia/capturas/antes/`, `evidencia/interaccion/`, `evidencia/fase3_*.txt` | Evidencia |

**Para ver el diseño nuevo en Qlik Sense Desktop:** vuelve al centro de control y abre la app de nuevo, sin pulsar «Guardar» en una
sesión que estuviera abierta desde antes de la reconstrucción. Esa sesión guarda en memoria la versión anterior.
