"""Server Google tiruan (OAuth, userinfo, upload resumable Gmail) di localhost."""
import http.client
import json
import os
import re
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock
from urllib.parse import parse_qs, urlencode, urlsplit

from config import oauth_config
from core import gmail_client

EMAIL = "pengirim@gmail.com"


class FakeGoogle:
    def __init__(self):
        self.messages = []          # email yang benar-benar "terkirim"
        self.sessions = {}
        self.faults = []            # dipakai satu per satu: lihat Handler.do_PUT / do_POST
        self.grants = []            # grant_type yang diterima /token
        self.revoked = []
        self.refresh_ok = True
        self.scope = " ".join(oauth_config.SCOPES)
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def reply(self, code, body=b"", **headers):
                if not isinstance(body, bytes):
                    body = json.dumps(body).encode()
                self.send_response(code)
                for k, v in headers.items():
                    self.send_header(k.replace("_", "-"), v)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def body(self):
                return self.rfile.read(int(self.headers.get("Content-Length") or 0))

            def drop(self):
                self.close_connection = True
                self.connection.shutdown(2)

            def api_error(self, code, reason):
                self.reply(code, {"error": {"code": code, "errors": [{"reason": reason}]}})

            def fault(self, *names):
                if fake.faults and fake.faults[0] in names:
                    return fake.faults.pop(0)

            def do_GET(self):
                url = urlsplit(self.path)
                if url.path == "/auth":
                    q = {k: v[0] for k, v in parse_qs(url.query).items()}
                    fake.auth_query = q
                    self.reply(302, Location=q["redirect_uri"] + "?" + urlencode(
                        {"state": q["state"], "code": "kode", "scope": fake.scope}))
                elif url.path == "/userinfo":
                    good = self.headers.get("Authorization", "").startswith("Bearer akses")
                    self.reply(200 if good else 401, {"email": EMAIL} if good else {})
                else:
                    self.reply(404)

            def do_POST(self):
                body = self.body()
                path = urlsplit(self.path).path
                if path == "/token":
                    grant = parse_qs(body.decode())["grant_type"][0]
                    fake.grants.append(grant)
                    if grant == "refresh_token" and not fake.refresh_ok:
                        return self.reply(400, {"error": "invalid_grant"})
                    data = {"access_token": f"akses-{len(fake.grants)}", "expires_in": 3600,
                            "token_type": "Bearer", "scope": fake.scope}
                    if grant == "authorization_code":
                        data["refresh_token"] = "segar-rahasia"
                    return self.reply(200, data)
                if path == "/revoke":
                    fake.revoked.append(parse_qs(body.decode())["token"][0])
                    return self.reply(200, {})
                if path == "/upload/gmail/v1/users/me/messages/send":
                    if f := self.fault("rate", "daily", "disabled", "start500"):
                        return self.api_error(*{"rate": (429, "rateLimitExceeded"),
                                                "daily": (403, "dailyLimitExceeded"),
                                                "disabled": (403, "accessNotConfigured"),
                                                "start500": (500, "backendError")}[f])
                    sid = str(len(fake.sessions))
                    fake.sessions[sid] = {"data": b"", "id": None}
                    return self.reply(200, Location=f"{fake.url}/session/{sid}")
                self.reply(404)

            def do_PUT(self):
                s = fake.sessions[self.path.rsplit("/", 1)[1]]
                body = self.body()
                rng = self.headers["Content-Range"]
                total = int(rng.rsplit("/", 1)[1])
                if not rng.startswith("bytes */"):
                    start = int(re.match(r"bytes (\d+)-", rng)[1])
                    if self.fault("drop_before"):
                        return self.drop()
                    if self.fault("chunk500"):
                        return self.api_error(503, "backendError")
                    assert start == len(s["data"]), "offset upload salah"
                    s["data"] += body
                    if len(s["data"]) == total:
                        s["id"] = f"msg-{len(fake.messages)}"
                        fake.messages.append(s["data"])
                        if self.fault("drop_after"):      # terkirim, tetapi jawaban hilang
                            return self.drop()
                elif self.fault("query_drop"):
                    return self.drop()
                if s["id"]:
                    return self.reply(200, {"id": s["id"], "labelIds": ["SENT"]})
                h = {"Range": f"bytes=0-{len(s['data']) - 1}"} if s["data"] else {}
                self.reply(308, **h)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def client_json(self):
        return {"installed": {"client_id": "id-tes", "client_secret": "GOCSPX-tes",
                              "auth_uri": self.url + "/auth", "token_uri": self.url + "/token",
                              "redirect_uris": ["http://localhost"]}}


class RoutedHttp(gmail_client.UploadHttp):
    base = ""

    def request(self, uri, *args, **kwargs):
        return super().request(uri.replace("https://gmail.googleapis.com", self.base), *args, **kwargs)


class FakeBrowser:
    def open(self, url, **_):
        threading.Thread(target=lambda: urllib.request.urlopen(url, timeout=10).read(), daemon=True).start()
        return True


def approve(url):
    """Setujui login di 'perangkat lain'; kembalikan alamat 127.0.0.1 yang gagal dibuka di sana."""
    conn = http.client.HTTPConnection(urlsplit(url).netloc, timeout=10)
    conn.request("GET", url[url.index("/auth"):])
    location = conn.getresponse().getheader("Location")
    conn.close()
    return location


def patches(url):
    """Arahkan seluruh alamat Google ke server tiruan."""
    original = gmail_client.make_http

    def make_http():
        h = original(RoutedHttp)
        h.base = url
        return h
    return [mock.patch.object(oauth_config, "USERINFO_URL", url + "/userinfo"),
            mock.patch.object(oauth_config, "REVOKE_URL", url + "/revoke"),
            mock.patch.object(oauth_config, "TRUSTED_HOSTS", {"127.0.0.1"}),
            mock.patch.object(gmail_client, "make_http", make_http),
            mock.patch("google.oauth2.credentials._GOOGLE_OAUTH2_TOKEN_ENDPOINT", url + "/token"),
            mock.patch("webbrowser.get", lambda *a: FakeBrowser()),
            mock.patch.dict(os.environ, {"OAUTHLIB_INSECURE_TRANSPORT": "1", "DISPLAY": os.environ.get("NEXUS_TEST_DISPLAY", ":0"),
                                         "WAYLAND_DISPLAY": ""})]
