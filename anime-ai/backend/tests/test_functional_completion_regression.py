import io
import os
import sys
import unittest
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

os.environ["DATABASE_URL"] = "sqlite:///./test_anime_ai.db"
os.environ["ENVIRONMENT"] = "test"
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient
from main import app
from database.db import Base, engine, get_db_context
from database.models import Conversation, Document, User
from auth.manager import AuthManager


class TestFunctionalCompletionRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=engine)
        app.dependency_overrides.clear()
        cls.client = TestClient(app)

    def _register_and_login(self, prefix: str = "fc_user"):
        suffix = uuid.uuid4().hex[:8]
        username = f"{prefix}_{suffix}"
        email = f"{username}@example.com"
        password = "InitialPass123!"
        reg = self.client.post(
            "/api/v1/auth/register",
            json={"username": username, "email": email, "password": password},
        )
        self.assertEqual(reg.status_code, 200, reg.text)
        tok_res = self.client.post(
            "/api/v1/auth/token",
            data={"username": username, "password": password},
        )
        self.assertEqual(tok_res.status_code, 200, tok_res.text)
        token = tok_res.json()["access_token"]
        return username, email, password, {"Authorization": f"Bearer {token}"}

    def test_auth_me_profile_email_login_and_password_update(self):
        """Users can read /auth/me, login by email or username, and securely update email & password."""
        username, email, password, headers = self._register_and_login("profile_u")

        # Duplicate email registration is rejected
        dup = self.client.post(
            "/api/v1/auth/register",
            json={"username": f"other_{uuid.uuid4().hex[:6]}", "email": email, "password": "InitialPass123!"},
        )
        self.assertEqual(dup.status_code, 400)

        # GET /auth/me returns profile without password hash
        me = self.client.get("/api/v1/auth/me", headers=headers)
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["username"], username)
        self.assertEqual(me.json()["email"], email)
        self.assertNotIn("hashed_password", me.json())

        # Login with email works
        email_login = self.client.post(
            "/api/v1/auth/token",
            data={"username": email, "password": password},
        )
        self.assertEqual(email_login.status_code, 200)

        # Updating email or password with wrong current_password fails with 403
        bad_patch = self.client.patch(
            "/api/v1/auth/me",
            json={"email": f"new_{email}", "current_password": "WrongPassword999"},
            headers=headers,
        )
        self.assertEqual(bad_patch.status_code, 403)

        # Updating both email and password with valid current_password succeeds
        new_email = f"updated_{uuid.uuid4().hex[:6]}@example.com"
        new_password = "RotatedPassword456!"
        ok_patch = self.client.patch(
            "/api/v1/auth/me",
            json={
                "email": new_email,
                "current_password": password,
                "new_password": new_password,
            },
            headers=headers,
        )
        self.assertEqual(ok_patch.status_code, 200, ok_patch.text)
        self.assertEqual(ok_patch.json()["email"], new_email)

        # Old password fails, new email + new password succeeds
        old_login = self.client.post(
            "/api/v1/auth/token",
            data={"username": new_email, "password": password},
        )
        self.assertIn(old_login.status_code, (400, 401))

        new_login = self.client.post(
            "/api/v1/auth/token",
            data={"username": new_email, "password": new_password},
        )
        self.assertEqual(new_login.status_code, 200)

    def test_private_intent_chat_stream_fails_closed_without_cloud_leak(self):
        """Private local_private intent returns 503 immediately when Ollama is unconfigured and never calls cloud."""
        _, _, _, headers = self._register_and_login("priv_u")
        conv_res = self.client.post("/api/v1/conversations?character_id=sakura", headers=headers)
        self.assertEqual(conv_res.status_code, 200)
        conv_id = conv_res.json()["id"]

        from api.routes import llm_router
        mock_cloud = MagicMock()
        with patch.dict(llm_router.providers, {"groq": mock_cloud}, clear=True):
            res = self.client.post(
                "/api/v1/chat/stream",
                json={
                    "conversation_id": conv_id,
                    "message": "Analyze confidential internal payroll record",
                    "intent": "local_private",
                },
                headers=headers,
            )
            self.assertEqual(res.status_code, 503)
            self.assertIn("private local model", res.json()["detail"].lower())
            mock_cloud.stream.assert_not_called()
            mock_cloud.stream_messages.assert_not_called()

    def test_deleting_document_blocks_download_preview_rename_and_reindex(self):
        """Documents marked DELETING return 404 across download, thumbnail, content, rename, and index endpoints."""
        username, _, _, headers = self._register_and_login("del_guard")
        with get_db_context() as db:
            user = db.query(User).filter_by(username=username).first()
            doc_id = uuid.uuid4()
            storage_key = f"users/{user.id}/documents/{doc_id}_pending_delete.txt"
            doc = Document(
                id=doc_id,
                user_id=user.id,
                filename="pending_delete.txt",
                mime_type="text/plain",
                storage_path=storage_key,
                storage_backend="local",
                storage_key=storage_key,
                storage_size=12,
                deletion_status="DELETING",
            )
            db.add(doc)
            db.commit()

        fid = str(doc_id)
        self.assertEqual(self.client.get(f"/api/v1/library/files/{fid}/download", headers=headers).status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/library/files/{fid}/thumbnail", headers=headers).status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/library/files/{fid}/content", headers=headers).status_code, 404)
        self.assertEqual(
            self.client.patch(f"/api/v1/library/files/{fid}", json={"name": "renamed.txt"}, headers=headers).status_code,
            404,
        )
        self.assertEqual(self.client.post(f"/api/v1/library/files/{fid}/index", headers=headers).status_code, 404)

    def test_audio_transcribe_distinguishes_503_400_and_silent_200(self):
        """Audio endpoint returns 503 when unconfigured, 400 on BadRequestError, and 200 on silent audio."""
        _, _, _, headers = self._register_and_login("audio_u")
        wav_bytes = b"RIFF$\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00D\xac\x00\x00\x88X\x01\x00\x02\x00\x10\x00data\x00\x00\x00\x00"

        # 1. Neither GROQ_API_KEY nor OPENAI_API_KEY configured -> 503
        with patch.dict(os.environ, {"GROQ_API_KEY": "", "OPENAI_API_KEY": ""}, clear=False):
            r_unconf = self.client.post(
                "/api/v1/audio/transcribe",
                files={"file": ("clip.wav", io.BytesIO(wav_bytes), "audio/wav")},
                headers=headers,
            )
            self.assertEqual(r_unconf.status_code, 503)

        # 2. Invalid/corrupt client audio raising BadRequestError -> 400 (NOT 503)
        import openai
        import httpx

        bad_req = openai.BadRequestError(
            message="could not process audio file",
            response=httpx.Response(400, request=httpx.Request("POST", "https://api.groq.com/openai/v1/audio/transcriptions")),
            body={"error": {"message": "could not process audio file"}},
        )
        mock_client = MagicMock()
        mock_client.audio.transcriptions.create = AsyncMock(side_effect=bad_req)

        with patch.dict(os.environ, {"GROQ_API_KEY": "gsk_test_key", "OPENAI_API_KEY": ""}, clear=False), patch(
            "api.audio.AsyncOpenAI", return_value=mock_client
        ):
            r_bad = self.client.post(
                "/api/v1/audio/transcribe",
                files={"file": ("corrupt.webm", io.BytesIO(b"not-valid-audio-bytes"), "audio/webm")},
                headers=headers,
            )
            self.assertEqual(r_bad.status_code, 400)

        # 3. Upstream failure when configured -> 502
        mock_client.audio.transcriptions.create = AsyncMock(side_effect=RuntimeError("upstream timeout"))
        with patch.dict(os.environ, {"GROQ_API_KEY": "gsk_test_key", "OPENAI_API_KEY": ""}, clear=False), patch(
            "api.audio.AsyncOpenAI", return_value=mock_client
        ):
            r_gw = self.client.post(
                "/api/v1/audio/transcribe",
                files={"file": ("clip.wav", io.BytesIO(wav_bytes), "audio/wav")},
                headers=headers,
            )
            self.assertEqual(r_gw.status_code, 502)

        # 4. Silent audio returning empty string -> 200 {"text": "", "provider": "groq-whisper-large-v3"}
        silent_resp = MagicMock()
        silent_resp.text = "   "
        mock_client.audio.transcriptions.create = AsyncMock(return_value=silent_resp)
        with patch.dict(os.environ, {"GROQ_API_KEY": "gsk_test_key", "OPENAI_API_KEY": ""}, clear=False), patch(
            "api.audio.AsyncOpenAI", return_value=mock_client
        ):
            r_silent = self.client.post(
                "/api/v1/audio/transcribe",
                files={"file": ("silent.wav", io.BytesIO(wav_bytes), "audio/wav")},
                headers=headers,
            )
            self.assertEqual(r_silent.status_code, 200)
            self.assertEqual(r_silent.json()["text"], "")
            self.assertEqual(r_silent.json()["provider"], "groq-whisper-large-v3")


if __name__ == "__main__":
    unittest.main()
