import json
import stat
from unittest import mock

import requests

from config import oauth_config, settings
from core.errors import AuthError, ConfigError
from core.log import redact
from security import credential_manager as store
from security import oauth
from tests.base import FakeCase
from tests.fake_google import EMAIL, approve


class OAuthTest(FakeCase):
    def login(self):
        self.install_client()
        return oauth.login()

    def expire(self):
        data = json.loads(store.read_token(EMAIL))
        data["expiry"] = "2020-01-01T00:00:00Z"
        store.save_token(EMAIL, json.dumps(data))

    def test_login_saves_private_token(self):
        self.assertEqual(self.login(), EMAIL)
        self.assertEqual(store.active_account(), EMAIL)
        files = [settings.CLIENT_FILE, *settings.TOKEN_DIR.glob("*.json")]
        self.assertEqual(len(files), 2)
        for f in files:
            self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(settings.TOKEN_DIR.stat().st_mode), 0o700)
        self.assertEqual(self.google.auth_query["access_type"], "offline")
        self.assertEqual(self.google.auth_query["code_challenge_method"], "S256")

    def remote(self, *answers):
        """answers: teks yang ditempel, atau fungsi dari alamat login."""
        self.install_client()
        info, queue = {}, list(answers)

        def ask():
            a = queue.pop(0)
            return a(info["paste"]) if callable(a) else a
        with mock.patch.dict("os.environ", {"DISPLAY": ""}):
            return oauth.login(on_stage=lambda s, i="": info.update({s: i}), ask_redirect=ask)

    def test_remote_login(self):
        self.assertEqual(self.remote("ngawur", lambda u: "  " + approve(u) + "\n"), EMAIL)
        self.assertEqual(self.google.auth_query["redirect_uri"], oauth.REMOTE_REDIRECT)
        self.assertEqual(store.active_account(), EMAIL)

    def test_remote_login_rejected(self):
        with self.assertRaisesRegex(AuthError, "Test users"):
            self.remote("http://127.0.0.1:53682/?error=access_denied&state=x")
        with self.assertRaisesRegex(AuthError, "percobaan login lain"):
            self.remote(*["http://127.0.0.1:53682/?code=curian&state=palsu"] * 3)
        self.assertEqual((self.google.grants, store.accounts()), ([], []))

    def test_login_without_send_permission(self):
        self.google.scope = "openid"
        with self.assertRaisesRegex(AuthError, "Izin mengirim"):
            self.login()
        self.assertEqual(store.accounts(), [])

    def test_valid_token_not_refreshed(self):
        self.login()
        oauth.load(EMAIL)
        self.assertEqual(self.google.grants, ["authorization_code"])

    def test_expired_token_refreshed_and_saved(self):
        self.login()
        self.expire()
        creds = oauth.load(EMAIL)
        self.assertEqual(self.google.grants[-1], "refresh_token")
        self.assertEqual(oauth.fetch_email(creds), EMAIL)
        self.assertEqual(json.loads(store.read_token(EMAIL))["token"], creds.token)

    def test_revoked_refresh_token(self):
        self.login()
        self.expire()
        self.google.refresh_ok = False
        with self.assertRaisesRegex(AuthError, "kedaluwarsa"):
            oauth.load(EMAIL)

    def test_offline(self):
        self.login()
        with mock.patch.object(oauth_config, "USERINFO_URL", "http://127.0.0.1:9/x"):
            with self.assertRaisesRegex(AuthError, "koneksi internet"):
                oauth.fetch_email(oauth.load(EMAIL))

    def test_logout_revokes_and_deletes(self):
        self.login()
        self.assertTrue(oauth.logout(EMAIL))
        self.assertEqual(self.google.revoked, ["segar-rahasia"])
        self.assertEqual(store.accounts(), [])
        self.assertIsNone(store.active_account())

    def test_logout_offline_still_deletes(self):
        self.login()
        with mock.patch.object(oauth.requests, "post", side_effect=requests.ConnectionError):
            self.assertFalse(oauth.logout(EMAIL))
        self.assertEqual(store.accounts(), [])

    def test_switch_account(self):
        store.save_token("a@gmail.com", "{}")
        store.save_token("b@gmail.com", "{}")
        store.set_active("B@gmail.com")
        self.assertEqual(store.active_account(), "b@gmail.com")
        store.delete_token("b@gmail.com")
        self.assertEqual(store.active_account(), "a@gmail.com")
        with self.assertRaises(AuthError):
            store.set_active("tidakada@gmail.com")

    def test_loose_permission_is_fixed(self):
        store.save_token("a@gmail.com", "{}")
        f = next(settings.TOKEN_DIR.glob("*.json"))
        f.chmod(0o644)
        store.read_token("a@gmail.com")
        self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o600)

    def test_bad_client_files(self):
        evil = self.google.client_json()
        evil["installed"]["token_uri"] = "https://jahat.example/token"
        for data in ({"web": {}}, {"installed": {}}, [], evil):
            f = self.tmp() / "c.json"
            f.write_text(json.dumps(data))
            with self.assertRaises(ConfigError):
                store.install_client(f)

    def test_log_redaction(self):
        text = redact('ya29.abc-1 Bearer xyz {"refresh_token": "1//0abc", "client_secret": "GOCSPX-zz"} code=4/0A&x')
        for secret in ("ya29", "xyz", "0abc", "zz", "4/0A"):
            self.assertNotIn(secret, text)
