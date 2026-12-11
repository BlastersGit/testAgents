"""Helpers compartidos para el protocolo TCP educativo de MiniFTP."""

HOST = "127.0.0.1"
PORT = 5000
CHUNK_SIZE = 64 * 1024
MAX_LINE_BYTES = 4096
MAX_FILE_SIZE = (1 << 63) - 1

ERROR_CODES = {
    "BAD_REQUEST",
    "BAD_COMMAND",
    "NOT_FOUND",
    "NOT_ALLOWED",
    "IO_ERROR",
    "TOO_LARGE",
}


class ProtocolError(Exception):
    """Indica un mensaje que no cumple el protocolo acordado."""


class ConnectionClosed(ProtocolError):
    """Indica que el par cerró la conexión antes de completar un mensaje."""


class ServerResponseError(ProtocolError):
    """Indica que el servidor respondió con un código de error."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def validate_filename(filename):
    """Valida que un nombre sea un nombre base y no una ruta."""
    if not isinstance(filename, str) or not filename:
        raise ProtocolError("El nombre de archivo está vacío.")
    if filename in (".", "..") or any(
        character in filename for character in ("/", "\\", ":", "\0", "\r", "\n")
    ) or any(
        ord(character) < 32 or ord(character) == 127 for character in filename
    ):
        raise ProtocolError("El nombre de archivo no está permitido.")


def _encode_line(line):
    if not isinstance(line, str) or "\n" in line or "\r" in line:
        raise ProtocolError("La línea contiene un salto no permitido.")
    try:
        encoded = line.encode("utf-8")
    except UnicodeEncodeError as error:
        raise ProtocolError("La línea no se puede codificar como UTF-8.") from error
    if len(encoded) + 1 > MAX_LINE_BYTES:
        raise ProtocolError("La línea supera el tamaño máximo.")
    return encoded + b"\n"


def send_line(connection, line):
    """Envía una línea de control completa."""
    connection.sendall(_encode_line(line))


class SocketReader:
    """Lee líneas y cuerpos de un socket sin perder bytes ya recibidos."""

    def __init__(self, connection):
        self.connection = connection
        self._buffer = bytearray()

    def read_line(self):
        """Lee una línea UTF-8 completa, conservando los bytes posteriores."""
        while True:
            newline = self._buffer.find(b"\n")
            if newline >= 0:
                if newline + 1 > MAX_LINE_BYTES:
                    raise ProtocolError("La línea recibida supera el tamaño máximo.")
                raw_line = bytes(self._buffer[:newline])
                del self._buffer[: newline + 1]
                if b"\r" in raw_line:
                    raise ProtocolError("No se permiten retornos de carro.")
                try:
                    return raw_line.decode("utf-8")
                except UnicodeDecodeError as error:
                    raise ProtocolError("La línea recibida no es UTF-8 válido.") from error

            if len(self._buffer) >= MAX_LINE_BYTES:
                raise ProtocolError("La línea recibida supera el tamaño máximo.")

            remaining = MAX_LINE_BYTES - len(self._buffer)
            try:
                chunk = self.connection.recv(remaining)
            except OSError as error:
                raise ProtocolError("Error al recibir una línea.") from error
            if not chunk:
                if self._buffer:
                    raise ConnectionClosed("Conexión cerrada durante una línea.")
                raise ConnectionClosed("El par cerró la conexión.")
            self._buffer.extend(chunk)

    def iter_exactly(self, size, chunk_size=CHUNK_SIZE):
        """Produce exactamente `size` bytes en fragmentos acotados."""
        if not isinstance(size, int) or size < 0:
            raise ProtocolError("El tamaño del cuerpo no es válido.")
        if chunk_size <= 0:
            raise ValueError("chunk_size debe ser mayor que cero.")

        remaining = size
        while remaining:
            if self._buffer:
                amount = min(remaining, chunk_size, len(self._buffer))
                chunk = bytes(self._buffer[:amount])
                del self._buffer[:amount]
            else:
                try:
                    chunk = self.connection.recv(min(remaining, chunk_size))
                except OSError as error:
                    raise ProtocolError("Error durante la recepción del archivo.") from error
                if not chunk:
                    raise ConnectionClosed(
                        "Conexión cerrada antes de recibir el archivo completo."
                    )
            remaining -= len(chunk)
            yield chunk


def parse_non_negative_size(value):
    """Convierte un tamaño decimal dentro del rango de archivos soportado."""
    if not value or any(character not in "0123456789" for character in value):
        raise ProtocolError("El tamaño recibido no es un entero decimal válido.")
    if len(value) > 19:
        raise ProtocolError("El tamaño recibido supera el límite representable.")
    size = int(value)
    if size > MAX_FILE_SIZE:
        raise ProtocolError("El tamaño recibido supera el límite representable.")
    return size


def raise_if_error(line):
    """Convierte una respuesta ERR válida en una excepción de protocolo."""
    if not line.startswith("ERR "):
        return
    parts = line.split(" ")
    if len(parts) != 2 or parts[1] not in ERROR_CODES:
        raise ProtocolError("El servidor envió una respuesta de error no válida.")
    raise ServerResponseError(parts[1])


def parse_list_header(line):
    raise_if_error(line)
    parts = line.split(" ")
    if len(parts) != 3 or parts[:2] != ["OK", "LIST"]:
        raise ProtocolError("Respuesta LIST no válida.")
    return parse_non_negative_size(parts[2])


def parse_file_header(line):
    raise_if_error(line)
    parts = line.split(" ")
    if len(parts) != 3 or parts[:2] != ["OK", "FILE"]:
        raise ProtocolError("Respuesta FILE no válida.")
    return parse_non_negative_size(parts[2])
