"""Prepara CSV locales de Millennium desde salidas entrenadas, sin reentrenar.

    python -m pipeline.entregas --plantilla-e2 datos_locales/plantilla_nueva.csv
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from pipeline import cargar_config, ruta
from pipeline.reto import (
    auditoria_temporal_entrega_2,
    leer_csv,
    preparar_entrega_2,
    validar_entrega_1,
    verificar_huellas,
)


def preparar(cfg: dict, desde: Path, salida: Path, plantilla_e2: Path,
             predicciones_e2: Path | None = None) -> dict:
    entrega = leer_csv(desde / "entrega.csv")
    auditoria = json.loads((desde / "auditoria_final.json").read_text(encoding="utf-8-sig"))
    verificar_huellas(desde, auditoria, ["entrega.csv", "prediccion_por_cuota.csv"])
    corte = cfg["reto"]["entregable_1"]["fecha_corte"]
    if auditoria.get("regla_activa", {}).get("corte_final", corte) != corte:
        raise ValueError("La auditoría no corresponde al corte del Entregable 1")
    plantilla_1 = ruta(cfg["reto"]["entregable_1"]["plantilla"])
    informe = {"entregable_1": validar_entrega_1(entrega, leer_csv(plantilla_1), cfg)}
    resultados_2 = None
    salida.mkdir(parents=True, exist_ok=True)
    if plantilla_e2.is_file():
        archivo = predicciones_e2 or desde / "prediccion_por_cuota.csv"
        predicciones = leer_csv(archivo)
        plantilla = leer_csv(plantilla_e2)
        resultados_2, informe["entregable_2"] = preparar_entrega_2(predicciones, plantilla, cfg)
        informe["entregable_2"]["sha256_predicciones"] = hashlib.sha256(archivo.read_bytes()).hexdigest()
        informe["entregable_2"]["sha256_plantilla"] = hashlib.sha256(plantilla_e2.read_bytes()).hexdigest()
        informe["entregable_2"]["estado"] = "preparado_revisar_trazabilidad"
        auditoria_temporal = auditoria_temporal_entrega_2(predicciones, plantilla, cfg)
        archivo_auditoria = salida / "auditoria_temporal_2.csv"
        auditoria_temporal.to_csv(archivo_auditoria, index=False)
        informe["entregable_2"]["auditoria_temporal_local"] = {
            "archivo": archivo_auditoria.name,
            "sha256": hashlib.sha256(archivo_auditoria.read_bytes()).hexdigest(),
            "filas": len(auditoria_temporal),
            "sin_fecha_max_datos": int(auditoria_temporal["estado_temporal"].eq("sin_fecha_max_datos").sum()),
            "fechas_declaradas_compatibles": int(auditoria_temporal["estado_temporal"].eq("fecha_declarada_compatible").sum()),
            "advertencia": "Una fecha declarada compatible no certifica qué datos incorporó el entrenamiento.",
        }
    else:
        informe["entregable_2"] = {"estado": "pendiente_plantilla", "filas_esperadas": cfg["reto"]["entregable_2"]["filas"],
                                   "motivo": "Falta la plantilla nueva de 702 cuotas; no se deriva de los 492 contratos"}
    informe["entregable_1"].update(estado="formato_validado_revisar_trazabilidad",
                                     gps_origen=auditoria.get("gps_origen", "no informado"),
                                     sha256_predicciones=hashlib.sha256((desde / "entrega.csv").read_bytes()).hexdigest())
    informe["limites"] = ["No se evaluó el resultado oficial de noviembre: faltan etiquetas finales",
                          "El formato válido no demuestra ausencia de fuga temporal en el entrenamiento",
                          "Confirmar redondeo y desempate del Entregable 2; no extrapolar la regla del Entregable 1",
                          "Entregable 2: reutiliza las probabilidades por cuota del corte del 1/11. La semana nueva de GPS "
                          "(2 al 8/11) quedó descargada solo en parte y no se incorporó al modelo ni a los scores"]
    if resultados_2 is None and (salida / "entregable_2.csv").exists():
        raise ValueError("Hay un Entregable 2 previo; usa otra carpeta para evitar confundir versiones")
    entrega.to_csv(salida / "entregable_1.csv", index=False)
    if resultados_2 is not None:
        resultados_2.to_csv(salida / "entregable_2.csv", index=False, float_format="%.17g")
    (salida / "validacion.json").write_text(json.dumps(informe, ensure_ascii=False, indent=2), encoding="utf-8")
    return informe


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config_reto.yaml")
    parser.add_argument("--desde", type=Path)
    parser.add_argument("--salida", type=Path)
    parser.add_argument("--plantilla-e2", type=Path)
    parser.add_argument("--predicciones-e2", type=Path)
    parser.add_argument("--exigir-completos", action="store_true")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cfg = cargar_config(args.config)
    try:
        informe = preparar(cfg, args.desde or ruta(cfg["datos"]["carpeta_resultados"]),
                           args.salida or ruta(cfg["salidas"]["carpeta"]) / "entregas",
                           args.plantilla_e2 or ruta(cfg["reto"]["entregable_2"]["plantilla"]), args.predicciones_e2)
    except (ValueError, OSError) as error:
        print(f"No se pudo preparar la entrega: {error}", file=sys.stderr)
        return 1
    print(json.dumps(informe, ensure_ascii=False, indent=2))
    return 2 if args.exigir_completos and informe["entregable_2"]["estado"] == "pendiente_plantilla" else 0


if __name__ == "__main__":
    raise SystemExit(main())
