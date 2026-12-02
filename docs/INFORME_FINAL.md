# Informe final · PULSE AI Enterprise

29-11-2026 · rama `pulse-producto` · equipo **El problema siempre fue el punto y coma**.

## 1. Resumen ejecutivo

PULSE AI es inteligencia de cobranza preventiva y continuidad contractual. Importa las predicciones del cuaderno,
las verifica y organiza el trabajo de cuatro roles: el ejecutivo atiende su jornada con evidencia y Copilot, el
supervisor aprueba y redistribuye, gerencia ve cifras agregadas y el administrador gestiona accesos. Funciona en
un equipo, con datos ficticios para la demostración y datos reales en el entorno privado.

**No está listo para producción.** Para la presentación queda un bloqueo: el Copilot no se ha probado con un modelo
de lenguaje real (falta `.env`); funciona con reglas explícitas y así se muestra.

## 2. Estado inicial

Rama `pulse-producto` en `0e38733`: producto v18.1 con importador, bandeja, ficha, plan, propuestas, continuidad,
piloto e interfaz; 189 pruebas pasaban. Copia de seguridad en la rama local `respaldo/antes-enterprise`.

## 3. Funcionalidades conservadas

FastAPI, SQLite y PWA sin frameworks; importador y verificaciones v18.1; modelo y probabilidades sin cambios;
niveles; escenario sobre la próxima cuota; guiones y WhatsApp para copiar; piloto con pagos confirmados; modo
presentación; `cleanup.py`.

## 4 y 5. Problemas encontrados y corregidos

| Problema | Corrección |
|---|---|
| Usuarios elegidos en un selector: cualquiera podía ser cualquiera | Autenticación y autorización en el servidor |
| Todos veían toda la cartera | Contratos propios, de equipo o solo agregados |
| Reglas del reto repetidas en varios módulos | Sección única `reglas`, validada al arrancar |
| Fechas basadas en el reloj del equipo | Reloj operativo con simulación; registros separados por modo |
| El plan se recalculaba y podía asignar en el pasado | Plan persistente, sin fechas pasadas ni ampliar cupos |
| Reasignar no contaba lo ya atendido | Cuenta lo planificado y lo atendido |
| Editar una propuesta aprobada conservaba la aprobación | La anula |
| La entrega dependía de la plantilla | Se genera sin plantilla, con informe |
| La entrega fallaba en una instalación solo con datos ficticios | Usa la carpeta de la demo sin pisar la real |
| Promesas vencidas ya atendidas aparecían pendientes | Se marcan atendidas |
| Nota de gestión que sugería aprendizaje causal | Redacción sin causalidad |
| La cabecera no actualizaba la fecha al cambiar el reloj y se partía en anchos medianos | Corregido |
| Gerencia podía recibir datos por contrato | Solo herramientas y pantallas agregadas |

**Incidente durante el desarrollo:** la base real se migró mientras la aplicación anterior seguía abierta; en esa
ventana, intentar iniciar el piloto dio un error y no se guardó nada. Se resolvió reiniciando con la versión nueva,
donde iniciar el piloto se probó sobre una copia.

## 6. Nuevas funcionalidades

Acceso y sesiones; matriz de permisos; Mi jornada; Control de operaciones; Inteligencia de cartera;
Administración y auditoría; reloj operativo; nueve estados de propuesta; etapas de continuidad; seguimientos;
Copilot con permisos y consultas libres; ERP idempotente; simulador económico; historial de intervenciones;
identidad visual nueva; CI; documentación, presentación y borrador de video.

## 7. Archivos modificados

Desde `0e38733` hasta `e443010`: 135 archivos (50 nuevos, 74 modificados, 11 eliminados). Detalle:

```powershell
git diff --stat 0e38733 HEAD
```

## 8. Arquitectura

Ver [ARQUITECTURA.md](ARQUITECTURA.md).

## 9. Roles y permisos

Ver [ROLES.md](ROLES.md). Denegación por defecto; se aplica en el servidor y también a las herramientas del agente.

## 10. Resultados de pruebas

