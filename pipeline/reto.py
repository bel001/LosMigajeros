"""Reglas y validación de los entregables oficiales; no entrena modelos."""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd


ALIAS = {
    "codigo_cliente": ("codigo_cliente", "cli", "id_contrato", "contrato_id"),
    "n_cuota": ("n_cuota", "numero_cuota"),
    "fecha_vencimiento": ("fecha_vencimiento", "vence", "fecha_esperada"),
    "probabilidad": ("probabilidad", "p"),
}


def verificar_huellas(carpeta: Path, auditoria: dict, nombres: list[str]) -> None:
    """Comprueba integridad cuando la auditoría exportó SHA-256; no certifica el modelo."""
    huellas = auditoria.get("sha256_archivos", {})
    for nombre in nombres:
        archivo = carpeta / nombre
        if nombre in huellas and archivo.is_file():
            if hashlib.sha256(archivo.read_bytes()).hexdigest() != huellas[nombre]:
                raise ValueError(f"La huella SHA-256 de {nombre} no coincide con la auditoría")


def leer_csv(archivo: str | Path) -> pd.DataFrame:
    # No convertir códigos a números: podrían tener ceros a la izquierda.
    return pd.read_csv(archivo, dtype=str, keep_default_na=False, encoding="utf-8-sig")


def normalizar(tabla: pd.DataFrame) -> pd.DataFrame:
    tabla = tabla.copy()
    for destino, opciones in ALIAS.items():
        presentes = [c for c in opciones if c in tabla]
        if len(presentes) > 1:
            raise ValueError(f"Columnas ambiguas para {destino}; conserva una sola")
        if presentes:
            tabla = tabla.rename(columns={presentes[0]: destino})
    if "n_cuota" in tabla:
        # Algunas exportaciones escriben el número como decimal («50.0»). Solo se quita un «.0» final;
        # el resto del texto (por ejemplo ceros iniciales) se conserva tal cual.
        tabla["n_cuota"] = tabla["n_cuota"].astype(str).str.strip().str.replace(r"^(\d+)\.0+$", r"\1", regex=True)
    return tabla.reset_index(drop=True)


def requerir(tabla: pd.DataFrame, columnas: list[str]) -> None:
    if any(c not in tabla for c in columnas):
        raise ValueError(f"Faltan columnas obligatorias: {', '.join(columnas)}")
    if tabla[columnas].isna().any().any() or any(
        tabla[c].astype(str).str.strip().eq("").any() for c in columnas
    ):
        raise ValueError("Hay claves o valores obligatorios vacíos")


def probabilidades(tabla: pd.DataFrame) -> pd.Series:
    requerir(tabla, ["probabilidad"])
    p = pd.to_numeric(tabla["probabilidad"], errors="coerce")
    if not np.isfinite(p).all() or not p.between(0, 1).all():
        raise ValueError("Las probabilidades deben ser finitas y estar entre 0 y 1")
    return p


def claves_cuota(tabla: pd.DataFrame) -> list[str]:
    requerir(tabla, ["codigo_cliente"])
    if "n_cuota" in tabla:
        requerir(tabla, ["n_cuota"])
        return ["codigo_cliente", "n_cuota"]
    requerir(tabla, ["fecha_vencimiento"])
    return ["codigo_cliente", "fecha_vencimiento"]


def validar_unicos(tabla: pd.DataFrame, claves: list[str]) -> None:
    requerir(tabla, claves)
    if tabla.duplicated(claves).any():
        raise ValueError("Hay filas repetidas para la unidad de evaluación")


