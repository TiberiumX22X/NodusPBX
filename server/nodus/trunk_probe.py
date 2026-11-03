"""Проверка связи с транком: SIP OPTIONS по UDP или TCP-соединение."""

from __future__ import annotations

import secrets
import socket

TIMEOUT = 3.0


def _options(host: str, port: int, local: str, lport: int, transport: str) -> bytes:
    tag, branch, cid = (secrets.token_hex(6) for _ in range(3))
    return (
        f"OPTIONS sip:{host}:{port} SIP/2.0\r\n"
        f"Via: SIP/2.0/{transport.upper()} {local}:{lport};branch=z9hG4bK{branch};rport\r\n"
        f"Max-Forwards: 70\r\nFrom: <sip:nodus@{local}>;tag={tag}\r\n"
        f"To: <sip:{host}:{port}>\r\nCall-ID: {cid}@{local}\r\nCSeq: 1 OPTIONS\r\n"
        "User-Agent: NodusPBX\r\nContent-Length: 0\r\n\r\n"
    ).encode()


def probe(host: str, port: int, transport: str, timeout: float = TIMEOUT) -> tuple[bool, str]:
    """Возвращает (удалось, пояснение для человека)."""
    try:
        infos = socket.getaddrinfo(
            host, port, type=socket.SOCK_DGRAM if transport == "udp" else socket.SOCK_STREAM
        )
    except OSError:
        return False, "Адрес не разрешается в IP"
    family, kind, proto, _, addr = infos[0]
    try:
        with socket.socket(family, kind, proto) as s:
            s.settimeout(timeout)
            s.connect(addr)
            if transport != "udp":
                return True, "TCP-соединение установлено"
            local, lport = s.getsockname()[:2]
            s.send(_options(host, port, local, lport, transport))
            data = s.recv(2048)
    except TimeoutError:
        return False, f"Нет ответа за {timeout:g} с"
    except OSError as e:
        return False, f"Ошибка соединения: {e.strerror or e}"
    first = data.split(b"\r\n", 1)[0].decode("ascii", "replace")
    if first.startswith("SIP/2.0"):
        return True, f"Ответ шлюза: {first[8:].strip()}"
    return False, "Ответ не похож на SIP"
