# App Qlik Sense "Farmacias Chile DAR" (Evaluación 3, INF-522)

La app se **construye por script**, con la Engine API de Qlik Sense Desktop. Así es reproducible: el script de carga, las medidas y
las hojas están versionados como texto y no dependen de clics manuales.

| Archivo | Contenido |
|---|---|
| `qlik/carga_farmacias.qvs` | Script de carga: conexión `farmacias_bi`; arma un modelo de 11 tablas (10 de datos y la tabla puente `Enlace`). No contiene credenciales |
| `qlik/Farmacias Chile DAR.qvf` | Copia de la app construida, con los 5 cortes cargados (05-12-2026). Para abrirla, copiarla a `Documentos\Qlik\Sense\Apps` y crear la conexión `farmacias_bi` (`README_CONEXION_BI.md`). No contiene credenciales (`evidencia/fase5_secretos.txt`) |
| `scripts/qlik_app_definicion.py` | Definición de las medidas maestras, la paleta, las 4 hojas y sus 52 objetos |
| `scripts/construir_app_qlik.py` | Aplica todo a la app, recarga, guarda y verifica |
| `scripts/qlik_engine.py` | Cliente WebSocket/JSON-RPC mínimo, solo con la biblioteca estándar de Python |
| `qlik/propiedades_base.json` | Propiedades por defecto de cada tipo de objeto nativo (las genera `scripts/extraer_propiedades_base.js` desde Qlik Sense Desktop) |
| `scripts/capturar_hojas.py` | Capturas de las 4 hojas en un navegador sin ventana (Playwright + Chrome) |
| `scripts/probar_interaccion_qlik.py` | Prueba en el navegador: navegación, filtro, «Limpiar filtros» y descarga a Excel |
| `evidencia/fase3_construir_app.txt` · `evidencia/fase3_interaccion.txt` | Salida de la última construcción completa y de la prueba de interacción |

## Cómo reconstruirla

Requisitos:
1. PostgreSQL encendido y capa BI preparada (`README_CONEXION_BI.md` §2).
2. Qlik Sense Desktop abierto, con la sesión iniciada.
3. La app `Farmacias Chile DAR`, creada con la conexión `farmacias_bi` (`README_CONEXION_BI.md` §3).

```powershell
.\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\construir_app_qlik.py                 # todo
.\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\construir_app_qlik.py --etapas carga   # solo recargar
.\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\construir_app_qlik.py --app "<ruta>\Farmacias Chile DAR.qvf"
```

> **Si Documentos está en OneDrive:** el script busca por defecto en `%USERPROFILE%\Documents\Qlik\Sense\Apps\Farmacias Chile DAR.qvf`.
> Verifica la ruta real en PowerShell con `Join-Path ([Environment]::GetFolderPath('MyDocuments')) "Qlik\Sense\Apps\Farmacias Chile DAR.qvf"`
> y pásala con `--app`, o edita `APP_POR_DEFECTO` en `entregables/evaluacion_3/scripts/construir_app_qlik.py` (línea 39).

Etapas y comportamiento:
- **Etapas:** (1) **carga**, (2) **maestros** (medidas maestras) y (3) **hojas**.
- **Guardado:** la app se guarda (`DoSave`) **después de cada etapa**, porque el motor descarta lo que no se guardó al cerrar la sesión.
- **Reconstrucción:** reconstruir es seguro. Cada hoja `e3-hoja-*`, objeto y medida `e3-m-*` se **actualiza en su lugar**
  (`SetProperties`) o se crea si falta. Los objetos que ya no están en la definición se eliminan. Una hoja ajena se elimina solo si
  está vacía, como la que Qlik crea con una app nueva.
- **App abierta:** no se borra y recrea porque, con la app abierta en Qlik Sense Desktop, el motor no libera el id de un objeto
  borrado y le asigna uno aleatorio. Si aun así ocurre, el script se detiene sin guardar. Después de reconstruir, vuelve al centro
  de control y abre la app de nuevo para ver los cambios.
- **Recarga normal:** para actualizar los datos basta con el botón *Cargar datos* de Qlik o con `--etapas carga`.
- **Propiedades por defecto:** un objeto creado por la Engine API solo tiene lo que se le envía; sin las propiedades por defecto de
  su tipo (ejes, cuadrícula, versión...) calcula pero **no se dibuja**. El script combina `qlik/propiedades_base.json` con las
  propiedades propias. Si se actualiza Qlik Sense Desktop, se regeneran con
  `node entregables/evaluacion_3/scripts/extraer_propiedades_base.js`.

