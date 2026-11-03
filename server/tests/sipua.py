# ruff: noqa: S603, S607, S324
"""Минимальный SIP-клиент поверх UDP для проверки АТС на живом Asterisk (без звука)."""

import hashlib
import itertools
import socket
import time
import uuid

_seq = itertools.count(1)


def md5(s: str) -> str:
    return hashlib.md5(s.encode()).hexdigest()


class Msg:
    def __init__(self, raw: str):
        head, _, self.body = raw.partition("\r\n\r\n")
        lines = head.split("\r\n")
        self.first = lines[0]
        self.h: dict[str, list[str]] = {}
        for ln in lines[1:]:
            if ":" in ln:
                k, v = ln.split(":", 1)
                self.h.setdefault(k.strip().lower(), []).append(v.strip())

    @property
    def is_response(self) -> bool:
        return self.first.startswith("SIP/2.0")

    @property
    def status(self) -> int:
        return int(self.first.split()[1])

    @property
    def method(self) -> str:
        return self.first.split()[0]

    def get(self, name: str, default: str = "") -> str:
        v = self.h.get(name.lower())
        return v[0] if v else default

    @property
    def cseq_method(self) -> str:
        return self.get("cseq").split()[1]


SDP = (
    "v=0\r\no=- 1 1 IN IP4 127.0.0.1\r\ns=-\r\nc=IN IP4 127.0.0.1\r\nt=0 0\r\n"
    "m=audio {port} RTP/AVP 8 101\r\na=rtpmap:8 PCMA/8000\r\na=rtpmap:101 telephone-event/8000\r\n"
    "a=sendrecv\r\n"
)


