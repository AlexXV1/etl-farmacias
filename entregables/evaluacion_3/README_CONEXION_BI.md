# Conexión de Qlik Sense a PostgreSQL (Evaluación 3, INF-522)

Cómo preparar la capa BI en PostgreSQL y conectar Qlik Sense con un usuario **de solo lectura**. No contiene credenciales:
la contraseña la genera un script, queda en un archivo local que no se versiona y nunca se imprime.

```text
PostgreSQL 16 (Docker, E2)          esquema bi (10 vistas, E3)        Qlik Sense Desktop
raw · staging · dw · mart · audit ─► bi.v_kpi_valor, bi.v_corte… ─► conexión "farmacias_bi"
       (el rol bi_lector NO ve)          (bi_lector: solo SELECT)      127.0.0.1:5433 · bi_lector
```

## 1. Requisitos

| Requisito | Versión verificada | Cómo comprobarlo |
|---|---|---|
| Proyecto de la E2 con PostgreSQL encendido | PostgreSQL 16.15 (imagen `postgres:16`) | `docker compose ps` → `postgres` *healthy* |
| `.env` de la E2 en la raíz del proyecto | — | Existe `.env` (lo crea `scripts\generar_env.py`) |
| Entorno Python de la E2 | Python 3.13 + psycopg 3.3.5 (`.venv`) | `.\.venv\Scripts\python.exe --version` |
| Qlik Sense Desktop, autenticado con una cuenta Qlik | November 2026 Patch 1 (15.25.6) | Al abrir, muestra el *hub*. La autenticación dura 30 días |

## 2. Preparar la capa BI (una vez; se puede repetir)

Desde la raíz del proyecto:

```powershell
.\.venv\Scripts\python.exe entregables\evaluacion_3\scripts\preparar_bi.py
```

Qué hace (todo idempotente):

1. **Crea `entregables/evaluacion_3/.env`** desde `.env.example`, con una contraseña aleatoria para `bi_lector`. Si ya existe, lo deja
   igual. Este archivo está en `.gitignore`.
2. **Como superusuario** (`POSTGRES_USER` del `.env` de la E2) crea o actualiza el rol `bi_lector`:
   `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 5`; transacciones de solo lectura por
   defecto, `statement_timeout = 120s` y `search_path = bi`. La contraseña se cifra con SCRAM-SHA-256 **en el equipo**, antes de
   enviarla: el servidor nunca recibe el texto plano.
3. **Como dueño de la base** (el rol de aplicación de la E2) aplica, en una sola transacción:
   - `sql/01_esquema_bi.sql`: esquema `bi`;
   - `sql/02_vistas_bi.sql`: las 10 vistas (ver `DISENO_BI.md` §11);
   - `sql/03_permisos_bi.sql`: `CONNECT` en la base, `USAGE` en `bi`, `SELECT` en sus vistas y privilegios por defecto para las
     vistas futuras.
4. **Verifica** y termina con código 0 solo si todo está bien. Con `--solo-verificar` hace solo este paso, sin crear ni modificar nada.

No modifica ningún objeto de la E2. `aplicar_ddl` de la E2 no conoce el esquema `bi` y tampoco lo toca.

### Resultado esperado (2026-12-05)

```text
(a) Conectado como bi_lector
  [OK] sesión de bi_lector — usuario=bi_lector, superusuario=off
  [OK] solo lectura por defecto — transaction_read_only=on, search_path=bi
  [OK] lee bi.v_corte — 5 filas            ... (las 10 vistas)
  [OK] NO lee mart.indicador_valor — rechazado: InsufficientPrivilege   ... (raw, staging, dw, audit)
  [OK] NO ejecuta mart.calcular_indicadores — rechazado: InsufficientPrivilege
  [OK] NO escribe con la sesión por defecto — rechazado: ReadOnlySqlTransaction
  [OK] NO crea tablas en bi / public / temporales (aun pidiendo READ WRITE) — rechazado: InsufficientPrivilege
(b) Consistencia de las vistas con las tablas de la E2
  [OK] v_kpi_valor copia valor, numerador, denominador y cumple_meta sin cambios — esperado=25, obtenido=25
  [OK] IND01 / IND04 / IND05 recalculados desde las vistas = valor oficial
  ...  (17 controles)
Resultado: TODO OK
```

La salida completa está en `evidencia/fase2_preparar_bi.txt`.

## 3. Crear la conexión en Qlik Sense Desktop

En Qlik Sense Desktop **las conexiones se guardan dentro de cada app**. Primero se crea la app y luego, dentro de ella, la conexión.

1. En el hub: **Crear nueva app** → nombre `Farmacias Chile DAR` → **Crear** → **Abrir app**.
2. Abrir el **Editor de carga de datos** (menú *Preparar → Editor de carga de datos*; o *Data load editor* en inglés).
3. En el panel derecho: **Crear nueva conexión** → **PostgreSQL**.
4. Completar los campos:

   | Campo | Valor |
   |---|---|
   | Host name | `127.0.0.1` |
   | Port | `5433` (o `FARMACIAS_DB_PORT` del `.env` de la E2) |
   | Database | `farmacias` (o `FARMACIAS_DB_NAME`) |
   | User name | `bi_lector` |
   | Password | El valor de `BI_LECTOR_PASSWORD` en `entregables/evaluacion_3/.env` (abrirlo con un editor y copiarlo; no se publica en ningún documento) |
   | SSL Options → SSL Mode | **`disable`**. Los campos de certificados quedan vacíos. El PostgreSQL de la E2 tiene `ssl = off` (verificado con `SHOW ssl`), así que `require`, `verify-ca` y `verify-full` fallan. El tráfico no sale del equipo: PostgreSQL solo escucha en `127.0.0.1` |
   | Miscellaneous → Query timeout | Por defecto (30 s). La vista más pesada (`v_establecimiento_corte`, 9.039 filas) se lee en 0,06 s |
   | Load optimization → Max String Length | Por defecto (4096). El texto más largo de las vistas tiene 306 caracteres (fichas de KPI), así que no se trunca nada |
   | Advanced options | Vacío |
   | Name | **`farmacias_bi`** (el script de carga usa exactamente este nombre) |

