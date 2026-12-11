import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cliente
from cliente import download_file, request_listing
from protocolo import ConnectionClosed, SocketReader


class MemorySocket:
    def __init__(self, chunks=(), on_send=None):
        self.chunks = list(chunks)
        self.sent = bytearray()
        self.on_send = on_send

    def recv(self, size):
        if not self.chunks:
            return b""
        chunk = self.chunks.pop(0)
        if len(chunk) > size:
            self.chunks.insert(0, chunk[size:])
            return chunk[:size]
        return chunk

    def sendall(self, data):
        self.sent.extend(data)
        if self.on_send:
            self.on_send(data)

    def __enter__(self):
        return self

    def __exit__(self, _exception_type, _exception, _traceback):
        return False


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.downloads = Path(self.temporary_directory.name) / "descargas"
        self.downloads.mkdir()

    def tearDown(self):
        self.temporary_directory.cleanup()

    def test_requests_and_reads_numberable_listing(self):
        connection = MemorySocket(
            [b"OK LIST 2\narchivo con espacios.txt\nvacio.txt\n"]
        )
        names = request_listing(connection, SocketReader(connection))

        self.assertEqual(names, ["archivo con espacios.txt", "vacio.txt"])
        self.assertEqual(connection.sent, b"LIST\n")

    def test_downloads_binary_and_empty_files(self):
        binary_socket = MemorySocket([b"OK FILE 4\n", b"\x00\x80\xff!",])
        size = download_file(
            binary_socket,
            SocketReader(binary_socket),
            "binario.bin",
            self.downloads,
        )
        self.assertEqual(size, 4)
        self.assertEqual((self.downloads / "binario.bin").read_bytes(), b"\x00\x80\xff!")
        self.assertEqual(binary_socket.sent, b"GET binario.bin\n")

        empty_socket = MemorySocket([b"OK FILE 0\n"])
        self.assertEqual(
            download_file(
                empty_socket,
                SocketReader(empty_socket),
                "vacio.txt",
                self.downloads,
            ),
            0,
        )
        self.assertEqual((self.downloads / "vacio.txt").read_bytes(), b"")

    def test_downloads_utf8_text_without_decoding_the_body(self):
        content = "MiniFTP: texto con acentos y ñ.\n".encode("utf-8")
        header = "OK FILE {}\n".format(len(content)).encode("ascii")
        connection = MemorySocket([header, content])

        download_file(
            connection,
            SocketReader(connection),
            "texto.txt",
            self.downloads,
        )

        self.assertEqual((self.downloads / "texto.txt").read_bytes(), content)

    def test_incomplete_transfer_leaves_no_final_or_temporary_file(self):
        connection = MemorySocket([b"OK FILE 5\n", b"ab"])

        with self.assertRaises(ConnectionClosed):
            download_file(
                connection,
                SocketReader(connection),
                "incompleto.bin",
                self.downloads,
            )

        self.assertEqual(list(self.downloads.iterdir()), [])

    def test_existing_file_requires_authorization_and_is_preserved(self):
        destination = self.downloads / "existente.txt"
        destination.write_bytes(b"anterior")
        connection = MemorySocket([b"OK FILE 4\nnuevo"])

        with self.assertRaises(FileExistsError):
            download_file(
                connection,
                SocketReader(connection),
                "existente.txt",
                self.downloads,
            )

        self.assertEqual(destination.read_bytes(), b"anterior")
        self.assertEqual(connection.sent, b"")

    def test_authorized_overwrite_replaces_only_after_complete_transfer(self):
        destination = self.downloads / "existente.txt"
        destination.write_bytes(b"anterior")
        connection = MemorySocket([b"OK FILE 5\nnuevo"])

        download_file(
            connection,
            SocketReader(connection),
            "existente.txt",
            self.downloads,
            overwrite=True,
        )

        self.assertEqual(destination.read_bytes(), b"nuevo")
        self.assertEqual(list(self.downloads.iterdir()), [destination])

    def test_interactive_client_numbers_files_and_sends_selected_name(self):
        response = (
            b"OK LIST 2\narchivo con espacios.txt\notro.txt\n"
            b"OK FILE 3\nabcOK BYE\n"
        )
        connection = MemorySocket([response])
        selections = iter(["1", "q"])
        output = []

        with patch.object(cliente.socket, "create_connection", return_value=connection):
            cliente.run_client(
                input_fn=lambda _prompt: next(selections),
                output_fn=output.append,
                download_directory=self.downloads,
            )

        self.assertIn("1. archivo con espacios.txt", output)
        self.assertEqual(
            connection.sent,
            b"LIST\nGET archivo con espacios.txt\nQUIT\n",
        )
        self.assertEqual(
            (self.downloads / "archivo con espacios.txt").read_bytes(),
            b"abc",
        )


if __name__ == "__main__":
    unittest.main()
