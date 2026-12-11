import unittest

from protocolo import (
    CHUNK_SIZE,
    MAX_LINE_BYTES,
    ConnectionClosed,
    ProtocolError,
    SocketReader,
    parse_file_header,
    parse_list_header,
    send_line,
)


class MemorySocket:
    def __init__(self, chunks=()):
        self.chunks = list(chunks)
        self.sent = bytearray()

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


class ProtocolTests(unittest.TestCase):
    def test_reads_fragmented_and_coalesced_lines(self):
        connection = MemorySocket([b"LI", b"ST\nGET file with ", b"spaces.txt\n"])
        reader = SocketReader(connection)

        self.assertEqual(reader.read_line(), "LIST")
        self.assertEqual(reader.read_line(), "GET file with spaces.txt")

    def test_reads_exact_body_from_buffer_and_socket(self):
        connection = MemorySocket([b"OK FILE 5\nab", b"cdeNEXT\n"])
        reader = SocketReader(connection)

        self.assertEqual(reader.read_line(), "OK FILE 5")
        self.assertEqual(b"".join(reader.iter_exactly(5, 2)), b"abcde")
        self.assertEqual(reader.read_line(), "NEXT")

    def test_reads_large_body_in_bounded_blocks(self):
        body = b"x" * (CHUNK_SIZE * 2 + 1)
        reader = SocketReader(MemorySocket([body]))

        blocks = list(reader.iter_exactly(len(body)))

        self.assertEqual([len(block) for block in blocks], [CHUNK_SIZE, CHUNK_SIZE, 1])
        self.assertEqual(b"".join(blocks), body)

    def test_detects_incomplete_line_and_body(self):
        with self.assertRaises(ConnectionClosed):
            SocketReader(MemorySocket([b"LIST"])).read_line()
        with self.assertRaises(ConnectionClosed):
            list(SocketReader(MemorySocket([b"ab"])).iter_exactly(3))

    def test_rejects_oversized_or_invalid_lines(self):
        with self.assertRaises(ProtocolError):
            SocketReader(MemorySocket([b"x" * MAX_LINE_BYTES])).read_line()
        with self.assertRaises(ProtocolError):
            SocketReader(MemorySocket([b"\xff\n"])).read_line()
        with self.assertRaises(ProtocolError):
            send_line(MemorySocket(), "LIST\n")

    def test_parses_controlled_sizes_and_headers(self):
        self.assertEqual(parse_list_header("OK LIST 4"), 4)
        self.assertEqual(parse_file_header("OK FILE 0"), 0)
        for header in ("OK FILE -1", "OK FILE x", "OK FILE 9223372036854775808"):
            with self.subTest(header=header):
                with self.assertRaises(ProtocolError):
                    parse_file_header(header)


if __name__ == "__main__":
    unittest.main()
