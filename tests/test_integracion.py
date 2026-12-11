import hashlib
import multiprocessing
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cliente
from cliente import run_client
from protocolo import (
    CHUNK_SIZE,
    HOST,
    ServerResponseError,
    SocketReader,
    parse_file_header,
    send_line,
)
from servidor import handle_client

CONNECT_TIMEOUT = 4
SERVER_TIMEOUT = 8
_REAL_CREATE_CONNECTION = socket.create_connection


class InterruptAfterHeader:
    """Interrumpe el sentido servidor-cliente justo tras la cabecera de un GET."""

    def __init__(self, connection):
        self.connection = connection
        self.interrupted = False

    def recv(self, size):
        return self.connection.recv(size)

    def sendall(self, data):
        self.connection.sendall(data)
        if not self.interrupted and data.startswith(b"OK FILE "):
            self.interrupted = True
            self.connection.shutdown(socket.SHUT_WR)


def _serve_one_connection(server_root, ready_pipe, interrupt_after_header):
    """Servidor de prueba de una sesión; sale al terminar el cliente."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind((HOST, 0))
            listener.listen(1)
            listener.settimeout(SERVER_TIMEOUT)
        except OSError as error:
            ready_pipe.send(("error", str(error)))
            ready_pipe.close()
            return

        ready_pipe.send(("ready", listener.getsockname()[1]))
        ready_pipe.close()
        try:
            connection, _address = listener.accept()
        except socket.timeout:
            return

        with connection:
            connection.settimeout(SERVER_TIMEOUT)
            if interrupt_after_header:
                wrapped_connection = InterruptAfterHeader(connection)
            else:
                wrapped_connection = connection
            handle_client(wrapped_connection, server_root)


class OneShotServer:
    """Encapsula el proceso de servidor y garantiza su cierre acotado."""

    def __init__(self, server_root, interrupt_after_header=False):
        context = multiprocessing.get_context("spawn")
        receive_pipe, send_pipe = context.Pipe(duplex=False)
        self.process = context.Process(
            target=_serve_one_connection,
            args=(str(server_root), send_pipe, interrupt_after_header),
        )
        self.process.daemon = True
        self.process.start()
        send_pipe.close()

        if not receive_pipe.poll(SERVER_TIMEOUT):
            receive_pipe.close()
            self._stop_process()
            raise RuntimeError("El servidor de prueba no anunció que estaba listo.")

        status, value = receive_pipe.recv()
        receive_pipe.close()
        if status != "ready":
            self._stop_process()
            raise OSError("No se pudo iniciar el servidor de prueba: {}".format(value))
        self.port = value

    def _stop_process(self):
        self.process.join(SERVER_TIMEOUT)
        if self.process.is_alive():
            self.process.terminate()
            self.process.join(2)
        if self.process.is_alive():
            raise RuntimeError("No se pudo detener el proceso servidor de prueba.")

    def __enter__(self):
        return self

    def __exit__(self, exception_type, _exception, _traceback):
        self.process.join(SERVER_TIMEOUT)
        if self.process.is_alive():
            self.process.terminate()
            self.process.join(2)
            if exception_type is None:
                raise AssertionError("El servidor de prueba no terminó a tiempo.")
        elif self.process.exitcode != 0 and exception_type is None:
            raise AssertionError(
                "El proceso servidor terminó con código {}.".format(
                    self.process.exitcode
                )
            )
        return False


def _create_connection_with_timeout(address):
    return _REAL_CREATE_CONNECTION(address, timeout=CONNECT_TIMEOUT)


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for block in iter(lambda: source.read(CHUNK_SIZE), b""):
            digest.update(block)
    return digest.hexdigest()


class MiniFTPIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temporary_directory.name)
        self.server_root = self.workspace / "servidor_archivos"
        self.download_directory = self.workspace / "descargas"
        self.server_root.mkdir()
        self.download_directory.mkdir()

    def tearDown(self):
        self.temporary_directory.cleanup()

    def _start_server(self, interrupt_after_header=False):
        return OneShotServer(
            self.server_root,
            interrupt_after_header=interrupt_after_header,
        )

    def _run_client(self, server, answers, output=None):
        answers = iter(answers)
        if output is None:
            output = []
        with patch.object(
            cliente.socket,
            "create_connection",
            side_effect=_create_connection_with_timeout,
        ):
            run_client(
                input_fn=lambda _prompt: next(answers),
                output_fn=output.append,
                port=server.port,
                download_directory=self.download_directory,
            )
        return output

    def test_real_tcp_listing_downloads_and_sha256_integrity(self):
        originals = {
            "texto.txt": "MiniFTP: texto UTF-8 con acentos y ñ.\n".encode("utf-8"),
            "binario.bin": bytes(range(256)) + b"\x00\x80\xff",
            "vacio.dat": b"",
            "archivo con espacios.txt": b"contenido del nombre con espacios\n",
        }
        for filename, content in originals.items():
            (self.server_root / filename).write_bytes(content)

        selections = [str(number) for number in range(1, len(originals) + 1)]
        selections.append("q")
        with self._start_server() as server:
            output = self._run_client(server, selections)

        self.assertIn("1. archivo con espacios.txt", output)
        for filename in originals:
            source = self.server_root / filename
            downloaded = self.download_directory / filename
            self.assertTrue(downloaded.is_file(), filename)
            self.assertEqual(_sha256(source), _sha256(downloaded), filename)

    def test_nonexistent_and_outside_paths_are_rejected_over_tcp(self):
        (self.server_root / "permitido.txt").write_text(
            "ejemplo", encoding="utf-8"
        )
        outside = self.workspace / "fuera.txt"
        outside.write_text("privado", encoding="utf-8")

        with self._start_server() as server:
            with _REAL_CREATE_CONNECTION(
                (HOST, server.port), timeout=CONNECT_TIMEOUT
            ) as connection:
                connection.settimeout(SERVER_TIMEOUT)
                reader = SocketReader(connection)
                send_line(connection, "LIST")
                self.assertEqual(reader.read_line(), "OK LIST 1")
                self.assertEqual(reader.read_line(), "permitido.txt")

                send_line(connection, "GET no-existe.txt")
                with self.assertRaises(ServerResponseError) as missing:
                    parse_file_header(reader.read_line())
                self.assertEqual(missing.exception.code, "NOT_FOUND")

                send_line(connection, "GET ../fuera.txt")
                with self.assertRaises(ServerResponseError) as denied:
                    parse_file_header(reader.read_line())
                self.assertEqual(denied.exception.code, "NOT_ALLOWED")

                send_line(connection, "QUIT")
                self.assertEqual(reader.read_line(), "OK BYE")

        self.assertEqual(outside.read_text(encoding="utf-8"), "privado")

    def test_external_symlink_is_not_listed_or_downloaded_when_supported(self):
        outside = self.workspace / "fuera.txt"
        outside.write_text("privado", encoding="utf-8")
        link = self.server_root / "enlace.txt"
        try:
            link.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest(
                "El sistema no permite crear enlaces simbólicos reales en esta prueba."
            )

        with self._start_server() as server:
            with _REAL_CREATE_CONNECTION(
                (HOST, server.port), timeout=CONNECT_TIMEOUT
            ) as connection:
                connection.settimeout(SERVER_TIMEOUT)
                reader = SocketReader(connection)
                send_line(connection, "LIST")
                self.assertEqual(reader.read_line(), "OK LIST 0")

                send_line(connection, "GET enlace.txt")
                with self.assertRaises(ServerResponseError) as denied:
                    parse_file_header(reader.read_line())
                self.assertEqual(denied.exception.code, "NOT_ALLOWED")

                send_line(connection, "QUIT")
                self.assertEqual(reader.read_line(), "OK BYE")

        self.assertEqual(outside.read_text(encoding="utf-8"), "privado")

    def test_server_unavailable_fails_without_hanging(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind((HOST, 0))
            unused_port = probe.getsockname()[1]

        with patch.object(
            cliente.socket,
            "create_connection",
            side_effect=_create_connection_with_timeout,
        ):
            with self.assertRaises(OSError):
                run_client(
                    input_fn=lambda _prompt: "q",
                    output_fn=lambda _message: None,
                    port=unused_port,
                    download_directory=self.download_directory,
                )

        self.assertEqual(list(self.download_directory.iterdir()), [])

    def test_interrupted_download_leaves_no_valid_or_temporary_file(self):
        filename = "interrumpido.bin"
        (self.server_root / filename).write_bytes(b"contenido" * 100)

        with self._start_server(interrupt_after_header=True) as server:
            output = self._run_client(server, ["1"])

        self.assertTrue(
            any(message.startswith("Descarga fallida:") for message in output)
        )
        self.assertFalse((self.download_directory / filename).exists())
        self.assertEqual(list(self.download_directory.iterdir()), [])

    def test_existing_local_file_is_preserved_when_overwrite_is_declined(self):
        filename = "archivo.txt"
        (self.server_root / filename).write_bytes(b"version del servidor")
        local_file = self.download_directory / filename
        local_file.write_bytes(b"version local")

        with self._start_server() as server:
            output = self._run_client(server, ["1", "n", "q"])

        self.assertEqual(local_file.read_bytes(), b"version local")
        self.assertIn(
            "Descarga cancelada; el archivo existente se conserva.",
            output,
        )
        self.assertEqual(
            [path.name for path in self.download_directory.iterdir()],
            [filename],
        )


if __name__ == "__main__":
    unittest.main()