class Ua:
    def __init__(
        self, user: str, password: str, pbx: tuple[str, int], name: str = "", ip: str = "127.0.0.1"
    ):
        self.user, self.password, self.pbx, self.name = user, password, pbx, name or user
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.ip = ip
        self.sock.bind((ip, 0))
        self.port = self.sock.getsockname()[1]
        self.call_id = uuid.uuid4().hex
        self.tag = uuid.uuid4().hex[:8]

    def close(self):
        self.sock.close()

    # --- обмен ---
    def send(self, text: str, to: tuple[str, int] | None = None):
        self.sock.sendto(text.encode(), to or self.pbx)

    def recv(self, timeout: float = 5.0) -> Msg | None:
        end = time.time() + timeout
        self.sock.settimeout(timeout)
        try:
            data, self.last_from = self.sock.recvfrom(65535)
        except TimeoutError:
            return None
        m = Msg(data.decode(errors="replace"))
        if not m.is_response and m.method == "OPTIONS":  # проверка доступности от Asterisk
            self.reply(m, 200, "OK")
            return self.recv(max(0.05, end - time.time()))
        return m

    def recv_until(self, pred, timeout: float = 8.0) -> Msg | None:
        end = time.time() + timeout
        while time.time() < end:
            m = self.recv(max(0.1, end - time.time()))
            if m is None:
                return None
            if pred(m):
                return m
        return None

    # --- заголовки ---
    def _via(self) -> str:
        return f"SIP/2.0/UDP {self.ip}:{self.port};branch=z9hG4bK{uuid.uuid4().hex[:12]};rport"

    def _auth(self, ch: str, method: str, uri: str, header: str) -> str:
        kv = dict(
            p.strip().split("=", 1)
            for p in ch.split(" ", 1)[1].replace('"', "").split(",")
            if "=" in p
        )
        ha1 = md5(f"{self.user}:{kv['realm']}:{self.password}")
        res = md5(f"{ha1}:{kv['nonce']}:{md5(f'{method}:{uri}')}")
        return (
            f'{header}: Digest username="{self.user}", realm="{kv["realm"]}", nonce="{kv["nonce"]}", '
            f'uri="{uri}", response="{res}", algorithm=MD5\r\n'
        )

    def _request(
        self, method, uri, to_uri, call_id, from_tag, to_tag, cseq, extra="", body="", ctype=""
    ):
        to = f"<{to_uri}>" + (f";tag={to_tag}" if to_tag else "")
        h = (
            f"{method} {uri} SIP/2.0\r\nVia: {self._via()}\r\nMax-Forwards: 70\r\n"
            f'From: "{self.name}" <sip:{self.user}@{self.ip}>;tag={from_tag}\r\nTo: {to}\r\n'
            f"Call-ID: {call_id}\r\nCSeq: {cseq} {method}\r\n"
            f"Contact: <sip:{self.user}@{self.ip}:{self.port}>\r\nUser-Agent: nodus-test\r\n{extra}"
        )
        if body:
            h += f"Content-Type: {ctype}\r\n"
        return h + f"Content-Length: {len(body)}\r\n\r\n{body}"

    # --- регистрация ---
    def register(self, expires: int = 300) -> int:
        uri = f"sip:{self.pbx[0]}:{self.pbx[1]}"
        to_uri = f"sip:{self.user}@{self.ip}"
        cseq = next(_seq)
        ex = f"Expires: {expires}\r\n"
        self.send(self._request("REGISTER", uri, to_uri, self.call_id, self.tag, "", cseq, ex))
        r = self.recv_until(lambda m: m.is_response)
        if r is None:
            return 0
        if r.status in (401, 407):
            hdr = "Authorization" if r.status == 401 else "Proxy-Authorization"
            ch = r.get("www-authenticate") or r.get("proxy-authenticate")
            cseq = next(_seq)
            extra = ex + self._auth(ch, "REGISTER", uri, hdr)
            self.send(
                self._request("REGISTER", uri, to_uri, self.call_id, self.tag, "", cseq, extra)
            )
            r = self.recv_until(lambda m: m.is_response and m.status >= 200)
        return r.status if r else 0

    # --- исходящий вызов ---
    def call(self, number: str, wait: float = 10.0):
        """Звонит; возвращает (итоговый код ответа, Call) — Call нужен для BYE при 200."""
        uri = f"sip:{number}@{self.pbx[0]}:{self.pbx[1]}"
        cid, tag, cseq = uuid.uuid4().hex, uuid.uuid4().hex[:8], next(_seq)
        body = SDP.format(port=self.port + 1000)
        self.send(
            self._request("INVITE", uri, uri, cid, tag, "", cseq, "", body, "application/sdp")
        )
        extra = ""
        end = time.time() + wait
        while time.time() < end:
            r = self.recv_until(
                lambda m: m.is_response and m.cseq_method == "INVITE", end - time.time()
            )
            if r is None:
                break
            if r.status in (401, 407):
                self._ack(uri, cid, tag, r, cseq)
                hdr = "Authorization" if r.status == 401 else "Proxy-Authorization"
                ch = r.get("www-authenticate") or r.get("proxy-authenticate")
                cseq = next(_seq)
                extra = self._auth(ch, "INVITE", uri, hdr)
                self.send(
                    self._request(
                        "INVITE", uri, uri, cid, tag, "", cseq, extra, body, "application/sdp"
                    )
                )
                continue
            if r.status < 200:
                continue
            if r.status == 200:
                self._ack(uri, cid, tag, r, cseq)
            else:
                self._ack(uri, cid, tag, r, cseq)
            return r.status, Call(self, uri, cid, tag, r.get("to").split("tag=")[-1], cseq)
        return 0, None

    def _ack(self, uri, cid, tag, r, cseq):
        to_tag = r.get("to").split("tag=")[-1] if "tag=" in r.get("to") else ""
        m = self._request("ACK", uri, uri, cid, tag, to_tag, cseq)
        self.send(m, self.last_from)

    # --- входящий вызов ---
    def wait_invite(self, timeout: float = 10.0) -> Msg | None:
        return self.recv_until(lambda m: not m.is_response and m.method == "INVITE", timeout)

    def reply(self, req: Msg, code: int, reason: str, body: str = "", to_tag: str = "") -> str:
        tag = to_tag or uuid.uuid4().hex[:8]
        to = req.get("to")
        if "tag=" not in to:
            to += f";tag={tag}"
        else:
            tag = to.split("tag=")[-1]
        vias = "".join(f"Via: {v}\r\n" for v in req.h.get("via", []))
        rr = "".join(f"Record-Route: {v}\r\n" for v in req.h.get("record-route", []))
        out = (
            f"SIP/2.0 {code} {reason}\r\n{vias}{rr}From: {req.get('from')}\r\nTo: {to}\r\n"
            f"Call-ID: {req.get('call-id')}\r\nCSeq: {req.get('cseq')}\r\n"
            f"Contact: <sip:{self.user}@{self.ip}:{self.port}>\r\n"
        )
        if body:
            out += "Content-Type: application/sdp\r\n"
        self.send(out + f"Content-Length: {len(body)}\r\n\r\n{body}", self.last_from)
        return tag

    def answer(self, req: Msg):
        tag = self.reply(req, 180, "Ringing")
        self.reply(req, 200, "OK", SDP.format(port=self.port + 1000), tag)
        return self.recv_until(lambda m: not m.is_response and m.method == "ACK", 5)

    def wait_bye(self, timeout: float = 8.0) -> bool:
        m = self.recv_until(lambda m: not m.is_response and m.method == "BYE", timeout)
        if m:
            self.reply(m, 200, "OK")
        return m is not None

    def hangup_remote_invite(self, req: Msg):
        self.reply(req, 603, "Decline")


class Call:
    def __init__(self, ua, uri, cid, tag, to_tag, cseq):
        self.ua, self.uri, self.cid, self.tag, self.to_tag, self.cseq = (
            ua,
            uri,
            cid,
            tag,
            to_tag,
            cseq,
        )

    def bye(self) -> int:
        u = self.ua
        u.send(
            u._request("BYE", self.uri, self.uri, self.cid, self.tag, self.to_tag, self.cseq + 1),
            u.last_from,
        )
        r = u.recv_until(lambda m: m.is_response and m.cseq_method == "BYE", 5)
        return r.status if r else 0
