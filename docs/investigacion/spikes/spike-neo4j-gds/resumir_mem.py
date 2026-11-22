import sys
# uso: python3 -I resumir_mem.py archivo.txt [etiqueta]
rows=[l.split() for l in open(sys.argv[1]) if len(l.split())==6]
if not rows: print("sin muestras"); sys.exit()
mib=lambda b: int(b)/1048576
cur=[mib(r[1]) for r in rows]; anon=[mib(r[2]) for r in rows]; ds=[mib(r[1])-mib(r[4]) for r in rows]; rss=[int(r[5])/1024 for r in rows]
lab=sys.argv[2] if len(sys.argv)>2 else ""
print(f"{lab} muestras={len(rows)} dur={float(rows[-1][0])-float(rows[0][0]):.1f}s | docker_stats(cur-inactive_file) ini={ds[0]:.0f} max={max(ds):.0f} fin={ds[-1]:.0f} MiB | anon ini={anon[0]:.0f} max={max(anon):.0f} MiB | rss_java max={max(rss):.0f} MiB | memory.current max={max(cur):.0f} MiB")
