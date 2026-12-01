#!/usr/bin/env bash
# Barrido de experimentos: 3 estrategias x 4 niveles de paralelismo x 3
# repeticiones = 36 corridas, siempre con 16 tareas sobre todas las fotos y sin
# guardar imágenes. Escribe resultados/tiempos.csv y copia el summary.json de
# cada corrida a resultados/barrido/.
#
# Uso: scripts/barrido.sh
# Variables opcionales (para reutilizarlo en el examen):
#   ESTRATEGIAS="block cyclic lpt"  PARALELISMOS="1 2 4 8"  REPETICIONES=3
#   SALIDA_CSV=resultados/tiempos.csv  PREFIJO=b
#
# El orden va por repetición y, dentro de cada una, alterna estrategias y p,
# para que un ruido pasajero de la laptop no caiga siempre en la misma combinación.
# Si se corta, al volver a lanzarlo se salta las corridas que ya están en el CSV.
set -euo pipefail

RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
ESTRATEGIAS="${ESTRATEGIAS:-block cyclic lpt}"
PARALELISMOS="${PARALELISMOS:-1 2 4 8}"
REPETICIONES="${REPETICIONES:-3}"
TAREAS=16
CSV="${SALIDA_CSV:-$RAIZ/resultados/tiempos.csv}"
COPIAS="$(dirname "$CSV")/barrido"
PREFIJO="${PREFIJO:-b}"
mkdir -p "$COPIAS"

[ -f "$CSV" ] || echo "corrida,estrategia,p,tareas,fotos,errores,T_s,inicio,fin,I,t_max_s,t_prom_s,nodos,rep" > "$CSV"

total=$(( $(wc -w <<< "$ESTRATEGIAS") * $(wc -w <<< "$PARALELISMOS") * REPETICIONES ))
n=0
for rep in $(seq 1 "$REPETICIONES"); do
  for p in $PARALELISMOS; do
    for e in $ESTRATEGIAS; do
      n=$((n + 1))
      corrida="$PREFIJO-$e-p$p-r$rep"
      if grep -q "^$corrida," "$CSV"; then
        echo "[$n/$total] $corrida ya está, se salta"
        continue
      fi
      echo "[$n/$total] $corrida ..."
      linea=$("$RAIZ/scripts/correr-job.sh" "$corrida" "$e" "$p" "$TAREAS" 0 0 -1)
      echo "$linea,$rep" >> "$CSV"
      DATOS="${DATOS:-$RAIZ/datos}"
      cp "$DATOS/salida/$corrida/summary.json" "$COPIAS/$corrida.json"
      echo "    T = $(cut -d, -f7 <<< "$linea") s, I = $(cut -d, -f10 <<< "$linea")"
    done
  done
done
echo "Listo: $CSV ($(($(wc -l < "$CSV") - 1)) corridas)"
