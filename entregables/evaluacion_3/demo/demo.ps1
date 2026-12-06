<#
.SYNOPSIS
  Demostración de la Evaluación 3: ETL de la E2 en vivo -> PostgreSQL -> recarga de Qlik Sense, en un entorno AISLADO.

.DESCRIPTION
  El entorno de la demostración es un segundo proyecto Docker ("farmacias_demo") con el MISMO código, DAGs y DDL de la
  E2, pero con volumen propio (vacío), PostgreSQL en 127.0.0.1:5434 y Airflow en http://127.0.0.1:8081. La base de
  producción (proyecto "etl_farmacias_final", puerto 5433) no se toca y puede seguir encendida.

  Pasos, en este orden (ver GUIA_DEMOSTRACION.md):
    preparar   levanta el entorno aislado, aplica el DDL de la E2 y la capa bi (vistas SIN datos) y deja la app
               "Farmacias Chile DAR - DEMO" recargada desde esa base: todas sus vistas quedan vacías.
    estado     cuenta las filas de las vistas bi en la base de la demostración (antes del ETL: 0).
    etl        activa y lanza los DAGs de la E2 en el Airflow de la demostración y espera a que calcular_indicadores
               termine (también se puede hacer a mano en http://127.0.0.1:8081).
    recargar   recarga la app de la demostración (= "Cargar datos" en Qlik) y verifica que Qlik muestre lo mismo que SQL.
    capturas   guarda capturas de las 4 hojas de la app de la demostración en demo\runtime\capturas.
    limpiar    elimina SOLO el entorno de la demostración (contenedores y volumen de "farmacias_demo").

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File entregables\evaluacion_3\demo\demo.ps1 preparar
#>
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet("preparar", "estado", "etl", "recargar", "capturas", "limpiar")]
    [string]$Paso
)
$ErrorActionPreference = "Stop"
$Raiz = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..")).Path
$Proyecto = "farmacias_demo"
if ($Proyecto -eq "etl_farmacias_final") { throw "El proyecto de la demostración no puede ser el de producción." }
$Py = Join-Path $Raiz ".venv\Scripts\python.exe"
$AppDemo = Join-Path $env:USERPROFILE "Documents\Qlik\Sense\Apps\Farmacias Chile DAR - DEMO.qvf"
$env:FARMACIAS_DB_PORT = "5434"          # todos los scripts de Python leen la base de la DEMOSTRACIÓN
$env:PYTHONIOENCODING = "utf-8"

function Compose {
    docker compose -p $Proyecto -f (Join-Path $Raiz "docker-compose.yaml") -f (Join-Path $PSScriptRoot "docker-compose.demo.yaml") @args
}

function Esperar([string]$Que, [scriptblock]$Condicion, [int]$Minutos = 5) {
    $limite = (Get-Date).AddMinutes($Minutos)
    Write-Host -NoNewline "Esperando $Que "
    while ((Get-Date) -lt $limite) {
        if (& $Condicion) { Write-Host " listo"; return }
        Write-Host -NoNewline "."
        Start-Sleep -Seconds 10
    }
    throw "Tiempo agotado esperando $Que ($Minutos min)."
}

function Airflow { Compose exec -T airflow-scheduler airflow @args }

function Ejecuciones([string]$Dag) {
    $json = Airflow dags list-runs $Dag -o json 2>$null
    if (-not $json) { return @() }
    try { return @($json | ConvertFrom-Json) } catch { return @() }
}

function Estado {
    & $Py (Join-Path $Raiz "entregables\evaluacion_3\scripts\consultar_bi.py") -c @"
SELECT 'bi.v_corte' AS vista, count(*) AS filas FROM bi.v_corte
UNION ALL SELECT 'bi.v_kpi_valor', count(*) FROM bi.v_kpi_valor
UNION ALL SELECT 'bi.v_region_corte', count(*) FROM bi.v_region_corte
UNION ALL SELECT 'bi.v_comuna_corte', count(*) FROM bi.v_comuna_corte
UNION ALL SELECT 'bi.v_establecimiento_corte', count(*) FROM bi.v_establecimiento_corte
UNION ALL SELECT 'bi.v_ejecucion_etl', count(*) FROM bi.v_ejecucion_etl
UNION ALL SELECT 'bi.v_territorio (catálogo DPA)', count(*) FROM bi.v_territorio
"@
    & $Py (Join-Path $Raiz "entregables\evaluacion_3\scripts\consultar_bi.py") -c "SELECT codigo, valor, meta_texto, estado_meta FROM bi.v_kpi_valor ORDER BY fecha_id DESC, codigo LIMIT 5"
}