Capturas y prueba de interacción (Python del sistema con `playwright`; usan una sesión propia de Qlik, sin tocar la del usuario):

```powershell
python entregables\evaluacion_3\scripts\capturar_hojas.py --salida entregables\evaluacion_3\evidencia\capturas --espera 10
python entregables\evaluacion_3\scripts\probar_interaccion_qlik.py --salida entregables\evaluacion_3\evidencia\interaccion
```

## Modelo de datos (sin claves sintéticas ni referencias circulares)

```text
 Ficha_Detalle ─┐
 KPI_Ficha ─────┴─ %codigo ── KPI_Valor ── %fecha_id ── Corte
                                                   │
                                                %fecha_id
                                                   │
 Territorio ── %cut_com ── Enlace ── %fecha_region ── Region_Corte
                             │
                       %fecha_comuna
                      ┌──────┴───────┐
               Comuna_Corte    Establecimiento_Corte

 Tablas independientes (no responden a filtros): Ejecucion_ETL, Actualizacion
```

- Los campos `%…` son claves técnicas y se ocultan con `HidePrefix`.
- `Región` es un valor dual (nombre corto + orden norte-sur). `Corte` es dual (etiqueta + `fecha_id`): los dos se ordenan bien en
  filtros y gráficos.
- **Corte mostrado** = el corte más reciente de la selección (`Max(%fecha_id)`). Sin selección es el último cargado.

## Contenido

| Hoja | Objetos |
|---|---|
| **Dashboard** | 5 tarjetas KPI con valor, estado, meta, brecha y variación respecto del corte anterior; IND03 indica la peor región. Cobertura comunal por región con el umbral de IND03. Evolución de los KPI por corte |
| **Analysis** | Barra de 9 filtros (+ Corte en el encabezado). Situación de las comunas por región (con turno / sin turno / sin establecimientos). Cobertura región × corte. Concentración (Pareto). Establecimientos vs turnos por comuna. Tramos de establecimientos por corte. Comunas sin oferta y en cuántos cortes se repite |
| **Reporting** | Barra de 9 filtros (+ Corte). Cálculo de los KPI (numerador, denominador, meta, brecha). Detalle por establecimiento (19 columnas). Detalle por comuna. Calidad de los datos. Frescura. Ejecuciones del ETL. Todas las tablas se exportan con *clic derecho → Descargar como… → Datos* |
| **Fichas de KPI** | Lista de indicadores. Ficha de 16 campos en formato vertical. Valores por corte |

Todas las hojas comparten el mismo **encabezado**:
- nombre de la solución y frescura de los datos: corte mostrado, hora de la foto de turnos, hora de la recarga y n.º de cortes;
- pestañas Dashboard → Analysis → Reporting → Fichas;
- *Limpiar filtros*;
- filtro **Corte**.

## Reglas de cálculo

- **Los KPI no se recalculan en Qlik:** las tarjetas leen `[KPI valor]`, que viene de `mart.indicador_valor`, y lo muestran como
  porcentaje con formato propio (`valor/100`, `0,00 %`).
- **Color de las tarjetas:** el verde o rojo sale de `cumple_meta` de PostgreSQL. El límite del segmento de color es una expresión:
  `If(cumple = 1, -1, 2)`. Como el valor está entre 0 y 1, queda sobre −1 (verde) o bajo 2 (rojo), y Qlik no vuelve a comparar
  valor y meta.
- **Por qué no se usa un dual:** el objeto KPI muestra el *texto* del motor solo cuando la medida tiene formato numérico propio. Con
  un dual sin formato muestra el número; por eso una versión anterior mostraba 0 o 1 en lugar del porcentaje.
- **Lo que sí calcula Qlik** se valida contra SQL en cada construcción:
  - la cobertura por región, contra `mart.establecimientos_region.pct_cobertura_comunal`;
  - el % acumulado de la curva de concentración en la comuna 35, que debe ser igual a IND02;
  - el número de filas de cada tabla.
- **Detalle técnico:** con funciones entre filas (`Above()`), Qlik desactiva el orden por valor de medida. Por eso la curva de
  concentración ordena la **dimensión** por expresión.

## Estado

- Rediseño visual revisado con capturas reales (`evidencia/capturas/`).
- La descarga real a Excel se probó y quedó como evidencia: `evidencia/interaccion/calculo_kpi_descargado.xlsx`, 25 filas = 5 KPI
  × 5 cortes.
- Demostración: `GUIA_DEMOSTRACION.md`.
