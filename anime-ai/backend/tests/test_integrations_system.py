import json
import os
import sys
import unittest
import urllib.error
import uuid
from unittest.mock import MagicMock, patch

os.environ["DATABASE_URL"] = "sqlite:///./test_anime_ai.db"
os.environ["ENVIRONMENT"] = "test"
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient
from main import app
from database.db import Base, engine, get_db_context
from database.models import User, UserIntegration
from auth.manager import AuthManager
from auth.crypto import decrypt_secret, encrypt_secret, _derive_fernet


def _make_mock_http_response(payload: dict | list) -> MagicMock:
    resp = MagicMock()
    resp.read.return_value = json.dumps(payload).encode("utf-8")
    resp.__enter__.return_value = resp
    return resp


class TestIntegrationsSystem(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=engine)
        app.dependency_overrides.clear()
        cls.client = TestClient(app)
        cls.user_id = uuid.uuid4()
        cls.username = f"int_user_{uuid.uuid4().hex[:8]}"
        with get_db_context() as db:
            u = User(id=cls.user_id, username=cls.username, hashed_password="pw")
            db.add(u)
            db.commit()
        cls.token = AuthManager.create_access_token({"sub": cls.username})
        cls.headers = {"Authorization": f"Bearer {cls.token}"}

    def setUp(self):
        with get_db_context() as db:
            db.query(UserIntegration).filter(UserIntegration.user_id == self.user_id).delete()
            db.commit()

    def test_integrations_status_canonical_schema_all_six_implemented(self):
        """All 6 integrations must report is_implemented=True and match the canonical schema."""
        res = self.client.get("/api/v1/integrations", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        items = res.json()
        self.assertIsInstance(items, list)
        ids = {i["id"] for i in items}
        self.assertEqual(ids, {"github", "google_drive", "notion", "slack", "postgres", "jira"})

        for item in items:
            for expected_key in [
                "id", "name", "category", "description", "state", "connected",
                "account_name", "connected_at", "updated_at", "capabilities", "is_implemented"
            ]:
                self.assertIn(expected_key, item)
            self.assertTrue(item["is_implemented"], f"{item['id']} must be implemented")
            self.assertIn(item["state"], ["NOT_CONFIGURED", "DISCONNECTED"])
            self.assertFalse(item["connected"])
            self.assertIsNone(item["account_name"])

    def test_github_connect_rejects_missing_token(self):
        """Connecting GitHub without credentials must be rejected with 400."""
        res = self.client.post(
            "/api/v1/integrations/github/connect",
            json={"account_name": "fake_account"},
            headers=self.headers
        )
        self.assertEqual(res.status_code, 400)
        detail = res.json()["detail"].lower()
        self.assertTrue("access" in detail and "token" in detail)

    @patch("urllib.request.urlopen")
    def test_github_connect_successful_with_encryption_at_rest(self, mock_urlopen):
        """Valid token connects GitHub, resolves login, encrypts token at rest, and never leaks token."""
        mock_urlopen.return_value = _make_mock_http_response({"login": "octocat", "id": 583231})

        raw_token = "ghp_realValidToken1234567890"
        res = self.client.post(
            "/api/v1/integrations/github/connect",
            json={"access_token": raw_token},
            headers=self.headers
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()

        self.assertEqual(data["id"], "github")
        self.assertEqual(data["state"], "CONNECTED")
        self.assertTrue(data["connected"])
        self.assertEqual(data["account_name"], "octocat")
        self.assertNotIn("access_token", data)
        self.assertNotIn("encrypted_token", data)
        self.assertNotIn(raw_token, json.dumps(data))

        with get_db_context() as db:
            rec = db.query(UserIntegration).filter(
                UserIntegration.user_id == self.user_id,
                UserIntegration.provider == "github"
            ).first()
            self.assertIsNotNone(rec)
            self.assertTrue(rec.connected)
            self.assertNotIn(raw_token, str(rec.config_json))
            enc = rec.config_json.get("encrypted_token")
            self.assertIsNotNone(enc)
            self.assertEqual(decrypt_secret(enc), raw_token)

    def test_disconnect_integration(self):
        """Disconnecting integration revokes connection and clears credentials."""
        res = self.client.post("/api/v1/integrations/github/disconnect", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertFalse(data["connected"])
        self.assertIn(data["state"], ["NOT_CONFIGURED", "DISCONNECTED"])

    @patch("urllib.request.urlopen")
    def test_google_drive_connect_list_files_and_oauth_refresh(self, mock_urlopen):
        """Google Drive validates /drive/v3/about, lists files, and refreshes expired tokens on 401."""
        mock_urlopen.return_value = _make_mock_http_response(
            {"user": {"displayName": "Ada Lovelace", "emailAddress": "ada@example.com"}}
        )
        raw_access = "ya29.initial_drive_access_token"
        raw_refresh = "1//0g_drive_refresh_token"
        connect_res = self.client.post(
            "/api/v1/integrations/google_drive/connect",
            json={"access_token": raw_access, "refresh_token": raw_refresh},
            headers=self.headers,
        )
        self.assertEqual(connect_res.status_code, 200)
        self.assertTrue(connect_res.json()["connected"])
        self.assertEqual(connect_res.json()["account_name"], "ada@example.com")
        self.assertNotIn(raw_access, json.dumps(connect_res.json()))
        self.assertNotIn(raw_refresh, json.dumps(connect_res.json()))

        # Simulate initial 401 on /drive/v3/files, followed by OAuth token refresh, then success
        err_401 = urllib.error.HTTPError(
            url="https://www.googleapis.com/drive/v3/files",
            code=401,
            msg="Unauthorized",
            hdrs={},
            fp=None,
        )
        refresh_resp = _make_mock_http_response({"access_token": "ya29.refreshed_drive_token", "expires_in": 3600})
        files_resp = _make_mock_http_response(
            {"files": [{"id": "file_1", "name": "Architecture.pdf", "mimeType": "application/pdf"}]}
        )
        mock_urlopen.side_effect = [err_401, refresh_resp, files_resp]

        with patch.dict(os.environ, {"GOOGLE_CLIENT_ID": "gid", "GOOGLE_CLIENT_SECRET": "gsec"}):
            list_res = self.client.get("/api/v1/integrations/google_drive/files", headers=self.headers)
        self.assertEqual(list_res.status_code, 200)
        body = list_res.json()
        self.assertTrue(body["connected"])
        self.assertEqual(len(body["files"]), 1)
        self.assertEqual(body["files"][0]["name"], "Architecture.pdf")

        # Verify rotated token is persisted encrypted
        with get_db_context() as db:
            rec = db.query(UserIntegration).filter_by(user_id=self.user_id, provider="google_drive").first()
            self.assertNotIn("ya29.refreshed_drive_token", json.dumps(rec.config_json))
            self.assertEqual(decrypt_secret(rec.config_json["encrypted_token"]), "ya29.refreshed_drive_token")

    @patch("urllib.request.urlopen")
    def test_notion_connect_pages_and_revocation_transition(self, mock_urlopen):
        """Notion validates /v1/users/me, searches pages, and transitions to ERROR on 401 revocation."""
        mock_urlopen.return_value = _make_mock_http_response(
            {"id": "bot_123", "name": "Sakura Bot", "bot": {"workspace_name": "Engineering Wiki"}}
        )
        secret_tok = "ntn_secret_notion_token_abc123"
        c_res = self.client.post(
            "/api/v1/integrations/notion/connect",
            json={"access_token": secret_tok},
            headers=self.headers,
        )
        self.assertEqual(c_res.status_code, 200)
        self.assertEqual(c_res.json()["account_name"], "Engineering Wiki")

        mock_urlopen.return_value = _make_mock_http_response(
            {"results": [{"id": "page-1", "object": "page", "url": "https://notion.so/page-1"}]}
        )
        p_res = self.client.get("/api/v1/integrations/notion/pages", headers=self.headers)
        self.assertEqual(p_res.status_code, 200)
        self.assertTrue(p_res.json()["connected"])
        self.assertEqual(len(p_res.json()["pages"]), 1)

        # Simulate revoked Notion token (401)
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url="https://api.notion.com/v1/search", code=401, msg="Unauthorized", hdrs={}, fp=None
        )
        rev_res = self.client.get("/api/v1/integrations/notion/pages", headers=self.headers)
        self.assertEqual(rev_res.status_code, 200)
        self.assertFalse(rev_res.json()["connected"])

        status_res = self.client.get("/api/v1/integrations", headers=self.headers)
        notion_item = next(i for i in status_res.json() if i["id"] == "notion")
        self.assertEqual(notion_item["state"], "ERROR")
        self.assertFalse(notion_item["connected"])

    @patch("urllib.request.urlopen")
    def test_slack_connect_channels_rotation_and_revocation(self, mock_urlopen):
        """Slack verifies auth.test, rotates expired tokens via oauth.v2.access, and marks revoked tokens ERROR."""
        mock_urlopen.return_value = _make_mock_http_response(
            {"ok": True, "team": "Sakura HQ", "user": "sakura_bot"}
        )
        c_res = self.client.post(
            "/api/v1/integrations/slack/connect",
            json={"access_token": "xoxb-valid-token", "refresh_token": "xoxe-refresh-token"},
            headers=self.headers,
        )
        self.assertEqual(c_res.status_code, 200)
        self.assertEqual(c_res.json()["account_name"], "sakura_bot (Sakura HQ)")

        # Token rotation on token_expired
        mock_urlopen.side_effect = [
            _make_mock_http_response({"ok": False, "error": "token_expired"}),
            _make_mock_http_response({"ok": True, "access_token": "xoxb-rotated-token", "refresh_token": "xoxe-new"}),
            _make_mock_http_response({"ok": True, "channels": [{"id": "C01", "name": "general", "is_private": False, "num_members": 12}]}),
        ]
        with patch.dict(os.environ, {"SLACK_CLIENT_ID": "sid", "SLACK_CLIENT_SECRET": "ssec"}):
            ch_res = self.client.get("/api/v1/integrations/slack/channels", headers=self.headers)
        self.assertEqual(ch_res.status_code, 200)
        self.assertTrue(ch_res.json()["connected"])
        self.assertEqual(ch_res.json()["channels"][0]["name"], "general")

        # Revocation on token_revoked
        mock_urlopen.side_effect = [_make_mock_http_response({"ok": False, "error": "token_revoked"})]
        rev_res = self.client.get("/api/v1/integrations/slack/channels", headers=self.headers)
        self.assertFalse(rev_res.json()["connected"])

    @patch("urllib.request.urlopen")
    def test_jira_ssrf_protection_and_verified_issues_flow(self, mock_urlopen):
        """Jira blocks non-HTTPS, loopback, metadata IPs, and private networks while allowing valid Cloud sites."""
        blocked_sites = [
            "http://company.atlassian.net",
            "https://localhost",
            "https://127.0.0.1",
            "https://169.254.169.254",
            "https://10.0.0.5",
            "https://internal-jira",
        ]
        for bad_url in blocked_sites:
            with self.subTest(site_url=bad_url):
                r = self.client.post(
                    "/api/v1/integrations/jira/connect",
                    json={"site_url": bad_url, "email": "dev@company.com", "api_token": "jira_secret"},
                    headers=self.headers,
                )
                self.assertEqual(r.status_code, 400, f"Expected SSRF rejection for {bad_url}")

        mock_urlopen.return_value = _make_mock_http_response(
            {"accountId": "acc-1", "emailAddress": "dev@company.com", "displayName": "Dev User"}
        )
        with patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("104.192.141.1", 443))]):
            ok_res = self.client.post(
                "/api/v1/integrations/jira/connect",
                json={
                    "site_url": "https://company.atlassian.net",
                    "email": "dev@company.com",
                    "api_token": "atlassian_secret_tok_999",
                },
                headers=self.headers,
            )
            self.assertEqual(ok_res.status_code, 200)
            self.assertTrue(ok_res.json()["connected"])
            self.assertNotIn("atlassian_secret_tok_999", json.dumps(ok_res.json()))

            mock_urlopen.return_value = _make_mock_http_response(
                {
                    "issues": [
                        {
                            "key": "SAK-42",
                            "fields": {
                                "summary": "Harden outbox worker",
                                "status": {"name": "Done"},
                                "priority": {"name": "High"},
                                "updated": "2026-11-28T12:00:00Z",
                            },
                        }
                    ]
                }
            )
            iss_res = self.client.get("/api/v1/integrations/jira/issues", headers=self.headers)
            self.assertEqual(iss_res.status_code, 200)
            self.assertTrue(iss_res.json()["connected"])
            self.assertEqual(iss_res.json()["issues"][0]["key"], "SAK-42")

    def test_postgres_ssrf_self_db_and_readonly_sql_guards(self):
        """PostgreSQL blocks internal/private hosts, blocks platform DATABASE_URL, and enforces read-only SELECTs."""
        for bad_host in ["localhost", "postgres", "127.0.0.1", "169.254.169.254", "192.168.1.20"]:
            with self.subTest(host=bad_host):
                res = self.client.post(
                    "/api/v1/integrations/postgres/connect",
                    json={
                        "host": bad_host,
                        "port": 5432,
                        "database": "analytics",
                        "username": "readonly",
                        "password": "secret",
                    },
                    headers=self.headers,
                )
                self.assertEqual(res.status_code, 400)

        # Block connecting to Sakura AI's own primary DATABASE_URL even if public host
        with patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("34.72.10.20", 5432))]):
            with patch.dict(os.environ, {"DATABASE_URL": "postgresql://admin:pw@db.sakura.example.com:5432/sakura_prod"}):
                self_res = self.client.post(
                    "/api/v1/integrations/postgres/connect",
                    json={
                        "host": "db.sakura.example.com",
                        "port": 5432,
                        "database": "sakura_prod",
                        "username": "readonly",
                        "password": "secret",
                    },
                    headers=self.headers,
                )
                self.assertEqual(self_res.status_code, 400)
                self.assertIn("internal system database", self_res.json()["detail"].lower())

        # Valid external read-only connection + schema + query + SQL mutation blocking
        mock_conn = MagicMock()
        mock_cur = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur
        mock_cur.fetchone.return_value = ("analyst", "warehouse")

        with patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("34.72.10.99", 5432))]), patch(
            "psycopg2.connect", return_value=mock_conn
        ) as mock_pg_connect:
            c_res = self.client.post(
                "/api/v1/integrations/postgres/connect",
                json={
                    "host": "warehouse.example.com",
                    "port": 5432,
                    "database": "warehouse",
                    "username": "analyst",
                    "password": "pg_super_secret_password",
                    "sslmode": "require",
                },
                headers=self.headers,
            )
            self.assertEqual(c_res.status_code, 200)
            self.assertTrue(c_res.json()["connected"])
            self.assertEqual(c_res.json()["account_name"], "analyst@warehouse.example.com/warehouse")
            self.assertNotIn("pg_super_secret_password", json.dumps(c_res.json()))
            self.assertIn("default_transaction_read_only=on", mock_pg_connect.call_args.kwargs.get("options", ""))

            # Schema inspection
            mock_cur.fetchall.return_value = [("public", "events", "id", "uuid"), ("public", "events", "created_at", "timestamp")]
            sch_res = self.client.get("/api/v1/integrations/postgres/schema", headers=self.headers)
            self.assertEqual(sch_res.status_code, 200)
            self.assertEqual(sch_res.json()["tables"][0]["table"], "public.events")

            # Prohibited mutating / multi-statement queries rejected before execution
            for bad_sql in [
                "DROP TABLE events",
                "DELETE FROM events",
                "UPDATE events SET id = NULL",
                "SELECT 1; DROP TABLE users",
                "SELECT pg_read_file('/etc/passwd')",
            ]:
                q_bad = self.client.post(
                    "/api/v1/integrations/postgres/query",
                    json={"query": bad_sql},
                    headers=self.headers,
                )
                self.assertEqual(q_bad.status_code, 400, f"Expected 400 for prohibited SQL: {bad_sql}")

            # Valid analytical SELECT succeeds
            mock_cur.description = [("total_events",)]
            mock_cur.fetchmany.return_value = [(42,)]
            q_ok = self.client.post(
                "/api/v1/integrations/postgres/query",
                json={"query": "SELECT COUNT(*) AS total_events FROM public.events;"},
                headers=self.headers,
            )
            self.assertEqual(q_ok.status_code, 200)
            self.assertEqual(q_ok.json()["columns"], ["total_events"])
            self.assertEqual(q_ok.json()["rows"], [[42]])

    def test_integration_encryption_independent_from_jwt(self):
        """Integration encryption uses INTEGRATION_ENCRYPTION_KEY and is decoupled from JWT_SECRET."""
        secret_text = "github_pat_super_secret_token_value_12345"
        int_key_1 = "integration-secret-key-number-one-abcdef123"
        encrypted = encrypt_secret(secret_text, custom_key=int_key_1)
        self.assertIn("version", encrypted)
        self.assertIn("ciphertext", encrypted)

        decrypted = decrypt_secret(encrypted, custom_key=int_key_1)
        self.assertEqual(decrypted, secret_text)

        wrong_key = "completely-wrong-key-that-should-fail-gracefully"
        self.assertEqual(decrypt_secret(encrypted, custom_key=wrong_key), "")

    def test_legacy_jwt_derived_ciphertext_migration(self):
        """Legacy ciphertexts encrypted directly with JWT_SECRET decrypt via backward compatibility."""
        from config.settings import get_settings
        settings = get_settings()
        legacy_fernet = _derive_fernet(settings.jwt_secret)
        raw_token = "legacy_ghp_pat_token_legacy_format"
        legacy_ct = legacy_fernet.encrypt(raw_token.encode("utf-8")).decode("utf-8")
        self.assertEqual(decrypt_secret(legacy_ct), raw_token)

    def test_github_isolation_never_falls_back_to_server_token(self):
        """User integration must never silently fall back to server-level GITHUB_TOKEN."""
        with patch.dict(os.environ, {"GITHUB_TOKEN": "ghp_serverLevelAdminTokenDoNotLeak"}):
            res = self.client.get("/api/v1/integrations/github/repos", headers=self.headers)
            self.assertEqual(res.status_code, 200)
            self.assertFalse(res.json()["connected"])

            with get_db_context() as db:
                integ = UserIntegration(
                    user_id=self.user_id,
                    provider="github",
                    account_name="test_account",
                    connected=True,
                    config_json={}
                )
                db.add(integ)
                db.commit()

            res2 = self.client.get("/api/v1/integrations/github/repos", headers=self.headers)
            self.assertEqual(res2.status_code, 200)
            self.assertFalse(res2.json()["connected"])
            self.assertIn("no authenticated github access token", res2.json().get("error", "").lower())

    @patch("urllib.request.urlopen")
    def test_github_repos_401_marks_integration_error(self, mock_urlopen):
        """When GitHub returns 401 HTTPError, integration is updated to connected=False and health_status=ERROR."""
        with get_db_context() as db:
            integ = UserIntegration(
                user_id=self.user_id,
                provider="github",
                account_name="test_revoked_account",
                connected=True,
                config_json={"encrypted_token": encrypt_secret("ghp_revokedToken12345")}
            )
            db.add(integ)
            db.commit()

        mock_urlopen.side_effect = urllib.error.HTTPError(
            url="https://api.github.com/user/repos",
            code=401,
            msg="Unauthorized",
            hdrs={},
            fp=None
        )

        res = self.client.get("/api/v1/integrations/github/repos", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertFalse(data["connected"])
        self.assertIn("expired or revoked", data.get("error", "").lower())

        with get_db_context() as db:
            db_integ = db.query(UserIntegration).filter(
                UserIntegration.user_id == self.user_id,
                UserIntegration.provider == "github"
            ).first()
            self.assertFalse(db_integ.connected)
            self.assertEqual(db_integ.config_json.get("health_status"), "ERROR")

    @patch("urllib.request.urlopen")
    def test_github_repos_upgrades_legacy_secret(self, mock_urlopen):
        """Reading repositories with legacy JWT-derived secret upgrades envelope in DB."""
        from config.settings import get_settings
        settings = get_settings()
        legacy_fernet = _derive_fernet(settings.jwt_secret)
        raw_token = "ghp_legacyTokenToBeUpgraded"
        legacy_ct = legacy_fernet.encrypt(raw_token.encode("utf-8")).decode("utf-8")

        with get_db_context() as db:
            integ = UserIntegration(
                user_id=self.user_id,
                provider="github",
                account_name="legacy_account",
                connected=True,
                config_json={"encrypted_token": legacy_ct}
            )
            db.add(integ)
            db.commit()

        mock_urlopen.side_effect = None
        mock_urlopen.return_value = _make_mock_http_response(
            [{"name": "my-repo", "full_name": "legacy_account/my-repo", "default_branch": "main", "clone_url": "https://github.com/legacy_account/my-repo.git", "private": False}]
        )

        res = self.client.get("/api/v1/integrations/github/repos", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json()["connected"])

        with get_db_context() as db:
            db_integ = db.query(UserIntegration).filter(
                UserIntegration.user_id == self.user_id,
                UserIntegration.provider == "github"
            ).first()
            upgraded_enc = db_integ.config_json.get("encrypted_token")
            self.assertIn('"version": 1', upgraded_enc)
            self.assertIn('"ciphertext":', upgraded_enc)


if __name__ == "__main__":
    unittest.main()