switch ($Paso) {
    "preparar" {
        New-Item -ItemType Directory -Force (Join-Path $PSScriptRoot "runtime\logs"), (Join-Path $PSScriptRoot "runtime\evidence") | Out-Null
        Compose up -d
        if ($LASTEXITCODE) { throw "docker compose up falló" }
        & $Py (Join-Path $PSScriptRoot "preparar_base_demo.py")
        if ($LASTEXITCODE) { throw "No se pudo preparar la base de la demostración." }
        Esperar "a Airflow (http://127.0.0.1:8081)" {
            try { (Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:8081/api/v2/monitor/health" -TimeoutSec 5).StatusCode -eq 200 } catch { $false }
        }
        & $Py (Join-Path $PSScriptRoot "crear_app_demo.py")
        if ($LASTEXITCODE) { throw "No se pudo crear o recargar la app de la demostración." }
        Estado
        Write-Host "`nListo: abra en Qlik Sense Desktop la app 'Farmacias Chile DAR - DEMO' (vistas vacías)."
    }
    "estado" { Estado }
    "etl" {
        Esperar "a que Airflow lea los DAGs" {
            $dags = Airflow dags list -o json 2>$null
            $dags -and ($dags -match '"etl_minsal"') -and ($dags -match '"calcular_indicadores"') -and ($dags -match '"etl_comunas"')
        }
        foreach ($d in "calcular_indicadores", "etl_comunas", "etl_minsal") { Airflow dags unpause $d | Out-Null }
        Airflow dags trigger etl_comunas | Out-Null
        Airflow dags trigger etl_minsal | Out-Null
        Write-Host "DAGs activados y lanzados: etl_comunas, etl_minsal (calcular_indicadores se dispara solo, por Assets)."
        Write-Host "Se pueden seguir en http://127.0.0.1:8081"
        Esperar "a que termine el ETL (etl_minsal y luego calcular_indicadores)" -Minutos 20 {
            $minsal = Ejecuciones "etl_minsal"
            $calc = Ejecuciones "calcular_indicadores"
            $fallidas = @($minsal + $calc + (Ejecuciones "etl_comunas") | Where-Object { $_.state -eq "failed" })
            if ($fallidas.Count) { throw "Hay ejecuciones fallidas: $(($fallidas | ForEach-Object { $_.dag_id + ' ' + $_.run_id }) -join ', ')" }
            $okMinsal = @($minsal | Where-Object { $_.state -eq "success" })
            $pendientes = @($minsal + $calc | Where-Object { $_.state -in "queued", "running" })
            $okCalc = @($calc | Where-Object { $_.state -eq "success" -and $okMinsal.Count -and
                        [datetime]$_.end_date -gt ([datetime]($okMinsal | Sort-Object end_date | Select-Object -Last 1).end_date) })
            $okMinsal.Count -and $okCalc.Count -and -not $pendientes.Count
        }
        Airflow dags list-runs etl_minsal
        Airflow dags list-runs calcular_indicadores
        Estado
    }
    "recargar" {
        & $Py (Join-Path $PSScriptRoot "crear_app_demo.py") --solo-recargar
        if ($LASTEXITCODE) { throw "La recarga o la verificación de la app de la demostración falló." }
    }
    "capturas" {
        python (Join-Path $Raiz "entregables\evaluacion_3\scripts\capturar_hojas.py") --app $AppDemo --salida (Join-Path $PSScriptRoot "runtime\capturas") --espera 10
    }
    "limpiar" {
        Compose down -v --remove-orphans
        Write-Host "Entorno de la demostración eliminado (proyecto $Proyecto). Producción (etl_farmacias_final) sigue intacta:"
        docker ps --filter "label=com.docker.compose.project=etl_farmacias_final" --format "table {{.Names}}`t{{.Status}}"
    }
}
