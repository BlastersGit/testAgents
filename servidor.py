"""Servidor secuencial de MiniFTP, limitado a localhost."""

import os
import socket
import stat
from pathlib import Path

from protocolo import (
    CHUNK_SIZE,
    HOST,
    MAX_LINE_BYTES,
    MAX_FILE_SIZE,
    PORT,
    ConnectionClosed,
    ProtocolError,
    SocketReader,
    send_line,
    validate_filename,
)

PROJECT_DIR = Path(__file__).resolve().parent
SERVER_ROOT = PROJECT_DIR / "servidor_archivos"


class RequestRejected(Exception):
    """Error de una solicitud de archivo que puede responderse al cliente."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _resolved_root(directory):
    requested = Path(directory)
    root = requested.resolve(strict=True)
    if not root.is_dir():
        raise OSError("El directorio de archivos del servidor no es válido.")
    if requested.absolute() == SERVER_ROOT.absolute() and root != SERVER_ROOT.absolute():
        raise OSError("El directorio de archivos no puede salir del proyecto.")
    return root


def list_available_files(directory=SERVER_ROOT):
    """Devuelve nombres ordenados de archivos regulares directamente permitidos."""
    root = _resolved_root(directory)
    filenames = []
    for entry in root.iterdir():
        if entry.is_symlink():
            continue
        try:
            resolved = entry.resolve(strict=True)
            file_stat = resolved.stat()
        except FileNotFoundError:
            continue
        if resolved.parent != root or not stat.S_ISREG(file_stat.st_mode):
            continue
        try:
            validate_filename(entry.name)
            if len(entry.name.encode("utf-8")) + len("GET \n") > MAX_LINE_BYTES:
                continue
        except (ProtocolError, UnicodeEncodeError):
            continue
        filenames.append(entry.name)
    return sorted(filenames, key=lambda name: (name.casefold(), name))


def _open_requested_file(directory, filename):
    try:
        validate_filename(filename)
    except ProtocolError as error:
        raise RequestRejected("NOT_ALLOWED") from error

    root = _resolved_root(directory)
    candidate = root / filename
    try:
        if candidate.is_symlink():
            raise RequestRejected("NOT_ALLOWED")
        resolved = candidate.resolve(strict=True)
    except FileNotFoundError as error:
        raise RequestRejected("NOT_FOUND") from error
    except OSError as error:
        raise RequestRejected("IO_ERROR") from error

    if resolved.parent != root:
        raise RequestRejected("NOT_ALLOWED")

    try:
        file_object = open(resolved, "rb")
    except FileNotFoundError as error:
        raise RequestRejected("NOT_FOUND") from error
    except OSError as error:
        raise RequestRejected("IO_ERROR") from error

    try:
        file_stat = os.fstat(file_object.fileno())
        if not stat.S_ISREG(file_stat.st_mode):
            raise RequestRejected("NOT_ALLOWED")
        if file_stat.st_size > MAX_FILE_SIZE:
            raise RequestRejected("TOO_LARGE")
    except (OSError, RequestRejected):
        file_object.close()
        raise
    return file_object, file_stat.st_size


def _send_error(connection, code):
    try:
        send_line(connection, "ERR {}".format(code))
        return True
    except (OSError, ProtocolError):
        return False


def _serve_file(connection, directory, filename):
    try:
        file_object, size = _open_requested_file(directory, filename)
    except RequestRejected as error:
        return _send_error(connection, error.code)
    except OSError:
        return _send_error(connection, "IO_ERROR")

    with file_object:
        try:
            send_line(connection, "OK FILE {}".format(size))
            remaining = size
            while remaining:
                block = file_object.read(min(CHUNK_SIZE, remaining))
                if not block:
                    return False
                connection.sendall(block)
                remaining -= len(block)
        except (OSError, ProtocolError):
            return False
    return True


def handle_client(connection, directory=SERVER_ROOT):
    """Procesa solicitudes secuenciales hasta QUIT o el cierre del cliente."""
    try:
        root = _resolved_root(directory)
    except OSError:
        _send_error(connection, "IO_ERROR")
        return

    reader = SocketReader(connection)
    while True:
        try:
            request = reader.read_line()
        except ConnectionClosed:
            return
        except ProtocolError:
            _send_error(connection, "BAD_REQUEST")
            return

        if request == "LIST":
            try:
                filenames = list_available_files(root)
            except OSError:
                if not _send_error(connection, "IO_ERROR"):
                    return
                continue

            try:
                send_line(connection, "OK LIST {}".format(len(filenames)))
                for filename in filenames:
                    send_line(connection, filename)
            except (OSError, ProtocolError):
                return
        elif request.startswith("GET "):
            filename = request[4:]
            if not filename:
                if not _send_error(connection, "BAD_REQUEST"):
                    return
                continue
            if not _serve_file(connection, root, filename):
                return
        elif request == "QUIT":
            try:
                send_line(connection, "OK BYE")
            except (OSError, ProtocolError):
                pass
            return
        else:
            if not _send_error(connection, "BAD_COMMAND"):
                return


def serve_forever(directory=SERVER_ROOT, port=PORT):
    """Escucha y atiende un cliente cada vez, solo en la interfaz loopback."""
    root = _resolved_root(directory)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server_socket:
        server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_socket.bind((HOST, port))
        server_socket.listen(1)
        print("MiniFTP escuchando en {}:{}.".format(HOST, port))
        print("Directorio compartido: {}".format(root))

        while True:
            try:
                connection, _address = server_socket.accept()
            except OSError as error:
                print("Error al aceptar una conexión: {}".format(error))
                continue
            with connection:
                handle_client(connection, root)


def main():
    try:
        serve_forever()
    except KeyboardInterrupt:
        print("\nServidor MiniFTP detenido.")
    except OSError as error:
        print("No se pudo iniciar o mantener el servidor: {}".format(error))


if __name__ == "__main__":
    main()
