"""Smart-Trak packet framing and CRC, independent of the serial transport."""


class SmartTrakError(Exception):
    """Base exception for Smart-Trak communication errors."""


class StreamingActiveError(SmartTrakError, RuntimeError):
    """A command could not be sent while streaming was active."""


class ProtocolError(SmartTrakError):
    """A packet is malformed or contains an invalid value."""


class CRCError(ProtocolError):
    """A response failed its CRC check."""


class CommunicationTimeout(SmartTrakError, TimeoutError):
    """The expected response did not arrive before the timeout."""


def calculate_crc(data: bytes) -> int:
    """Calculate Sierra's adjusted CRC-16, over the ASCII packet body."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021 if crc & 0x8000 else crc << 1) & 0xFFFF
    if crc & 0xFF00 == 0x0D00:
        crc += 0x0100
    if crc & 0x00FF == 0x000D:
        crc += 1
    if crc & 0xFF00 == 0:
        crc += 0x0100
    if crc & 0x00FF == 0:
        crc += 1
    return crc


def build_packet(command: str, value: str = "") -> bytes:
    """Construct a command with two binary CRC bytes and a carriage return."""
    if (
        len(command) != 5
        or command[0] not in "?!"
        or not command[1:].isascii()
        or not command[1:].isalpha()
    ):
        raise ValueError("command must be '?' or '!' followed by four ASCII letters")
    try:
        body = (command + value).encode("ascii")
    except UnicodeEncodeError as exc:
        raise ValueError("command and value must be ASCII") from exc
    if any(byte < 0x20 or byte > 0x7E for byte in body):
        raise ValueError("command and value must contain printable ASCII only")
    packet = body + calculate_crc(body).to_bytes(2, "big") + b"\r"
    if len(packet) >= 26:
        raise ValueError("command packet must be shorter than 26 bytes")
    return packet


def parse_packet(packet: bytes) -> tuple[str, str]:
    """Validate a response and return its four-letter name and value."""
    if len(packet) < 7 or not packet.endswith(b"\r"):
        raise ProtocolError("incomplete response packet")
    body, received_crc = packet[:-3], packet[-3:-1]
    if calculate_crc(body).to_bytes(2, "big") != received_crc:
        raise CRCError("response CRC does not match its content")
    try:
        decoded = body.decode("ascii")
    except UnicodeDecodeError as exc:
        raise ProtocolError("response is not ASCII") from exc
    if not decoded[:4].isalpha() or not decoded[:4].isascii():
        raise ProtocolError("invalid response name")
    return decoded[:4], decoded[4:]
