# Instrucciones de Copilot

## Contexto del proyecto

MiniFTP es un proyecto educativo de Servicios y Procesos (RA3), desarrollado
con Python y sockets TCP. Tiene arquitectura cliente-servidor: el servidor
ofrece archivos de ejemplo ubicados en `servidor_archivos/`; el cliente podrá
consultar el listado, elegir un archivo y descargarlo en `descargas/`.

La aplicación se ejecutará únicamente en `localhost` y atenderá a un solo
cliente a la vez. MiniFTP usa un protocolo educativo propio sobre TCP; no
implementa FTP estándar. No se permite el acceso remoto ni el uso de hilos o
dependencias externas: utiliza exclusivamente la biblioteca estándar de
Python.

## Normas generales

- Responde en español y conserva el estilo existente.
- Antes de cambiar archivos, revisa el código, `docs/requisitos.md`, esta guía y
  las instrucciones de ejecución de `README.md`.
- No inventes requisitos ni detalles del protocolo. Si un aspecto no está
  definido y afecta al comportamiento o al diseño, pide aclaración.
- Mantén los cambios pequeños y compatibles con Python. No añadas dependencias
  externas.
- El servidor solo debe ofrecer los archivos de ejemplo del proyecto. Valida
  nombres y rutas para impedir el acceso fuera de `servidor_archivos/`; no
  aceptes rutas arbitrarias del cliente.
- Gestiona explícitamente los errores, las desconexiones y el cierre de
  sockets. TCP es un flujo: no supongas que una llamada a `recv` equivale a un
  mensaje completo; usa el encuadre acordado.
- No implementes FTP real, FTPS, acceso remoto, varios clientes simultáneos ni
  concurrencia mediante hilos.
- Usa solo archivos de ejemplo del proyecto y no registres secretos ni
  contenido privado de archivos.
- Añade pruebas enfocadas para el comportamiento nuevo o corregido y ejecuta
  las comprobaciones disponibles. Indica con precisión qué se ejecutó.
- Actualiza la documentación cuando cambien las instrucciones de uso o el
  comportamiento observable.
- No prepares commits ni publiques cambios. Solo el agente de GitHub podrá
  hacerlo y únicamente con autorización explícita.
