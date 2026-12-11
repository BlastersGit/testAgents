# Arquitectura y plan de implementación de MiniFTP

## Requisitos confirmados

- Aplicación educativa cliente-servidor en Python, usando solo la biblioteca estándar.
- Comunicación mediante sockets TCP exclusivamente en `localhost`.
- Un único cliente atendido a la vez; sin hilos ni acceso remoto.
- El servidor ofrece únicamente archivos de ejemplo de `servidor_archivos/`.
- El cliente lista, permite seleccionar y descargar archivos en `descargas/`.
- Deben manejarse errores, desconexiones y el encuadre del flujo TCP.
- No se permite FTP estándar. No se debe acceder a rutas arbitrarias ni sobrescribir una descarga sin autorización.

## Decisiones adoptadas para la primera versión

1. **Puerto:** `127.0.0.1:5000`.
2. **Formato de control:** líneas UTF-8 terminadas en `\n`, con un máximo de 4096 bytes por línea.
3. **Bloque de transferencia:** 64 KiB.
4. **Tamaño de archivo:** se transmite en bloques sin cargar el archivo entero en memoria. El tamaño del protocolo debe caber en un entero decimal de hasta `2^63 - 1` bytes; no hay un límite de aplicación inferior.
5. **Colisiones en descargas:** si el destino ya existe, no sobrescribir por defecto. Preguntar al usuario; si autoriza, reemplazar solo tras completar la descarga. Si cancela, conservar el archivo actual.
6. **Conexiones adicionales:** el servidor atiende una sola sesión activa y usa una cola TCP de longitud 1; las conexiones pendientes no se procesan hasta que termine la sesión activa.

## Arquitectura

### Archivos previstos

- `servidor.py`: inicia el servidor, acepta una conexión cada vez, procesa peticiones y sirve archivos permitidos.
- `cliente.py`: conecta con el servidor, muestra el listado numerado, recoge la selección y guarda la descarga.
- `protocolo.py`: define el formato común de mensajes y las operaciones para leer líneas y recibir una cantidad exacta de bytes.
- `tests/test_protocolo.py`: prueba el encuadre, los mensajes fragmentados y los datos binarios.
- `tests/test_servidor.py`: prueba el listado, las solicitudes válidas y el rechazo de nombres o rutas prohibidos.
- `tests/test_cliente.py`: prueba la selección, la escritura en descargas y el tratamiento de errores y colisiones.

### Responsabilidades

**Servidor**

- Asociar el socket a `127.0.0.1` y escuchar conexiones.
- Procesar las peticiones del cliente secuencialmente; no crear hilos.
- Listar de forma determinista los archivos regulares directamente disponibles en `servidor_archivos/`.
- Validar cada nombre solicitado y abrir únicamente archivos dentro del directorio autorizado.
- Enviar respuestas de control y datos binarios en bloques.
- Cerrar la conexión y los archivos ante errores o desconexiones.

**Cliente**

- Conectar con el servidor y solicitar el listado.
- Mostrar los nombres con índices locales para la selección. La selección numérica no se envía al servidor: se envía el nombre exacto recibido en el listado.
- Validar la selección y gestionar los errores del protocolo.
- Descargar en bloques a un archivo temporal dentro de `descargas/`.
- Publicar el archivo final solo cuando se hayan recibido todos los bytes. Si la transferencia falla, eliminar el temporal y conservar cualquier descarga anterior.

**Protocolo compartido**

- Construir y analizar mensajes de control.
- Leer líneas completas sin asumir que una llamada a `recv` coincide con una línea.
- Mantener en búfer los bytes sobrantes recibidos junto con una línea.
- Leer exactamente el número de bytes indicado para cada archivo.

## Protocolo TCP propuesto

Un único socket TCP transporta, en orden, peticiones, respuestas y contenido. Cliente y servidor procesan una petición y su respuesta antes de pasar a la siguiente. Los comandos de control son líneas UTF-8; el contenido de un archivo se trata como bytes sin decodificar.

Los comandos y códigos siguientes definen la primera versión del protocolo.

### Peticiones

| Formato | Significado |
| --- | --- |
| `LIST\n` | Solicitar el listado de archivos permitidos. |
| `GET <nombre>\n` | Solicitar el archivo cuyo nombre es el resto de la línea. Puede contener espacios. |
| `QUIT\n` | Cerrar la sesión ordenadamente. |

Los nombres no pueden contener `\r` ni `\n`. `GET` se analiza separando el comando de control del resto de la línea una sola vez, para admitir espacios en el nombre.

### Respuestas

**Listado correcto**

```text
OK LIST <cantidad>\n
<nombre 1>\n
<nombre 2>\n
...
```

Después de la cabecera se envían exactamente `<cantidad>` nombres, cada uno en una línea UTF-8. El cliente los muestra numerados localmente. El conteo permite saber dónde termina el listado.

**Descarga correcta**

```text
OK FILE <tamaño_en_bytes>\n
<exactamente tamaño_en_bytes bytes de contenido>
```

El tamaño es un entero decimal no negativo. Tras leer la cabecera, el cliente consume exactamente esa cantidad de bytes y los escribe por bloques. Si el tamaño es cero, la descarga es válida y no hay bytes de cuerpo. Una vez consumido el cuerpo, el cliente puede enviar la siguiente petición por la misma conexión.

**Cierre correcto**

```text
OK BYE\n
```

### Errores

Los errores se envían como una sola línea, sin cuerpo:

```text
ERR <código>\n
```

Códigos propuestos:

- `BAD_REQUEST`: petición mal formada.
- `BAD_COMMAND`: comando desconocido.
- `NOT_FOUND`: nombre bien formado, pero archivo inexistente.
- `NOT_ALLOWED`: nombre o ruta fuera de lo permitido.
- `IO_ERROR`: error de lectura o acceso en el servidor.
- `TOO_LARGE`: tamaño superior al límite representable de `2^63 - 1` bytes.

