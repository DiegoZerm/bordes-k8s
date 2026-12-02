"""Descompone el tiempo del barrido para explicar la caída de eficiencia con datos.

Usa las salidas completas de cada corrida (datos/salida/<corrida>/) y escribe
resultados/descomposicion.md con:
  1. Costo fijo por pod: con p = 1 los pods van uno tras otro, así que el hueco
     entre el fin de una tarea y el inicio de la siguiente es arranque de pod.
  2. Contención de CPU: ms promedio por foto con cada p (la misma foto tarda
     más cuando hay más pods compitiendo por los núcleos de la laptop).
  3. Reparto alternativo: con los ms medidos de cada foto, qué desbalance I
     darían block, cyclic, LPT por bytes (el del proyecto) y LPT por megapíxeles.
  4. Desbalance I medido (mediana de las 3 repeticiones).
  5. Listado de la carpeta y arranque: t_total_s - t_computo_s de cada pod es lo
     que tarda en listar 7,390 archivos, repartirlos y escribir el CSV; el startTime del Job contra
     el inicio del primer pod es lo que tarda Kubernetes en arrancar el primero.
  6. Sin limits de CPU (si existe resultados/sin-limits/tiempos.csv, que genera
     scripts/sin-limits.sh): T(p) y ms por foto contra las corridas con limits.

Uso: python scripts/descomponer.py [datos/salida] [resultados]
"""

import csv
import heapq
import json
import statistics as st
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SALIDAS = Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ / "datos" / "salida"
DESTINO = Path(sys.argv[2]) if len(sys.argv) > 2 else RAIZ / "resultados"
TAREAS = 16


