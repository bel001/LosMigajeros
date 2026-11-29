"""Cliente de un modelo de lenguaje con llamadas a funciones: Ollama local o una API compatible.

Es el ÚNICO archivo de la aplicación que abre conexiones salientes. Se configura con variables de entorno o `.env`
(nunca en git):

    PULSE_LLM_PROVEEDOR = ollama | api        (vacío = sin LLM)
    PULSE_LLM_MODELO    = nombre del modelo
    PULSE_LLM_URL       = ollama: http://127.0.0.1:11434 · api: https://…/v1  (estilo "chat completions")
    PULSE_LLM_CLAVE     = clave de la API (solo para "api")

El orquestador solo lo usa con datos ficticios.
"""
from __future__ import annotations

import json
import os
import urllib.request
from urllib.parse import urlsplit

from app import RAIZ

LOCALES = ("127.0.0.1", "localhost", "::1")


class ErrorLLM(Exception):
    pass


def _entorno() -> dict[str, str]:
    valores = {}
    archivo = RAIZ / ".env"
    if archivo.is_file():
        for linea in archivo.read_text(encoding="utf-8").splitlines():
            clave, igual, valor = linea.partition("=")
            if igual and clave.strip().startswith("PULSE_LLM_"):
                valores[clave.strip()] = valor.strip().strip('"').strip("'")
    valores.update({k: v for k, v in os.environ.items() if k.startswith("PULSE_LLM_")})
    return valores


def configuracion() -> dict | None:
    """None si no hay LLM configurado. Lanza ErrorLLM si la configuración no es segura."""
    e = _entorno()
    proveedor = e.get("PULSE_LLM_PROVEEDOR", "").lower()
    if not proveedor:
        return None
    modelo = e.get("PULSE_LLM_MODELO", "")
    if proveedor not in ("ollama", "api") or not modelo:
        raise ErrorLLM("Configuración incompleta: proveedor 'ollama' o 'api' y PULSE_LLM_MODELO.")
    url = e.get("PULSE_LLM_URL", "http://127.0.0.1:11434" if proveedor == "ollama" else "").rstrip("/")
    partes = urlsplit(url)
    if proveedor == "ollama" and partes.hostname not in LOCALES:
        raise ErrorLLM("El modo Ollama solo se conecta a este equipo.")
    if proveedor == "api" and (partes.scheme != "https" or not e.get("PULSE_LLM_CLAVE")):
        raise ErrorLLM("El modo API necesita una URL https y PULSE_LLM_CLAVE.")
    return {"proveedor": proveedor, "modelo": modelo, "url": url, "clave": e.get("PULSE_LLM_CLAVE"),
            "espera": float(e.get("PULSE_LLM_ESPERA", "120"))}


class _SinRedirecciones(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # una redirección no puede llevar la clave a otro sitio
        return None


def enviar_http(url: str, cuerpo: dict, cabeceras: dict, espera: float) -> dict:
    peticion = urllib.request.Request(url, data=json.dumps(cuerpo).encode("utf-8"), headers=cabeceras, method="POST")
    abridor = urllib.request.build_opener(_SinRedirecciones())
    with abridor.open(peticion, timeout=espera) as respuesta:
        return json.loads(respuesta.read(2_000_000))


class Cliente:
    def __init__(self, cfg: dict, transporte=enviar_http):
        self.cfg, self.transporte = cfg, transporte

    def chat(self, mensajes: list[dict], herramientas: list[dict]) -> tuple[dict, list[dict]]:
        """Devuelve (mensaje del asistente tal cual, [{id, nombre, argumentos}])."""
        c = self.cfg
        cabeceras = {"Content-Type": "application/json", "User-Agent": "pulse-copilot"}
        cuerpo = {"model": c["modelo"], "messages": mensajes, "tools": herramientas}
        if c["proveedor"] == "ollama":
            url, cuerpo = f"{c['url']}/api/chat", {**cuerpo, "stream": False, "options": {"temperature": 0}}
        else:
            url, cuerpo = f"{c['url']}/chat/completions", {**cuerpo, "temperature": 0}
            cabeceras["Authorization"] = f"Bearer {c['clave']}"
        try:
            datos = self.transporte(url, cuerpo, cabeceras, c["espera"])
            mensaje = datos["message"] if c["proveedor"] == "ollama" else datos["choices"][0]["message"]
            llamadas = []
            for llamada in mensaje.get("tool_calls") or []:
                funcion = llamada["function"]
                argumentos = funcion.get("arguments") or {}
                if isinstance(argumentos, str):
                    argumentos = json.loads(argumentos or "{}")
                llamadas.append({"id": llamada.get("id"), "nombre": funcion["name"], "argumentos": argumentos})
        except Exception as error:  # red, formato o JSON: el orquestador pasa al modo sin LLM
            raise ErrorLLM(type(error).__name__) from error
        return mensaje, llamadas

    def respuesta_de_herramienta(self, llamada: dict, resultado: dict) -> dict:
        contenido = json.dumps(resultado, ensure_ascii=False)
        if self.cfg["proveedor"] == "ollama":
            return {"role": "tool", "tool_name": llamada["nombre"], "content": contenido}
        return {"role": "tool", "tool_call_id": llamada["id"], "content": contenido}
