import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from protocolo import SocketReader
from servidor import handle_client, list_available_files


class MemorySocket:
    def __init__(self, incoming):
        self.incoming = bytearray(incoming)
        self.sent = bytearray()

    def recv(self, size):
        chunk = bytes(self.incoming[:size])
        del self.incoming[:size]
        return chunk

    def sendall(self, data):
        self.sent.extend(data)


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name) / "servidor_archivos"
        self.root.mkdir()

    def tearDown(self):
        self.temporary_directory.cleanup()

    def test_lists_direct_regular_files_in_stable_order(self):
        (self.root / "zeta.txt").write_text("z", encoding="utf-8")
        (self.root / "archivo con espacios.txt").write_text("a", encoding="utf-8")
        (self.root / "subdirectorio").mkdir()

        self.assertEqual(
            list_available_files(self.root),
            ["archivo con espacios.txt", "zeta.txt"],
        )

    def test_serves_listing_binary_empty_and_rejects_traversal(self):
        (self.root / "archivo binario.bin").write_bytes(b"\x00\x80\xff")
        (self.root / "vacio.txt").write_bytes(b"")
        outside = Path(self.temporary_directory.name) / "secreto.txt"
        outside.write_text("no servir", encoding="utf-8")
        requests = (
            b"LIST\n"
            b"GET archivo binario.bin\n"
            b"GET vacio.txt\n"
            b"GET ../secreto.txt\n"
            b"QUIT\n"
        )
        connection = MemorySocket(requests)

        handle_client(connection, self.root)

        response = SocketReader(MemorySocket(bytes(connection.sent)))
        self.assertEqual(response.read_line(), "OK LIST 2")
        self.assertEqual(response.read_line(), "archivo binario.bin")
        self.assertEqual(response.read_line(), "vacio.txt")
        self.assertEqual(response.read_line(), "OK FILE 3")
        self.assertEqual(b"".join(response.iter_exactly(3)), b"\x00\x80\xff")
        self.assertEqual(response.read_line(), "OK FILE 0")
        self.assertEqual(response.read_line(), "ERR NOT_ALLOWED")
        self.assertEqual(response.read_line(), "OK BYE")

    def test_rejects_symlink_to_outside_directory_when_supported(self):
        outside = Path(self.temporary_directory.name) / "privado.txt"
        outside.write_text("no servir", encoding="utf-8")
        link = self.root / "enlace.txt"
        try:
            link.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("El sistema no permite crear enlaces simbólicos en esta prueba.")

        connection = MemorySocket(b"LIST\nGET enlace.txt\nQUIT\n")
        handle_client(connection, self.root)
        response = SocketReader(MemorySocket(bytes(connection.sent)))

        self.assertEqual(response.read_line(), "OK LIST 0")
        self.assertEqual(response.read_line(), "ERR NOT_ALLOWED")
        self.assertEqual(response.read_line(), "OK BYE")

    def test_rejects_symlink_entry_without_following_it(self):
        link = self.root / "enlace.txt"
        link.write_text("no servir", encoding="utf-8")
        original_is_symlink = Path.is_symlink

        def is_symlink(path):
            return path.name == "enlace.txt" or original_is_symlink(path)

        connection = MemorySocket(b"LIST\nGET enlace.txt\nQUIT\n")
        with patch.object(Path, "is_symlink", is_symlink):
            handle_client(connection, self.root)

        response = SocketReader(MemorySocket(bytes(connection.sent)))
        self.assertEqual(response.read_line(), "OK LIST 0")
        self.assertEqual(response.read_line(), "ERR NOT_ALLOWED")
        self.assertEqual(response.read_line(), "OK BYE")


if __name__ == "__main__":
    unittest.main()
