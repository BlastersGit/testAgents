# MiniFTP

MiniFTP es un proyecto educativo cliente-servidor para practicar sockets TCP
con Python. El cliente consulta los archivos de ejemplo del servidor, permite
seleccionar uno y lo descarga en `descargas/`.

Utiliza exclusivamente la biblioteca estándar de Python y un protocolo
educativo propio; no implementa FTP estándar. Se limita a `localhost`, atiende
un cliente a la vez y no utiliza acceso remoto ni hilos.

## Requisitos

- Python 3.
- No se requieren paquetes externos.

## Ejecución

Abre dos terminales en la carpeta del proyecto.

En la primera, inicia el servidor:

```powershell
python servidor.py
```

El servidor escucha en `127.0.0.1:5000` y comparte los archivos regulares
directamente ubicados en `servidor_archivos/`. Déjalo ejecutándose mientras
uses el cliente.

En la segunda terminal, inicia el cliente:

```powershell
python cliente.py
```

El cliente mostrará un menú numerado. Introduce el número para descargar el
archivo correspondiente; escribe `q` para cerrar la sesión. Si el nombre ya
existe en `descargas/`, el cliente solicitará autorización antes de
reemplazarlo. Si la transferencia falla, elimina el archivo temporal y no
publica una descarga incompleta.

Detén el servidor con `Ctrl+C`.

## Pruebas

Desde la carpeta del proyecto, ejecuta:

```powershell
python -m unittest discover -s tests -v
```

Las pruebas usan recursos temporales locales y no necesitan servicios externos.

## Estructura

- `servidor.py`: servidor TCP secuencial, limitado a loopback.
- `cliente.py`: menú de selección y descarga.
- `protocolo.py`: encuadre de líneas, respuestas y lectura de cuerpos por
  bloques de 64 KiB.
- `servidor_archivos/`: archivos de ejemplo disponibles.
- `descargas/`: destino local, excluido de Git.
- `docs/requisitos.md`: requisitos funcionales y técnicos.
- `docs/arquitectura.md`: arquitectura, protocolo y plan de implementación.
- `tests/`: pruebas automatizadas.