5. **Probar conexión** → debe indicar que la conexión se realizó. → **Crear**.
6. Comprobación: en la conexión `farmacias_bi`, clic en **Seleccionar datos** → *Owner/Schema* `bi` → deben aparecer las 10 vistas
   (`v_actualizacion` … `v_territorio`). En `v_kpi_valor` la vista previa muestra `IND01 … IND05` con sus valores.
   **No hace falta insertar el script de esa pantalla**: el script de carga de la app se entrega en la Fase 3.

En el script de carga, la conexión se usa así, **sin credenciales**:

```qlik
LIB CONNECT TO 'farmacias_bi';
KPI_Valor: SQL SELECT * FROM bi.v_kpi_valor;
```

## 4. Seguridad: qué se garantiza y cómo se comprueba

| Garantía | Mecanismo | Comprobación |
|---|---|---|
| Qlik no usa el usuario administrador | Rol propio `bi_lector`, sin superusuario ni atributos especiales | `preparar_bi.py` (a): `superusuario=off` |
| Qlik solo ve lo que necesita | `USAGE` solo en `bi`; ningún permiso en `raw`, `staging`, `dw`, `mart` ni `audit`. Las vistas se ejecutan con los privilegios de su dueño | (a): `NO lee …` → `InsufficientPrivilege` |
| Qlik no puede modificar datos | Solo `SELECT`; sin `CREATE` en esquemas ni `TEMP` en la base; transacciones de solo lectura por defecto (doble barrera) | (a): `NO escribe…`, `NO crea…` |
| No puede ejecutar el cálculo de KPIs | Sin `USAGE` en `mart` | (a): `NO ejecuta mart.calcular_indicadores` |
| Consultas acotadas | `statement_timeout = 120s`, `CONNECTION LIMIT 5` | `\du bi_lector` / `pg_roles` |
| Ninguna credencial en el repositorio | La contraseña está solo en `entregables/evaluacion_3/.env` (ignorado por git). `.env.example` tiene un marcador | `git check-ignore -v entregables/evaluacion_3/.env` |
| La contraseña no viaja en texto plano | Verificador SCRAM calculado en el cliente | Código de `preparar_bi.py` |
| PostgreSQL no queda expuesto a la red | El puerto está publicado solo en `127.0.0.1` (E2) | `docker-compose.yaml`: `127.0.0.1:${FARMACIAS_DB_PORT}:5432` |

**Limitaciones conocidas:**
- Como cualquier usuario de PostgreSQL, `bi_lector` puede leer el catálogo del sistema (nombres de esquemas y tablas). No puede
  leer los datos de esas tablas.
- Qlik guarda la contraseña de la conexión dentro de la app, cifrada. Antes de entregar el `.qvf` se revisa que el archivo no contenga
  ningún secreto en texto plano (Fase 7).

## 5. Problemas frecuentes

| Síntoma | Causa probable | Solución |
|---|---|---|
| `connection refused` / tiempo de espera | Docker o PostgreSQL detenidos | Abrir Docker Desktop; `docker compose up -d postgres` |
| `password authentication failed for user "bi_lector"` | La contraseña de Qlik no coincide con la del `.env` de la E3 | Volver a copiarla del `.env`. Si se cambió el `.env`, correr `preparar_bi.py`, que sincroniza la contraseña del rol |
| `permission denied for schema mart` | Se consultó una tabla de la E2 | Esperado: Qlik solo lee `bi.*` |
| `cannot execute ... in a read-only transaction` | Se intentó escribir | Esperado: el rol es de solo lectura |
| `too many connections for role "bi_lector"` | Más de 5 conexiones abiertas | Cerrar apps o ventanas de Qlik que no se usen |
| Qlik pide iniciar sesión otra vez | Pasaron 30 días desde la autenticación | Iniciar sesión con la cuenta Qlik |
| Las vistas no aparecen en *Seleccionar datos* | Se eligió otro esquema u *owner* | Elegir `bi` |

## 6. Entorno aislado para la demostración

La demostración usa un segundo proyecto Docker (`farmacias_demo`), con PostgreSQL en el puerto **5434** y un volumen vacío.
`demo/demo.ps1 preparar` hace todo el procedimiento:
- ejecuta `preparar_bi.py` contra esa base (`FARMACIAS_DB_PORT=5434`);
- crea en Qlik la conexión **`farmacias_bi_demo`**, con los mismos parámetros que `farmacias_bi` salvo el puerto.

Con la base vacía, las vistas devuelven 0 filas y las verificaciones pasan igual, porque comparan conteos. Detalle en
`GUIA_DEMOSTRACION.md`.

## 7. Cómo revertir (no se ejecuta; solo como referencia)

Elimina únicamente los objetos de la E3; la E2 queda intacta. Debe ejecutarlo el superusuario, conectado a la base `farmacias`:

```sql
DROP SCHEMA bi CASCADE;        -- las 10 vistas
DROP OWNED BY bi_lector;       -- permisos y privilegios por defecto del rol
DROP ROLE bi_lector;
```
