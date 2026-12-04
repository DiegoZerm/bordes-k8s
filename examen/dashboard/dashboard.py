#!/usr/bin/env python3
"""Dashboard del barrido en el clúster k3s: qué hace cada nodo, en vivo.

Uso (en el líder):  python3 examen/dashboard/dashboard.py [puerto]
Abre http://<IP del líder>:8090 desde cualquier laptop de la red. Solo lee: kubectl get/top, el CSV y el log del barrido.
"""
import csv
import re
import json
import os
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
CSV = RAIZ / "examen/resultados/tiempos-cluster.csv"
LOG = RAIZ / "examen/resultados/barrido.log"
HTML = Path(__file__).with_name("index.html")
EVENTOS_LOG = RAIZ / "examen/resultados/eventos.log"
KIND_CSV = RAIZ / "resultados/tiempos.csv"
EVENTOS = deque(maxlen=300)
os.environ.setdefault("KUBECONFIG", str(Path.home() / ".kube/config-k3s"))


def kubectl(*args):
    try:
        r = subprocess.run(["kubectl", *args], capture_output=True, text=True, timeout=8)
        return r.stdout if r.returncode == 0 else ""
    except Exception:
        return ""


def ahora():
    return datetime.now(timezone.utc)


def fecha(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def estado():
    nodos = {}
    raw = kubectl("get", "nodes", "-o", "json")
    for n in json.loads(raw)["items"] if raw else []:
        nombre = n["metadata"]["name"]
        listo = any(c["type"] == "Ready" and c["status"] == "True" for c in n["status"]["conditions"])
        ip = next((a["address"] for a in n["status"]["addresses"] if a["type"] == "InternalIP"), "")
        nodos[nombre] = {
            "nombre": nombre, "ip": ip, "listo": listo,
            "cpus": n["status"]["allocatable"]["cpu"],
            "drenado": bool(n["spec"].get("unschedulable")),
            "cpu": None, "mem": None, "pods": [], "hechos": 0, "fallidos": 0,
        }
    for linea in kubectl("top", "nodes", "--no-headers").splitlines():
        c = linea.split()
        if len(c) >= 5 and c[0] in nodos:
            nodos[c[0]]["cpu"] = c[2]
            nodos[c[0]]["mem"] = c[4]

    raw = kubectl("get", "pods", "-l", "corrida", "-o", "json")
    corrida_actual, partes = None, None
    for p in json.loads(raw)["items"] if raw else []:
        md, sp, st = p["metadata"], p["spec"], p.get("status", {})
        corrida_actual = md["labels"].get("corrida", corrida_actual)
        nodo = sp.get("nodeName") or "(sin asignar)"
        fase = st.get("phase", "?")
        idx = md.get("annotations", {}).get("batch.kubernetes.io/job-completion-index") or \
            md["labels"].get("batch.kubernetes.io/job-completion-index", "?")
        if nodo not in nodos:
            nodos[nodo] = {"nombre": nodo, "ip": "", "listo": False, "cpus": "", "drenado": False,
                           "cpu": None, "mem": None, "pods": [], "hechos": 0, "fallidos": 0}
        if fase == "Succeeded":
            nodos[nodo]["hechos"] += 1
        elif fase == "Failed":
            nodos[nodo]["fallidos"] += 1
        else:
            cs = (st.get("containerStatuses") or [{}])[0].get("state", {})
            if "running" in cs:
                txt, ini = "calculando", fecha(cs["running"].get("startedAt"))
            else:
                txt = (cs.get("waiting") or {}).get("reason", fase)
                txt = {"ContainerCreating": "arrancando", "Pending": "en cola",
                       "ErrImagePull": "error al bajar imagen", "ImagePullBackOff": "error al bajar imagen"}.get(txt, txt)
                ini = fecha(md.get("creationTimestamp"))
            seg = int((ahora() - ini).total_seconds()) if ini else 0
            nodos[nodo]["pods"].append({"indice": idx, "estado": txt, "seg": seg})
    for n in nodos.values():
        n["pods"].sort(key=lambda x: int(x["indice"]) if str(x["indice"]).isdigit() else 999)

    job = {}
    if corrida_actual:
        raw = kubectl("get", "job", f"bordes-{corrida_actual}", "-o", "json")
        if raw:
            j = json.loads(raw)
            partes = j["spec"].get("completions")
            ini = fecha(j["status"].get("startTime"))
            job = {
                "nombre": corrida_actual, "partes": partes, "p": j["spec"].get("parallelism"),
                "hechas": j["status"].get("succeeded", 0), "activas": j["status"].get("active", 0),
                "seg": int((ahora() - ini).total_seconds()) if ini else 0,
                "terminado": any(c["type"] == "Complete" and c["status"] == "True"
                                 for c in j["status"].get("conditions", [])),
            }

    filas = []
    if CSV.exists():
        with open(CSV, newline="") as f:
            filas = list(csv.DictReader(f))
    hechas = len(filas)
    seg_hechos = sum(int(r["T_s"]) for r in filas)

    todo = LOG.read_text(errors="replace").splitlines() if LOG.exists() else []
    log = todo[-6:]
    total = next((int(m.group(1)) for l in reversed(todo) if (m := re.search(r"^\[\d+/(\d+)\]", l))), 30)
    # Estimación: con lo medido en el ensayo (p=8 → 97 s) y lo que ya va saliendo
    medido = {}
    for r in filas:
        medido.setdefault(int(r["p"]), []).append(int(r["T_s"]))
    base = {1: 140, 2: 75, 4: 40, 8: 36, 16: 36, 24: 36}
    falta = 0
    ps = (1, 2, 4, 8, 16, 24)[: max(1, min(6, total // 6))]
    plan = [(rep, p, e) for rep in (1, 2, 3) for p in ps for e in ("block", "lpt")]
    ya = {r["corrida"] for r in filas}
    for rep, p, e in plan:
        if f"c-{e}-p{p}-r{rep}" not in ya:
            v = medido.get(p)
            falta += (sum(v) / len(v)) if v else base[p]
    if job and not job.get("terminado"):
        falta = max(0, falta - job["seg"])

    vivo = subprocess.run(["pgrep", "-f", "scripts/barrido.sh"], capture_output=True).returncode == 0

    return {
        "hora": datetime.now().strftime("%H:%M:%S"),
        "nodos": list(nodos.values()), "job": job, "hechas": hechas, "total": total,
        "seg_hechos": seg_hechos, "falta_seg": int(falta), "barrido_vivo": vivo,
        "filas": filas[-12:][::-1], "log": log,
        "eventos": list(EVENTOS)[-80:][::-1],
        "grafica": grafica(filas),
    }


def grafica(filas):
    """T promedio por p y estrategia en el clúster, más la línea de kind como referencia."""
    def medias(rows, pref=None):
        g = {}
        for r in rows:
            if pref and not r["corrida"].startswith(pref):
                continue
            g.setdefault((r["estrategia"], int(r["p"])), []).append(int(r["T_s"]))
        return {f"{e}|{p}": round(sum(v) / len(v), 1) for (e, p), v in g.items()}
    kind = []
    if KIND_CSV.exists():
        with open(KIND_CSV, newline="") as f:
            kind = list(csv.DictReader(f))
    return {"cluster": medias(filas), "kind": medias(kind)}


def vigilar():
    """Cada 2 s compara el estado de los pods y anota qué cambió en cada nodo."""
    visto = {}
    while True:
        raw = kubectl("get", "pods", "-l", "corrida", "-o", "json")
        for p in json.loads(raw)["items"] if raw else []:
            md, sp, st = p["metadata"], p["spec"], p.get("status", {})
            nombre, nodo = md["name"], sp.get("nodeName")
            corrida = md["labels"].get("corrida", "?").removeprefix("c-")
            idx = md.get("annotations", {}).get("batch.kubernetes.io/job-completion-index", "?")
            cs = (st.get("containerStatuses") or [{}])[0].get("state", {})
            fase = st.get("phase")
            estado = "fin" if fase == "Succeeded" else "falla" if fase == "Failed" else \
                "calc" if "running" in cs else "asig" if nodo else "cola"
            antes = visto.get(nombre)
            if antes == estado:
                continue
            visto[nombre] = estado
            if estado == "asig":
                txt = f"recibe el índice {idx} de {corrida}"
            elif estado == "calc":
                txt = f"empieza a calcular el índice {idx} de {corrida}"
            elif estado == "fin":
                t = cs.get("terminated", {})
                a, b = fecha(t.get("startedAt")), fecha(t.get("finishedAt"))
                dur = f" en {int((b - a).total_seconds())} s" if a and b else ""
                txt = f"terminó el índice {idx} de {corrida}{dur}"
            elif estado == "falla":
                txt = f"FALLÓ el índice {idx} de {corrida}"
            else:
                continue
            ev = {"hora": datetime.now().strftime("%H:%M:%S"), "nodo": nodo or "-", "txt": txt}
            EVENTOS.append(ev)
            try:
                with open(EVENTOS_LOG, "a") as f:
                    f.write(f"{ev['hora']}  {ev['nodo']:<14} {txt}\n")
            except OSError:
                pass
        if len(visto) > 2000:
            visto.clear()
        time.sleep(2)


class Manejador(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/api"):
            cuerpo, tipo = json.dumps(estado()).encode(), "application/json"
        else:
            cuerpo, tipo = HTML.read_bytes(), "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(cuerpo)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    puerto = int(sys.argv[1]) if len(sys.argv) > 1 else 8090
    threading.Thread(target=vigilar, daemon=True).start()
    print(f"Dashboard en http://0.0.0.0:{puerto} (solo lectura)")
    ThreadingHTTPServer(("0.0.0.0", puerto), Manejador).serve_forever()