def validar_entrega_1(tabla: pd.DataFrame, plantilla: pd.DataFrame, cfg: dict) -> dict:
    regla = cfg["reto"]["entregable_1"]
    columnas = ["codigo_cliente", "fecha_corte", "probabilidad"]
    if list(tabla.columns) != columnas:
        raise ValueError("Entregable 1: columnas y orden deben ser " + ",".join(columnas))
    validar_unicos(tabla, ["codigo_cliente"])
    validar_unicos(plantilla, ["codigo_cliente"])
    if len(tabla) != regla["filas"] or len(plantilla) != regla["filas"]:
        raise ValueError(f"Entregable 1: se esperan {regla['filas']} contratos")
    if set(tabla["codigo_cliente"]) != set(plantilla["codigo_cliente"]):
        raise ValueError("Entregable 1: los códigos no coinciden con la plantilla")
    if not tabla["fecha_corte"].eq(regla["fecha_corte"]).all():
        raise ValueError("Entregable 1: fecha_corte incorrecta")
    probabilidades(tabla)
    return {"filas": len(tabla), "unidad": "contrato", "top_k": regla["top_k"],
            "formato_valido": True, "corte": regla["fecha_corte"]}


def preparar_entrega_2(
    predicciones: pd.DataFrame, plantilla: pd.DataFrame, cfg: dict
) -> tuple[pd.DataFrame, dict]:
    """Completa solo la probabilidad y conserva el orden y columnas de la plantilla.

    Se permite reutilizar predicciones por cuota del 1/11: la semana GPS nueva es
    opcional. Nunca convertir el score por contrato en dos scores por cuota.
    """
    regla = cfg["reto"]["entregable_2"]
    originales = list(plantilla.columns)
    base, pred = normalizar(plantilla), normalizar(predicciones)
    if "probabilidad" not in base:
        raise ValueError("La plantilla debe tener una columna probabilidad o p")
    claves = claves_cuota(base)
    validar_unicos(base, claves)
    validar_unicos(pred, claves)
    if len(base) != regla["filas"]:
        raise ValueError(f"Entregable 2: se esperan {regla['filas']} cuotas de la plantilla nueva")
    if not base.groupby("codigo_cliente").size().eq(regla["cuotas_por_cliente"]).all():
        raise ValueError("Entregable 2: se esperan dos cuotas por cliente")
    requerir(pred, ["fecha_vencimiento"])
    pred["probabilidad"] = probabilidades(pred)
    for tabla in [base, pred]:
        if "fecha_vencimiento" in tabla:
            fechas = pd.to_datetime(tabla["fecha_vencimiento"], errors="coerce")
            if fechas.isna().any():
                raise ValueError("Hay fechas de vencimiento inválidas")
            tabla["fecha_vencimiento"] = fechas.dt.strftime("%Y-%m-%d")
    columnas = list(dict.fromkeys(claves + ["fecha_vencimiento", "probabilidad"]))
    columnas += [c for c in ["fecha_max_datos", "fecha_corte"] if c in pred and c not in claves]
    unida = base[claves].merge(pred[columnas], on=claves, how="left", validate="one_to_one", sort=False)
    if unida["probabilidad"].isna().any():
        raise ValueError("Faltan predicciones por cuota de la plantilla; no se rellenan con cero")
    vencen = pd.to_datetime(unida["fecha_vencimiento"])
    if not vencen.between(pd.Timestamp(cfg["reto"]["vencimientos_desde"]),
                          pd.Timestamp(cfg["reto"]["vencimientos_hasta"])).all():
        raise ValueError("Las cuotas deben vencer del 2 al 15 de noviembre")
    if "fecha_vencimiento" in base and not base["fecha_vencimiento"].eq(
        unida["fecha_vencimiento"]
    ).all():
        raise ValueError("El vencimiento de la predicción no coincide con la plantilla")
    if "fecha_corte" in unida:
        cortes = pd.to_datetime(unida["fecha_corte"], errors="coerce")
        if cortes.isna().any() or (cortes >= pd.Timestamp(regla["fecha_corte"]) + pd.Timedelta(days=1)).any():
            raise ValueError("La predicción declara un corte posterior al autorizado")
    evidencia = "pendiente: falta fecha_max_datos por cuota"
    if "fecha_max_datos" in unida:
        fechas = pd.to_datetime(unida["fecha_max_datos"], errors="coerce")
        limite = pd.Timestamp(regla["fecha_corte"]) + pd.Timedelta(days=1)
        if fechas.isna().any() or (fechas >= vencen).any() or (fechas >= limite).any():
            raise ValueError("Fuga temporal: datos posteriores al corte o al vencimiento")
        evidencia = "fechas declaradas compatibles; verificar trazabilidad del entrenamiento"
    salida = plantilla.copy()
    prob_col = next(c for c in ALIAS["probabilidad"] if c in plantilla)
    salida[prob_col] = unida["probabilidad"].to_numpy()
    return salida[originales], {
        "filas": len(salida), "clientes": int(base["codigo_cliente"].nunique()),
        "unidad": "cuota", "formato_valido": True, "evidencia_temporal": evidencia,
        "top_k": regla["top_k"],
        "ranking_pendiente": regla["top_k"] is None or not regla["desempate_confirmado"],
        "elegibilidad": "se conserva exactamente el universo prefiltrado de la plantilla",
    }


