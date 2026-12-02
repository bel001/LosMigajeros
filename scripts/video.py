"""Borrador del video demostrativo (60 s, sin voz) a partir de las capturas ficticias.

    python scripts/video.py [ruta_a_ffmpeg]

Requiere ffmpeg. La narración está en GUION_DEMO.md y se graba aparte.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CAPTURAS = RAIZ / "docs" / "capturas"
SALIDA = RAIZ / "docs" / "video" / "pulse-borrador.mp4"
FUENTES = [Path("C:/Windows/Fonts/segoeui.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
           Path("/System/Library/Fonts/Supplemental/Arial.ttf")]
ANCHO, ALTO, MARGEN = 1280, 720, 96
# (captura, segundos, texto). Suman 60 segundos.
ESCENAS = [
    ("01-jornada", 8, "A quién acompañar primero, dentro del cupo del día"),
    ("03-evidencia", 9, "Por qué aparece: pagos observados y señal del vehículo, sin ubicaciones"),
    ("05-copilot", 5, "PULSE Copilot consulta con los permisos de la persona"),
    ("04-guion", 6, "Guion de llamada y plantilla para copiar, sin envíos automáticos"),
    ("08-operaciones", 8, "Supervisión revisa el equipo y aprueba lo especial"),
    ("07-continuidad", 9, "Continuidad: acompañar el deterioro sostenido antes de perder el contrato"),
    ("09-gerencia", 5, "Gerencia: cifras sumadas, observado y estimado"),
    ("10-impacto", 4, "Evidencia, piloto y simulaciones, por separado"),
    (None, 6, "PULSE AI\nLlegar antes, con permiso y con evidencia\n\nEl problema siempre fue el punto y coma"),
]


def main() -> int:
    ffmpeg = sys.argv[1] if len(sys.argv) > 1 else shutil.which("ffmpeg") or str(Path.home() / "bin" / "ffmpeg.exe")
    fuente = next((f for f in FUENTES if f.is_file()), None)
    if not Path(ffmpeg).is_file() or fuente is None:
        print("Falta ffmpeg o una fuente del sistema.")
        return 1
    with tempfile.TemporaryDirectory() as temporal:
        carpeta = Path(temporal)
        shutil.copyfile(fuente, carpeta / "fuente.ttf")  # rutas relativas: sin problemas de escape en el filtro
        partes = []
        for i, (captura, segundos, texto) in enumerate(ESCENAS):
            (carpeta / f"t{i}.txt").write_text(texto, encoding="utf-8", newline="\n")
            comun = f"drawtext=fontfile=fuente.ttf:textfile=t{i}.txt:expansion=none"
            if captura:
                entrada = ["-loop", "1", "-i", str(CAPTURAS / f"{captura}.jpg")]
                filtro = (f"scale={ANCHO}:{ALTO - MARGEN}:force_original_aspect_ratio=decrease:flags=lanczos,"
                          f"pad={ANCHO}:{ALTO}:(ow-iw)/2:({ALTO - MARGEN}-ih)/2:color=0x1f2a25,"
                          f"{comun}:fontsize=32:fontcolor=0xf5f2ea:x=(w-text_w)/2:y={ALTO - MARGEN + 30}")
            else:
                entrada = ["-f", "lavfi", "-i", f"color=c=0x1f2a25:s={ANCHO}x{ALTO}"]
                filtro = f"{comun}:fontsize=44:fontcolor=0xf5f2ea:line_spacing=16:x=(w-text_w)/2:y=(h-text_h)/2"
            filtro += f",fade=t=in:st=0:d=0.3,fade=t=out:st={segundos - 0.3}:d=0.3,format=yuv420p"
            subprocess.run([ffmpeg, "-y", "-loglevel", "error", *entrada, "-t", str(segundos), "-r", "30", "-vf",
                            filtro, "-c:v", "libx264", "-crf", "23", f"p{i}.mp4"], cwd=carpeta, check=True)
            partes.append(f"file 'p{i}.mp4'")
        (carpeta / "lista.txt").write_text("\n".join(partes), encoding="utf-8")
        SALIDA.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "lista.txt", "-c",
                        "copy", "-movflags", "+faststart", str(SALIDA)], cwd=carpeta, check=True)
    print(f"{SALIDA.relative_to(RAIZ)}: {sum(s for _, s, _ in ESCENAS)} s, {SALIDA.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
