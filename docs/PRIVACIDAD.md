# Datos privados

Los datos de Millennium son confidenciales, aunque estén anonimizados.

## Dos entornos

| | Demostración pública | Privado |
|---|---|---|
| Datos | Solo ficticios (`--demo`) | Reales, importados en un equipo autorizado |
| Cuentas | Ficticias, con acceso rápido | Creadas por el equipo; sin acceso rápido |
| Modelo de lenguaje | Opcional | **Desactivado** |
| Capturas y video | Permitidos, con la franja DATOS FICTICIOS | No se toman |

## Qué nunca entra a git

Excel original, CSV del cuaderno, resúmenes o registros GPS, bases SQLite, `.env`, credenciales, predicciones
individuales o fuera de muestra, cuadernos y capturas con datos reales. Todo vive en `datos_locales/`, excluido por
`.gitignore`; `tests/test_repositorio.py` falla si git versiona un archivo de datos.

Antes de cada commit:

```powershell
git status
```

## Qué guarda la aplicación

- Códigos anonimizados, cuotas, probabilidades, resumen semanal sin ubicaciones y el trabajo del equipo.
- Del comentario del Excel, solo si dice «Refinanciada».
- No guarda coordenadas, nombres, teléfonos ni documentos; los archivos con esas columnas se rechazan.
- Las notas rechazan secuencias largas de dígitos y correos.
- No intenta identificar clientes ni reconstruir domicilios o rutinas.

## Borrado al cierre del reto

1. Detener la app (Ctrl+C).
2. Revisar qué se borraría:

```powershell
python cleanup.py --simular
```

3. Borrar (pide escribir BORRAR):

```powershell
python cleanup.py
```

4. Borrar a mano, porque están fuera del proyecto: descargas del cuaderno y del Excel, el *Output* y los datos
   privados en Kaggle, la papelera, correos, chats y copias en la nube. Revocar las claves de API usadas.

El borrado es normal (no sobrescribe el disco). En un equipo compartido, usar disco cifrado.
