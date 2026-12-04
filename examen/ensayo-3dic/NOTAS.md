# Ensayo 3 dic 2026 (hotspot IZPZs, 10.198.121.0/24)

- Líder 10.198.121.70, César .44, Irving .86. k3s v1.37.2+k3s1.
- Demo 2 nodos (líder + César): 400 fotos, 8 partes, 70 s, sin errores. Cómputo en César 2.5-2.7 s por parte (3.5x el líder), pero sus pods duraron casi todo el Job por la lectura NFS.
- NFS leído desde César: 2.7 MB/s (300 fotos, 28 MB en 10 s).
- Corrida completa block p=8 con 3 nodos: primer intento cortado porque se apagó el hotspot (iba 14/16 a 6.5 min; los nodos regresaron solos con las mismas IPs). Segundo intento: líder 10 tareas en ~1 min, César 3 tareas en ~3 min, Irving se atoró (NFS a ~2 KB/s, 4 MB en 6.5 min). Cortado.
- Conclusión: el hotspot no sirve para el barrido. Se cambia al router Mercusys (líder por cable).

# Mercusys 5 GHz por Wi-Fi (192.168.1.0/24)

- Líder .130 (Wi-Fi, señal -50 dBm, power_save off), César .139, Irving .154. Latencia 6-113 ms (power_save de ellos).
- Demo 3 nodos: 400 fotos en 52 s, 0 errores, reparto líder 5, César 1, Irving 2.
- Corrida completa block p=8: 7390 fotos, 0 errores, T = 97 s (kind: 28-43 s), I = 2.07, t_max 24 s (Irving), reparto 10/3/3. César terminó en < 82 s; con hotspot tardó ~3 min e Irving se atoraba.
- Estimación barrido completo (36 corridas): ~75 min. Examen completo: ~2 h.

# Caché NFS (3 dic, 17:15)

- Causa de la lentitud: cada pod hace stat() de las 7,390 fotos por NFS (~80 s por pod por Wi-Fi) y cada pod nuevo monta con caché vacía. Irving: 462 fotos calculadas en 16 s, pod de 95 s.
- Arreglo sin tocar la imagen: PV con actimeo=3600 (pv-pvc.yaml.tpl) y DaemonSet examen/k8s/calentador.yaml que mantiene el montaje y lee las fotos una vez (César 250 s, Irving 278 s).
- Corrida block p=8 con caché caliente: T = 36 s (antes 97 s), I = 1.49, reparto 6/7/3. Igual que kind.
- Barrido real lanzado con p = 1 2 4 8 16 (30 corridas; el enunciado pide 1, 2, 4, 8 y opcional hasta los núcleos).
- Pendiente para el reporte: explicar la caché del cliente NFS y el calentador.

# Barrido real y pasos 6-8 (3 dic, 17:16-18:17)

- 30 corridas (p = 1 2 4 8 16, block y lpt, 3 rep), 0 errores, en examen/resultados/.
- Descartadas (en examen/resultados/descartadas/): c-lpt-p1-r2 (Irving borró la imagen a mitad, 235 s; repetida 209 s) y c-lpt-p16-r3 (las 6 tareas de Irving a 76 s de cómputo en vez de ~12, algo en su laptop a las 18:00; repetida con calentador: 26 s).
- p=1 cayó entero en worker-irving (scheduler elige el nodo con más núcleos libres): T(1) es el de su laptop.
- S(8) block 7.78 (E 0.97), S(16) block 9.75, lpt 10.41. kind se estancaba en p=8 (S 4.12).
- Demo real: 400 fotos en 16 s, reparto 2/2/4. Drenado de worker-cesar: índice 1 expulsado y recreado en worker-irving, completedIndexes=0-3, failedIndexes=[].
- Arranque en Irving: frío 10 s (descarga 70.7 MB en 8.8 s), caliente 1 s.
- Dashboard: examen/dashboard/ (python3 examen/dashboard/dashboard.py, puerto 8090, ufw abierto a 192.168.1.0/24).