def auditoria_temporal_entrega_2(
    predicciones: pd.DataFrame, plantilla: pd.DataFrame, cfg: dict
) -> pd.DataFrame:
    """Auditoría local por cuota; las fechas declaradas no prueban la procedencia.

    Se guarda junto a las salidas privadas, nunca dentro del frontend ni del CSV
    que se entrega al reto.
    """
    base, pred = normalizar(plantilla), normalizar(predicciones)
    claves = claves_cuota(base)
    requerir(base, ["fecha_vencimiento"])
    requerir(pred, ["fecha_vencimiento"])
    extras = [c for c in ("fecha_max_datos", "fecha_corte") if c in pred]
    campos_pred = list(dict.fromkeys([*claves, "fecha_vencimiento", *extras]))
    pred_temporal = pred[campos_pred].copy()
    if "fecha_vencimiento" not in claves:
        pred_temporal = pred_temporal.rename(columns={"fecha_vencimiento": "fecha_vencimiento_prediccion"})
    auditoria = base[claves].copy()
    auditoria["fecha_vencimiento_plantilla"] = base["fecha_vencimiento"].to_numpy()
    auditoria = auditoria.merge(
        pred_temporal, on=claves, how="left", validate="one_to_one", sort=False,
    )
    vencimiento = pd.to_datetime(auditoria["fecha_vencimiento_plantilla"], errors="coerce")
    fin_corte = pd.Timestamp(cfg["reto"]["entregable_2"]["fecha_corte"]) + pd.Timedelta(days=1)
    limite = vencimiento.where(vencimiento < fin_corte, fin_corte)
    auditoria["limite_temporal_exclusivo"] = limite.dt.strftime("%Y-%m-%d")
    if "fecha_max_datos" in auditoria:
        fecha_max = pd.to_datetime(auditoria["fecha_max_datos"], errors="coerce")
        auditoria["fecha_max_datos"] = fecha_max.dt.strftime("%Y-%m-%d")
        compatible = fecha_max.notna() & (fecha_max < vencimiento) & (fecha_max < fin_corte)
        auditoria["estado_temporal"] = compatible.map({True: "fecha_declarada_compatible", False: "revisar_fecha_declarada"})
    else:
        auditoria["fecha_max_datos"] = ""
        auditoria["estado_temporal"] = "sin_fecha_max_datos"
    if "fecha_corte" in auditoria:
        auditoria["fecha_corte"] = auditoria["fecha_corte"].fillna("")
    return auditoria


def ranking_contratos(tabla: pd.DataFrame, k: int) -> pd.DataFrame:
    validar_unicos(tabla, ["codigo_cliente"])
    t = tabla.assign(probabilidad=probabilidades(tabla))
    return t.sort_values(["probabilidad", "codigo_cliente"], ascending=[False, True]).head(k)