def fecha(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S%z")


def partes(corrida: Path) -> list[dict]:
    return sorted((json.loads(p.read_text()) for p in corrida.glob("part-*.json")),
                  key=lambda d: fecha(d["inicio"]))


def huecos_p1() -> tuple[list[float], list[float], list[float]]:
    huecos, computo, pared = [], [], []
    with open(RAIZ / "resultados" / "tiempos.csv", newline="") as f:
        tiempos = {r["corrida"]: float(r["T_s"]) for r in csv.DictReader(f)}
    for corrida in sorted(SALIDAS.glob("b-*-p1-r*")):
        ps = partes(corrida)
        for a, b in zip(ps, ps[1:]):
            huecos.append((fecha(b["inicio"]) - fecha(a["fin"])).total_seconds())
        computo.append(sum(p["t_computo_s"] for p in ps))
        pared.append(tiempos[corrida.name])
    return huecos, computo, pared


def listado_y_arranque() -> dict[int, tuple[float, float, float]]:
    """Por p: mediana del listado por pod, máximo del listado y mediana del retraso
    entre el startTime del Job y el inicio del primer pod (resolución de 1 s)."""
    listado: dict[int, list[float]] = {}
    retraso: dict[int, list[float]] = {}
    with open(RAIZ / "resultados" / "tiempos.csv", newline="") as f:
        for r in csv.DictReader(f):
            ps = partes(SALIDAS / r["corrida"])
            p = int(r["p"])
            listado.setdefault(p, []).extend(x["t_total_s"] - x["t_computo_s"] for x in ps)
            inicio_job = fecha(r["inicio"].replace("Z", "+0000"))
            retraso.setdefault(p, []).append((fecha(ps[0]["inicio"]) - inicio_job).total_seconds())
    return {p: (st.median(listado[p]), max(listado[p]), st.median(retraso[p]))
            for p in sorted(listado)}


def sin_limits() -> list[str]:
    archivo = RAIZ / "resultados" / "sin-limits" / "tiempos.csv"
    if not archivo.exists():
        return []
    def leer(ruta: Path, prefijo: str) -> dict[int, list[tuple[float, float]]]:
        datos: dict[int, list[tuple[float, float]]] = {}
        with open(ruta, newline="") as f:
            for r in csv.DictReader(f):
                if r["estrategia"] != "block" or not r["corrida"].startswith(prefijo):
                    continue
                with open(SALIDAS / r["corrida"] / "resultados.csv", newline="") as g:
                    ms = st.mean(float(x["ms"]) for x in csv.DictReader(g) if x["estado"] == "ok")
                datos.setdefault(int(r["p"]), []).append((float(r["T_s"]), ms))
        return datos
    sl = leer(archivo, "sl-")
    cl = leer(RAIZ / "resultados" / "tiempos.csv", "b-")
    l = ["## 6. Sin limits de CPU (block, 16 tareas)\n",
         "Mismo Job sin la sección `limits` (los `requests` se quedan); lo corre `scripts/sin-limits.sh`.\n",
         "| p | T con limits (s) | T sin limits (s) | ms por foto con limits | ms por foto sin limits | corridas sin limits |",
         "|---:|---:|---:|---:|---:|---:|"]
    for p in sorted(sl):
        l.append(f"| {p} | {st.mean(t for t, _ in cl[p]):.1f} | {st.mean(t for t, _ in sl[p]):.1f} | "
                 f"{st.mean(m for _, m in cl[p]):.1f} | {st.mean(m for _, m in sl[p]):.1f} | {len(sl[p])} |")
    l += ["", "El worker usa un solo hilo, así que el límite de 1 CPU casi nunca lo frena: "
          "sin limits cada pod sigue usando un núcleo y el cuello de botella sigue siendo la laptop.\n"]
    return l


def ms_por_p() -> dict[int, float]:
    por_p: dict[int, list[float]] = {}
    for corrida in sorted(SALIDAS.glob("b-*-p*-r*")):
        p = int(corrida.name.split("-p")[1].split("-")[0])
        with open(corrida / "resultados.csv", newline="") as f:
            ms = [float(r["ms"]) for r in csv.DictReader(f) if r["estado"] == "ok"]
        por_p.setdefault(p, []).append(st.mean(ms))
    return {p: st.mean(v) for p, v in sorted(por_p.items())}


def lpt(pesos: list[float]) -> list[list[int]]:
    orden = sorted(range(len(pesos)), key=lambda i: -pesos[i])
    mont = [(0.0, t) for t in range(TAREAS)]
    asign: list[list[int]] = [[] for _ in range(TAREAS)]
    for i in orden:
        carga, t = heapq.heappop(mont)
        asign[t].append(i)
        heapq.heappush(mont, (carga + pesos[i], t))
    return asign


def desbalance(asign, ms) -> float:
    cargas = [sum(ms[i] for i in a) for a in asign]
    return max(cargas) / st.mean(cargas)


def repartos() -> dict[str, float]:
    with open(SALIDAS / "b-block-p1-r1" / "resultados.csv", newline="") as f:
        filas = sorted((r for r in csv.DictReader(f) if r["estado"] == "ok"),
                       key=lambda r: r["archivo"])
    ms = [float(r["ms"]) for r in filas]
    bytes_ = [float(r["bytes"]) for r in filas]
    mp = [float(r["megapixeles"]) for r in filas]
    n = len(filas)
    base, extra = divmod(n, TAREAS)
    block, i = [], 0
    for t in range(TAREAS):
        k = base + (1 if t < extra else 0)
        block.append(list(range(i, i + k)))
        i += k
    return {
        "block": desbalance(block, ms),
        "cyclic": desbalance([list(range(t, n, TAREAS)) for t in range(TAREAS)], ms),
        "lpt por bytes (proyecto)": desbalance(lpt(bytes_), ms),
        "lpt por megapíxeles": desbalance(lpt(mp), ms),
        "lpt por ms reales (cota)": desbalance(lpt(ms), ms),
    }


def main() -> None:
    huecos, computo, pared = huecos_p1()
    ms = ms_por_p()
    rep = repartos()
    arranque = st.median(huecos)
    l = ["# Descomposición del tiempo\n",
         "## 1. Costo fijo de arrancar pods (p = 1)\n",
         f"- Hueco entre el fin de una tarea y el inicio de la siguiente: mediana **{arranque:.1f} s** "
         f"(mín. {min(huecos):.0f}, máx. {max(huecos):.0f}; {len(huecos)} huecos, resolución 1 s).",
         f"- Cómputo puro sumado de las 16 tareas: **{st.mean(computo):.1f} s** en promedio.",
         f"- Tiempo de pared T(1): **{st.mean(pared):.1f} s** en promedio.",
         f"- Es decir, **{100 * (1 - st.mean(computo) / st.mean(pared)):.0f} %** de T(1) no es "
         "procesar fotos: es crear el pod, arrancar Python, importar numpy y Pillow, listar la "
         "carpeta y escribir resultados.\n",
         "## 2. Contención de CPU: ms promedio por foto\n",
         "| p | ms por foto | respecto a p = 1 |", "|---:|---:|---:|"]
    for p, v in ms.items():
        l.append(f"| {p} | {v:.2f} | ×{v / ms[1]:.2f} |")
    l += ["", "La laptop tiene 4 núcleos físicos y 8 hilos, y además corre el control-plane de kind. "
          "Con p = 8 cada foto tarda más porque los pods se reparten núcleos con hyper-threading.\n",
          "## 3. Desbalance I con cada criterio de reparto (simulado con los ms medidos)\n",
          "| Reparto | I simulado |", "|---|---:|"]
    for k, v in rep.items():
        l.append(f"| {k} | {v:.3f} |")
    l += ["", "Los ms por foto se toman de la corrida `b-block-p1-r1`; el I real de cada corrida "
          "también incluye ruido de la laptop.\n",
          "## 4. Desbalance I medido: mediana de las 3 repeticiones\n",
          "La mediana es menos sensible a un pico aislado de la laptop que el promedio de tabla.md.\n",
          "| p | block | cyclic | lpt |", "|---:|---:|---:|---:|"]
    with open(RAIZ / "resultados" / "tiempos.csv", newline="") as f:
        medidos: dict[tuple[str, int], list[float]] = {}
        for r in csv.DictReader(f):
            medidos.setdefault((r["estrategia"], int(r["p"])), []).append(float(r["I"]))
    for p in sorted({k[1] for k in medidos}):
        l.append(f"| {p} | " + " | ".join(f"{st.median(medidos[(e, p)]):.3f}"
                                         for e in ("block", "cyclic", "lpt")) + " |")
    l += ["", "## 5. Listado de la carpeta y arranque del primer pod\n",
          "Listado = `t_total_s - t_computo_s` de cada pod (listar 7,390 archivos, repartirlos y escribir el CSV). "
          "Retraso = inicio del primer pod menos `.status.startTime` del Job, con resolución de 1 s; "
          "el inicio del pod se registra ya con Python, numpy y Pillow cargados.\n",
          "| p | listado por pod, mediana (s) | listado, máximo (s) | retraso del primer pod, mediana (s) |",
          "|---:|---:|---:|---:|"]
    for p, (med, mx, ret) in listado_y_arranque().items():
        l.append(f"| {p} | {med:.2f} | {mx:.2f} | {ret:.0f} |")
    l += [""] + sin_limits()
    (DESTINO / "descomposicion.md").write_text("\n".join(l) + "\n")
    print("\n".join(l))


if __name__ == "__main__":
    main()
