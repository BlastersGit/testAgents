# Requisitos de MiniFTP

## Objetivo

Desarrollar una aplicación educativa cliente-servidor denominada MiniFTP para
practicar el uso de sockets TCP en Python. MiniFTP no implementa el protocolo
FTP estándar.

## Requisitos funcionales

1. El servidor ofrecerá archivos de ejemplo guardados en
   `servidor_archivos/`.
2. El cliente podrá conectarse al servidor, consultar los archivos disponibles,
   seleccionar uno y descargarlo en `descargas/`.
3. La aplicación se utilizará en `localhost` y atenderá a un único cliente a la
   vez.
4. El servidor solo permitirá acceder a los archivos de ejemplo del proyecto;
   no se aceptarán rutas arbitrarias ni acceso a archivos fuera del directorio
   de origen.
5. El conjunto de ejemplos incluirá un archivo de texto, uno binario, uno
   vacío y uno cuyo nombre contenga espacios.

## Requisitos técnicos y límites

- Implementación en Python usando exclusivamente su biblioteca estándar.
- Comunicación mediante sockets TCP.
- Sin FTP real, FTPS, acceso remoto ni hilos.
- El protocolo de aplicación será educativo y propio; sus mensajes y su
  encuadre deberán definirse antes de implementar cliente y servidor.
- La implementación deberá manejar de forma explícita errores, desconexiones y
  cierre de sockets. No se asumirá que una llamada a `recv` recibe un mensaje
  completo.
- Las descargas locales se guardarán en `descargas/`, cuyo contenido no se
  versionará.
- Las pruebas del proyecto se ubicarán en `tests/`.
- No incluir credenciales, secretos ni archivos de prueba ajenos al proyecto.

## Fuera de alcance

- Compatibilidad con el protocolo FTP estándar.
- Conexiones desde otros equipos o redes.
- Varios clientes simultáneos o concurrencia mediante hilos.
- Acceso a archivos distintos de los ejemplos del proyecto.
- Implementación del código en esta fase de preparación de estructura.
