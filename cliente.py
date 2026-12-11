"""Cliente interactivo de MiniFTP."""

import os
import socket
import tempfile
from pathlib import Path

from protocolo import (
    HOST,
    PORT,
    CHUNK_SIZE,
    ConnectionClosed,
    ProtocolError,
    ServerResponseError,
    SocketReader,
    parse_file_header,
    parse_list_header,
    send_line,
    validate_filename,
)

PROJECT_DIR = Path(__file__).resolve().parent
DOWNLOAD_DIR = PROJECT_DIR / "descargas"

ERROR_MESSAGES = {
    "BAD_REQUEST": "La solicitud no tiene un formato válido.",
    "BAD_COMMAND": "El servidor no reconoce la operación.",
    "NOT_FOUND": "El archivo ya no está disponible.",
    "NOT_ALLOWED": "El servidor rechazó el nombre o la ruta.",
    "IO_ERROR": "El servidor no pudo leer el archivo.",
    "TOO_LARGE": "El archivo supera el tamaño permitido.",
}


def request_listing(connection, reader):
    """Solicita y devuelve los nombres del listado anunciado por el servidor."""
    send_line(connection, "LIST")
    count = parse_list_header(reader.read_line())
    filenames = []
    for _ in range(count):
        filename = reader.read_line()
        try:
            validate_filename(filename)
        except ProtocolError as error:
            raise ProtocolError("El servidor envió un nombre no permitido.") from error
        filenames.append(filename)
    return filenames


def _prepare_download_directory(directory):
    requested = Path(directory)
    requested.mkdir(parents=True, exist_ok=True)
    resolved = requested.resolve(strict=True)
    if not resolved.is_dir():
        raise OSError("El destino de descargas no es un directorio.")

    if requested.absolute() == DOWNLOAD_DIR.absolute():
        if resolved != DOWNLOAD_DIR.absolute():
            raise OSError("El directorio descargas no puede salir del proyecto.")
    return resolved


def download_file(connection, reader, filename, download_directory=DOWNLOAD_DIR,
                  overwrite=False):
    """Descarga a un temporal y publica el resultado solo si está completo."""
    validate_filename(filename)
    destination_directory = _prepare_download_directory(download_directory)
    destination = destination_directory / filename
    target_exists = destination.exists() or destination.is_symlink()
    if target_exists and not overwrite:
        raise FileExistsError("Ya existe el destino; hace falta autorización.")

    send_line(connection, "GET {}".format(filename))
    size = parse_file_header(reader.read_line())
    temporary_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=".miniftp-",
            suffix=".part",
            dir=str(destination_directory),
            delete=False,
        ) as output_file:
            temporary_path = Path(output_file.name)
            for block in reader.iter_exactly(size, CHUNK_SIZE):
                written = output_file.write(block)
                if written != len(block):
                    raise OSError("No se pudieron escribir todos los bytes recibidos.")
            output_file.flush()
            os.fsync(output_file.fileno())

        if target_exists:
            os.replace(str(temporary_path), str(destination))
            temporary_path = None
        else:
            # El enlace crea el destino de forma exclusiva y no pisa una
            # descarga que aparezca mientras se recibe el archivo.
            os.link(str(temporary_path), str(destination))
            temporary_path.unlink()
            temporary_path = None
        return size
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink()
            except FileNotFoundError:
                pass


def _finish_session(connection, reader):
    send_line(connection, "QUIT")
    if reader.read_line() != "OK BYE":
        raise ProtocolError("El servidor no confirmó el cierre de sesión.")


def run_client(input_fn=input, output_fn=print, port=PORT,
               download_directory=DOWNLOAD_DIR):
    """Conecta a localhost, muestra el menú y atiende selecciones."""
    with socket.create_connection((HOST, port)) as connection:
        reader = SocketReader(connection)
        filenames = request_listing(connection, reader)

        if not filenames:
            output_fn("No hay archivos disponibles.")
            _finish_session(connection, reader)
            return

        while True:
            output_fn("\nArchivos disponibles:")
            for index, filename in enumerate(filenames, start=1):
                output_fn("{}. {}".format(index, filename))
            selection = input_fn(
                "Selecciona un número para descargar o 'q' para salir: "
            ).strip()

            if selection.lower() == "q":
                _finish_session(connection, reader)
                output_fn("Conexión cerrada.")
                return

            if (
                not selection
                or any(character not in "0123456789" for character in selection)
                or len(selection) > 10
            ):
                output_fn("Selección no válida.")
                continue
            index = int(selection)
            if index < 1 or index > len(filenames):
                output_fn("Selección fuera del listado.")
                continue

            filename = filenames[index - 1]
            local_path = Path(download_directory) / filename
            target_exists = local_path.exists() or local_path.is_symlink()
            overwrite = False
            if target_exists:
                answer = input_fn(
                    "Ya existe '{}'. ¿Autorizas sobrescribirlo? (s/N): ".format(
                        filename
                    )
                ).strip().lower()
                if answer not in ("s", "si", "sí", "y", "yes"):
                    output_fn("Descarga cancelada; el archivo existente se conserva.")
                    continue
                overwrite = True

            try:
                size = download_file(
                    connection,
                    reader,
                    filename,
                    download_directory=download_directory,
                    overwrite=overwrite,
                )
            except ServerResponseError as error:
                output_fn(ERROR_MESSAGES.get(error.code, "Error del servidor."))
            except FileExistsError:
                output_fn(
                    "El destino apareció durante la operación; no se ha sobrescrito."
                )
            except (ConnectionClosed, ProtocolError, OSError) as error:
                output_fn("Descarga fallida: {}".format(error))
                return
            else:
                output_fn(
                    "Descargado: {} ({} bytes)".format(filename, size)
                )


def main():
    try:
        run_client()
    except (ConnectionClosed, ProtocolError, OSError) as error:
        print("No se pudo completar la sesión MiniFTP: {}".format(error))
    except KeyboardInterrupt:
        print("\nCliente MiniFTP detenido.")
    except EOFError:
        print("\nEntrada finalizada; se cerrará la conexión.")


if __name__ == "__main__":
    main()