| Prueba | Resultado |
|---|---|
| `python -m pytest -q` | 276 pasan, 1 aviso de obsolescencia de la biblioteca de pruebas |
| Copia limpia del repositorio (`e443010`) | 276 pasan; importación demo y entrega demo correctas, con el entorno de Python ya instalado |
| [GitHub Actions](https://github.com/bel001/LosMigajeros/actions/runs/46334391480) (`5a005d8`, Linux, Python 3.14) | Instalación de dependencias desde cero correcta y 276 pasan. La instalación desde cero en Windows no se verificó |
| Recorrido en navegador (escritorio y 375 px), datos ficticios | Pantallas de los cuatro roles sin errores de JavaScript ni desborde horizontal |
| Flujo manual entre roles | Analizar → enviar → aprobar → registrar promesa → seguimiento; reasignar, continuidad, piloto, reloj, simulador y crear usuario |
| Base real, sobre una copia, mostrando solo códigos de estado | Cuatro roles sin errores 500, fichas de la jornada, análisis y consulta con reglas, piloto |

En la consola del navegador quedaron tres avisos de política de contenido (estilo en línea) de la primera carga;
no se repitieron ni se pudieron atribuir a la aplicación.

No hay pruebas automáticas de interfaz, de carga, en teléfono físico ni con usuarios.

## 11. Modelo de lenguaje

**Bloqueado.** `python -m app.agente` responde: «BLOQUEADO: no se puede probar un modelo real. No hay un modelo de
lenguaje configurado.» No hay resultados, tiempos ni herramientas de un modelo real. Probado solo con un servidor
simulado. Pasos en [AGENTE.md](AGENTE.md).

## 12. Capturas por rol (datos ficticios)

| Rol | Capturas |
|---|---|
| Ejecutivo | [jornada](capturas/01-jornada.jpg), [ficha](capturas/02-ficha.jpg), [evidencia](capturas/03-evidencia.jpg), [escenario](capturas/04-escenario.jpg), [Copilot](capturas/05-copilot.jpg), [registro](capturas/07-registro.jpg), [teléfono](capturas/12-telefono.jpg) |
| Supervisor | [aprobación](capturas/06-aprobacion.jpg), [operaciones](capturas/08-operaciones.jpg) |
| Gerente | [cartera](capturas/09-gerencia.jpg), [impacto](capturas/10-impacto.jpg) |
| Administrador | [permisos](capturas/11-permisos.jpg) |

## 13. Ejecución

Ver el [README](../README.md#instalar-y-probar-datos-ficticios).

## 14. CSV oficial

**Cumple la validación estructural.** Sobre los datos reales pasaron las 27 comprobaciones, incluidas el contraste
con el Excel oficial y con la plantilla; 492 filas; probabilidades copiadas sin redondear. El archivo y su informe
están en `datos_locales/`. El cuaderno declara la versión **candidata no certificada**.

## 15. Riesgos metodológicos pendientes

Modelo no certificado; aporte del GPS no concluyente; GPS sin reprocesar desde crudo (no hay comparación v18.2);
pruebas de fuga sin certificación; deterioro no validado contra terminaciones; ningún efecto de intervenir
demostrado; el tamaño del piloto no tiene cálculo de potencia.

## 16. Límites de producción

Identidad corporativa y segundo factor; HTTPS y servidor autorizado; auditoría inalterable; cifrado, respaldos y
retención; ERP real; concurrencia; revisión legal. Ver [SEGURIDAD.md](SEGURIDAD.md).

## 17. Privacidad

- Historial de la rama sin archivos de datos, bases, hojas, cuadernos, `.env` ni la carpeta local.
- Búsqueda de cifras privadas conocidas y de patrones de claves en lo versionado: sin hallazgos (solo una
  credencial ficticia de una prueba y la clave pública de las cuentas de demostración).
- Capturas, video y presentación solo con datos ficticios.
- La aplicación con datos reales no se abrió en el navegador de desarrollo; las comprobaciones imprimieron
  conteos, nombres de verificación y códigos de estado.
- Copia saneada del cuaderno (sin salidas ni direcciones privadas) solo en `datos_locales/modelo/`.
- El modelo de lenguaje está desactivado con datos reales.

La búsqueda es por patrones: antes de publicar conviene una revisión humana.

## 18. Cuando se anuncie la nueva regla

Ver [CAMBIO_DE_REGLA.md](CAMBIO_DE_REGLA.md). No se ha incorporado ni supuesto ningún cambio.

## 19. Checklist de presentación

Ver [PITCH.md](PITCH.md#checklist-de-presentación). Pendiente: narrar el video, ensayar, probar o descartar el
modelo de lenguaje.

## 20. Recomendación

Presentar **esta versión** con datos ficticios, diciendo que el Copilot usa reglas explícitas, salvo que la prueba
con un modelo real termine bien antes. No mostrar datos reales.

## Estado por componente

| Componente | Estado |
|---|---|
| Importación v18.1, CSV oficial, reglas, reloj | Implementado y probado |
| Autenticación, roles y permisos (uso local) | Implementado y probado |
| Jornada, ficha, plan, propuestas, continuidad, seguimientos | Implementado y probado |
| Operaciones, gerencia, administración | Implementado y probado |
| Copilot con reglas | Implementado y probado |
| Copilot con modelo de lenguaje | Implementado, pendiente de prueba (bloqueado por configuración) |
| Economía y simulador | Implementado y probado |
| Piloto B | Implementado y probado en código; sin resultados |
| Piloto A | Bloqueado por información externa |
| ERP | Parcial (sin ERP real) |
| Aprendizaje de intervenciones | Parcial (descriptivo) |
| GPS certificado y v18.2 | No implementado (requiere datos crudos y autorización) |
| Cambio de regla anunciado | Bloqueado por información externa |
| Video | Parcial (borrador sin narración) |
| Presentación | Implementado (HTML de 7 diapositivas; no es un archivo .pptx) |
| Pruebas con usuarios y teléfono físico | No implementado |
| Despliegue público | No implementado |
