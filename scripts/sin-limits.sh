#!/usr/bin/env bash
# Pregunta de análisis 3: ¿qué pasa si se quitan los limits de CPU?
# Corre el mismo Job (16 tareas, block) sin la sección limits del contenedor
# (se conservan los requests, que solo sirven para el scheduler) y guarda las
# líneas en resultados/sin-limits/tiempos.csv para compararlas con tiempos.csv.
#
# Uso: scripts/sin-limits.sh ["8 8 8 1"]   (lista de parallelism, una corrida por valor)
set -euo pipefail

RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
SALIDA="$RAIZ/resultados/sin-limits"
mkdir -p "$SALIDA"

# Plantilla sin limits: se borran la línea "limits:" y las dos que siguen
PLANTILLA_SL="$(mktemp --suffix=.yaml.tpl)"
trap 'rm -f "$PLANTILLA_SL"' EXIT
sed '/^ *limits:/,+2d' "$RAIZ/k8s/job.yaml.tpl" > "$PLANTILLA_SL"
grep -q 'limits:' "$PLANTILLA_SL" && { echo "No se quitaron los limits" >&2; exit 1; }

CSV="$SALIDA/tiempos.csv"
[ -f "$CSV" ] || echo "corrida,estrategia,p,tareas,fotos,errores,T_s,inicio,fin,I,t_max_s,t_prom_s,nodos,rep" > "$CSV"

declare -A rep
for p in ${1:-8 8 8 1}; do
  rep[$p]=$(( ${rep[$p]:-0} + 1 ))
  corrida="sl-block-p$p-r${rep[$p]}"
  linea=$(PLANTILLA="$PLANTILLA_SL" "$RAIZ/scripts/correr-job.sh" "$corrida" block "$p")
  echo "$linea,${rep[$p]}" | tee -a "$CSV"
  # ms por foto promedio de la corrida, para ver si cada pod usó más de un núcleo
  python3 - "$RAIZ/datos/salida/$corrida/resultados.csv" << 'PY'
import csv, sys
ms = [float(r["ms"]) for r in csv.DictReader(open(sys.argv[1])) if r["estado"] == "ok"]
print(f"  ms por foto: {sum(ms)/len(ms):.1f}", file=sys.stderr)
PY
done
