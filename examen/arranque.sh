#!/usr/bin/env bash
# Mide cuánto tarda en arrancar un pod en un nodo SIN la imagen (primera
# corrida, tiene que descargarla de GHCR) contra uno que YA la tiene.
#
# Uso (en el líder):
#   1. En el worker a medir, borrar la imagen:  sudo k3s crictl rmi ghcr.io/<usuario>/bordes:1.0
#   2. examen/arranque.sh <usuario-github> <nodo> frio
#   3. examen/arranque.sh <usuario-github> <nodo> caliente     (ahora ya la tiene)
# Escribe una fila en examen/resultados/arranque.csv.
set -euo pipefail

RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
USUARIO="${1:?usuario de GitHub}"
NODO="${2:?nodo, ej. worker-irving}"
CASO="${3:?frio o caliente}"
IMAGEN="ghcr.io/${USUARIO,,}/bordes:1.0"
POD="arranque-$CASO-$(date +%H%M%S)"
CSV="$RAIZ/examen/resultados/arranque.csv"
mkdir -p "$(dirname "$CSV")"
[ -f "$CSV" ] || echo "pod,nodo,caso,creado,iniciado,arranque_s,descarga_evento" > "$CSV"

# Pod mínimo fijado al nodo: solo arranca el contenedor y termina (LIMITE=1)
kubectl apply -f - >/dev/null << EOF
apiVersion: v1
kind: Pod
metadata:
  name: $POD
  labels: {app: bordes-arranque}
spec:
  nodeName: $NODO
  restartPolicy: Never
  containers:
    - name: worker
      image: $IMAGEN
      imagePullPolicy: IfNotPresent
      env:
        - {name: ENTRADA, value: /data/entrada/images}
        - {name: SALIDA, value: /data/salida/$POD}
        - {name: LIMITE, value: "1"}
        - {name: TAREAS, value: "1"}
      volumeMounts: [{name: datos, mountPath: /data}]
  volumes:
    - name: datos
      persistentVolumeClaim: {claimName: datos}
EOF

kubectl wait --for=jsonpath='{.status.phase}'=Succeeded "pod/$POD" --timeout=600s >/dev/null
creado=$(kubectl get pod "$POD" -o jsonpath='{.metadata.creationTimestamp}')
iniciado=$(kubectl get pod "$POD" -o jsonpath='{.status.containerStatuses[0].state.terminated.startedAt}')
segundos=$(( $(date -d "$iniciado" +%s) - $(date -d "$creado" +%s) ))
# El kubelet reporta cuánto tardó la descarga, p. ej. "Successfully pulled image ... in 41.2s"
evento=$(kubectl get events --field-selector involvedObject.name="$POD" \
  -o jsonpath='{range .items[*]}{.reason}: {.message}{"\n"}{end}' | grep -E "^(Pulled|Pulling)" | tr '\n' ' ' | tr ',' ';')

echo "$POD,$NODO,$CASO,$creado,$iniciado,$segundos,$evento" | tee -a "$CSV"
kubectl delete pod "$POD" --wait=false >/dev/null
