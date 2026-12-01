#!/usr/bin/env bash
# Prueba de tolerancia a fallos: el índice 3 sale con código 1 en su primer
# intento. Con backoffLimitPerIndex, Kubernetes reintenta SOLO ese índice y el
# Job termina. Guarda la evidencia en resultados/fallo/.
#
# Uso: scripts/prueba-fallo.sh
set -euo pipefail

RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
EVID="$RAIZ/resultados/fallo"
mkdir -p "$EVID"
CORRIDA=fallo-indice3

CONSERVAR=1 "$RAIZ/scripts/correr-job.sh" "$CORRIDA" block 4 16 400 0 3 | tee "$EVID/linea.csv"

JOB="bordes-$CORRIDA"
kubectl get pods -l corrida="$CORRIDA" -o wide \
  -L batch.kubernetes.io/job-completion-index | tee "$EVID/pods.txt"
kubectl describe job "$JOB" | tee "$EVID/describe-job.txt"
kubectl get job "$JOB" -o jsonpath='{.status}' | python3 -m json.tool > "$EVID/status.json"
kubectl get events --field-selector involvedObject.name="$JOB" \
  --sort-by=.lastTimestamp > "$EVID/eventos.txt"

# Logs del pod que falló y del reintento
for pod in $(kubectl get pods -l corrida="$CORRIDA",batch.kubernetes.io/job-completion-index=3 -o name); do
  echo "== $pod" >> "$EVID/logs-indice3.txt"
  kubectl logs "$pod" >> "$EVID/logs-indice3.txt" 2>&1 || true
done
cat "$EVID/logs-indice3.txt"
kubectl delete job "$JOB" --wait=false
