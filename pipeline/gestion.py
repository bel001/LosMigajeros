"""Bandeja operativa por cliente construida desde scores independientes por cuota."""
from __future__ import annotations

from datetime import date

import pandas as pd

from pipeline.reto import claves_cuota, normalizar, probabilidades, requerir, validar_unicos


def construir_bandeja_cuotas(predicciones: pd.DataFrame, cfg: dict, evidencia_temporal: str) -> dict:
    """Agrupa las cuotas para evitar contactos duplicados sin alterar el CSV evaluado.

    El orden de la bandeja es operativo (mayor score por cliente); no reemplaza
    el ranking oficial, que sigue siendo por cuota.
    """
    tabla = normalizar(predicciones)
    claves = claves_cuota(tabla)
    requerir(tabla, ["fecha_vencimiento", "probabilidad"])
    validar_unicos(tabla, claves)
    if len(tabla) != cfg["reto"]["entregable_2"]["filas"]:
        raise ValueError("La bandeja requiere las 702 cuotas preparadas")

    tabla["probabilidad"] = probabilidades(tabla)
    fechas = pd.to_datetime(tabla["fecha_vencimiento"], errors="coerce")
    if fechas.isna().any():
        raise ValueError("La bandeja contiene vencimientos inválidos")
    tabla["fecha_vencimiento"] = fechas.dt.strftime("%Y-%m-%d")
    conteo = tabla.groupby("codigo_cliente").size()
    if not conteo.eq(cfg["reto"]["entregable_2"]["cuotas_por_cliente"]).all():
        raise ValueError("La bandeja requiere dos cuotas por cliente")

    grupos: list[dict] = []
    for cliente, cuotas in tabla.groupby("codigo_cliente", sort=False):
        cuotas = cuotas.sort_values("fecha_vencimiento", kind="stable")
        items = []
        for _, cuota in cuotas.iterrows():
            item = {
                "fecha_vencimiento": cuota["fecha_vencimiento"],
                "probabilidad": float(cuota["probabilidad"]),
            }
            if "n_cuota" in cuotas:
                item["n_cuota"] = str(cuota["n_cuota"])
            items.append(item)
        grupos.append({
            "codigo_cliente": str(cliente),
            "probabilidad_maxima": max(item["probabilidad"] for item in items),
            "cuotas": items,
        })

    # Solo prioriza tareas de contacto. Las 702 probabilidades no se agregan ni alteran.
    grupos.sort(key=lambda grupo: (-grupo["probabilidad_maxima"], grupo["codigo_cliente"]))
    for posicion, grupo in enumerate(grupos, start=1):
        grupo["prioridad_gestion"] = posicion
        grupo["accion_sugerida"] = "Revisar ambas cuotas y acordar próximos pasos con la persona."

    return {
        "estado": "listo",
        "unidad_prediccion": "cuota",
        "unidad_gestion": "cliente",
        "filas_cuota": len(tabla),
        "clientes": len(grupos),
        "cuotas_por_cliente": cfg["reto"]["entregable_2"]["cuotas_por_cliente"],
        "evidencia_temporal": evidencia_temporal,
        "nota_ranking": "El mayor score ordena la tarea agrupada; no cambia las probabilidades ni el ranking oficial por cuota.",
        "items": grupos,
    }


def borrador_contacto(gestiones: dict, codigo_cliente: str) -> dict:
    """Prepara un texto sin enviarlo ni inferir datos personales o motivos."""
    grupo = next((item for item in gestiones["items"] if item["codigo_cliente"] == codigo_cliente), None)
    if grupo is None:
        raise KeyError(codigo_cliente)
    fechas = [
        f"{fecha.day}/{fecha.month}"
        for fecha in (date.fromisoformat(cuota["fecha_vencimiento"]) for cuota in grupo["cuotas"])
    ]
    listado = " y ".join(fechas)
    texto = (
        f"Hola, queremos revisar contigo las cuotas con vencimiento el {listado}. "
        "¿Te parece si conversamos para encontrar una fecha de pago que se ajuste a tu situación?"
    )
    return {
        "codigo_cliente": codigo_cliente,
        "cuotas": grupo["cuotas"],
        "borrador": texto,
        "envio_automatico": False,
        "revision_humana_requerida": True,
        "limite": "Texto genérico: revisar el contexto del cliente antes de usarlo; el score no explica por sí solo el motivo de pago.",
    }