def recall_oficial_contratos(tabla: pd.DataFrame, cfg: dict) -> float | None:
    requerir(tabla, ["evento"])
    y = pd.to_numeric(tabla["evento"], errors="coerce")
    if not y.isin([0, 1]).all():
        raise ValueError("Se necesitan etiquetas completas (0 o 1) del universo oficial")
    t = tabla.assign(evento=y)
    total = int(y.sum())
    return float(ranking_contratos(t, cfg["reto"]["entregable_1"]["top_k"])["evento"].sum() / total) if total else None


def recall_oficial_cuotas(tabla: pd.DataFrame, cfg: dict) -> float | None:
    """No asumir redondeo/desempate de contratos para la nueva unidad cuota.

    Tras confirmarlo, configurar top_k y desempate_confirmado. Dentro de un
    mismo cliente se usa la clave de cuota ascendente; validar esto con el sponsor.
    """
    regla = cfg["reto"]["entregable_2"]
    if regla["top_k"] is None or not regla["desempate_confirmado"]:
        raise ValueError("Falta confirmar el cupo y desempate oficial para las 702 cuotas")
    claves = claves_cuota(tabla)
    validar_unicos(tabla, claves)
    requerir(tabla, ["evento"])
    y = pd.to_numeric(tabla["evento"], errors="coerce")
    if len(tabla) != regla["filas"] or not y.isin([0, 1]).all():
        raise ValueError("Se necesitan etiquetas completas para todas las cuotas oficiales")
    t = tabla.assign(probabilidad=probabilidades(tabla), evento=y)
    t = t.sort_values(["probabilidad"] + claves, ascending=[False] + [True] * len(claves))
    total = int(y.sum())
    return float(t.head(regla["top_k"])["evento"].sum() / total) if total else None


def etiquetar_cuotas(cuotas: pd.DataFrame, cfg: dict, observado_hasta: str) -> pd.Series:
    """Etiqueta ex post; fecha_pago debe ser la fecha en que se COMPLETÓ la cuota.

    Refinanciada sin pago completo queda sin etiqueta: no equivale a impaga.
    No usar estas etiquetas como features o para volver a entrenar el corte final.
    """
    requerir(cuotas, ["fecha_vencimiento", "estado"])
    if "fecha_pago_completo" not in cuotas:
        raise ValueError("Falta fecha_pago_completo (no la fecha de un abono parcial)")
    fin = pd.Timestamp(cfg["reto"]["observar_impagas_hasta"])
    if pd.Timestamp(observado_hasta) < fin:
        raise ValueError("No se pueden evaluar impagas sin observar hasta el 30/11")
    vence = pd.to_datetime(cuotas["fecha_vencimiento"], errors="raise")
    pago = pd.to_datetime(cuotas["fecha_pago_completo"].replace("", None), errors="raise")
    pago_al_fin = pago.notna() & (pago < fin + pd.Timedelta(days=1))
    atraso = (pago.dt.normalize() - vence.dt.normalize()).dt.days
    evento = ((pago_al_fin & (atraso >= cfg["reto"]["umbral_dias_atraso"])) | ~pago_al_fin).astype("Int64")
    refinanciada = cuotas["estado"].str.strip().str.casefold().eq("refinanciada")
    evento.loc[refinanciada & ~pago_al_fin] = pd.NA
    return evento


def ventana_gps_nueva(cfg: dict, desde: str, hasta: str) -> tuple[str, str]:
    """Valida el intervalo permitido antes de cualquier consulta a la API GPS."""
    regla = cfg["reto"]["gps_nuevo"]
    inicio, fin = pd.Timestamp(desde), pd.Timestamp(hasta)
    if not pd.Timestamp(regla["desde"]) <= inicio <= fin <= pd.Timestamp(regla["hasta"]):
        raise ValueError("Consultar solo la semana nueva del 2 al 8/11; reutilizar la caché anterior")
    return inicio.date().isoformat(), fin.date().isoformat()