Los mensajes no deben incluir rutas locales ni detalles internos. El cliente traduce los códigos a mensajes comprensibles. Antes de empezar un cuerpo, el servidor puede responder con `ERR`; si la conexión se corta después de `OK FILE`, el cliente lo reconoce como transferencia incompleta por no haber recibido el tamaño anunciado.

### Ejemplo de intercambio

```text
Cliente -> Servidor: LIST\n
Servidor -> Cliente: OK LIST 4\n
Servidor -> Cliente: ejemplo_binario.bin\n
Servidor -> Cliente: ejemplo con espacios.txt\n
Servidor -> Cliente: ejemplo_texto.txt\n
Servidor -> Cliente: ejemplo_vacio.txt\n

Cliente -> Servidor: GET ejemplo_binario.bin\n
Servidor -> Cliente: OK FILE 8\n
Servidor -> Cliente: [8 bytes: 00 01 02 41 42 43 80 FF]

Cliente -> Servidor: QUIT\n
Servidor -> Cliente: OK BYE\n
```

## TCP, archivos y errores

TCP garantiza un flujo de bytes ordenado, pero no conserva los límites de los mensajes. Una línea puede llegar fragmentada; también pueden llegar juntas una cabecera y parte del contenido. Por tanto:

- La lectura de control debe acumular bytes hasta `\n` y conservar cualquier byte que exceda la línea.
- Para un archivo, el tamaño de la cabecera delimita el cuerpo. No se debe esperar que un `recv` entregue un bloque entero.
- El envío debe usar una operación que garantice el envío completo de cada fragmento, como `sendall`.
- El archivo se transmite en bloques de 64 KiB. El consumo de memoria no debe crecer con el tamaño total del archivo.
- El servidor abre el archivo y obtiene su tamaño antes de enviar `OK FILE`. Si el archivo se trunca durante la transferencia, se cierra la conexión; el cliente detecta que faltan bytes y descarta el temporal. Si crece, se envía solo el tamaño anunciado.
- Si se produce una desconexión durante una transferencia, se cierran los recursos y no se declara éxito.
- Errores locales como falta de espacio en disco también cancelan la descarga y eliminan el temporal.

## Seguridad de rutas y descargas

**En el servidor**

- El cliente solo puede solicitar un nombre base, nunca una ruta.
- Rechazar separadores de ruta, `.`/`..`, caracteres NUL y saltos de línea.
- Comprobar la ruta resuelta y su confinamiento dentro de `servidor_archivos/`; no listar ni servir enlaces simbólicos.
- Servir únicamente archivos regulares permitidos directamente en el directorio de ejemplos.
- No revelar rutas absolutas ni detalles del sistema en respuestas de error.

**En el cliente**

- Guardar usando el nombre recibido del servidor dentro de `descargas/`; no permitir que el nombre solicitado cambie el directorio de destino.
- Si ya existe el destino, pedir autorización explícita. Si no se autoriza, cancelar sin modificarlo.
- Recibir primero a un temporal en `descargas/`. Tras validar que llegó el tamaño completo, finalizar con una operación que no sobrescriba silenciosamente. Si se autorizó reemplazar un archivo existente, reemplazarlo solo al completar la transferencia.
- Si la descarga se interrumpe o falla, eliminar el temporal y conservar el archivo anterior.

## Plan de implementación

### 1. Implementar el módulo de protocolo

Definir las cabeceras, validación de comandos, lectura de líneas con búfer y lectura exacta de bytes.

**Aceptación:** una línea fragmentada se reconstruye; los bytes sobrantes se conservan; los cuerpos binarios se leen exactamente según su longitud, incluso con tamaño cero.

### 2. Implementar el servidor

Crear el socket de loopback, servir `LIST`, `GET` y `QUIT`, y validar rutas antes de abrir archivos.

**Aceptación:** responde con el listado ordenado; descarga solo archivos permitidos; rechaza traversal, rutas absolutas y enlaces fuera de la carpeta; cierra correctamente al desconectarse el cliente.

### 3. Implementar el cliente

Conectar, presentar opciones numeradas, enviar el nombre seleccionado, recibir el archivo por bloques y guardar en `descargas/`.

**Aceptación:** los nombres con espacios se seleccionan correctamente; la salida local coincide byte a byte; los archivos vacíos se guardan; una colisión nunca sobrescribe sin autorización.

### 4. Añadir pruebas de integración y errores

Probar cliente y servidor en loopback con puertos controlados por las pruebas y solo con recursos de prueba locales.

**Aceptación:** pruebas de listado, texto, binario, archivo vacío, nombre con espacios, petición inválida, ruta prohibida, desconexión durante la transferencia y colisión de destino. Las pruebas deben confirmar también que no queda un archivo parcial al fallar.

### 5. Documentar ejecución y resultado

Añadir al README cómo iniciar servidor y cliente, el puerto aprobado y cómo ejecutar las pruebas.

**Aceptación:** una persona puede iniciar ambos programas y descargar un ejemplo siguiendo exclusivamente las instrucciones documentadas.

## Decisiones aplicadas en la primera versión

- Puerto TCP propuesto (`5000`).
- Formato de líneas UTF-8 y límite de control (`4096` bytes).
- Comandos, respuestas y códigos de error de este documento.
- Tamaño de bloque (`64 KiB`) y máximo representable del protocolo.
- Política de colisiones y confirmación explícita de sobrescritura.
- Comportamiento de conexiones que llegan mientras el servidor atiende a un cliente: permanecen pendientes en la cola de longitud 1.
