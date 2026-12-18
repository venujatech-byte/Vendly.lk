"""Exercise shared authentication policy without Firebase or data access."""

from unittest.mock import Mock

import pytest
from firebase_admin import auth as firebase_auth
from flask import Flask, g, jsonify

from app.core.auth import optional_firebase_user, require_firebase_user
from app.core.authorization import require_platform_admin
from app.core.errors import ApiError


HEADERS = {"Authorization": "Bearer synthetic-id-token"}


@pytest.fixture
def routes(monkeypatch):
    app = Flask(__name__)
    app.config.update(TESTING=True, PLATFORM_ADMIN_EMAILS=["operator@example.test"])
    verify = Mock()
    monkeypatch.setattr(firebase_auth, "verify_id_token", verify)

    @app.errorhandler(ApiError)
    def api_error(error):
        return jsonify({"error": {"code": error.code}}), error.status_code

    @app.get("/optional")
    @optional_firebase_user
    def optional():
        return jsonify({"identified": g.current_user is not None})

    @app.get("/required")
    @require_firebase_user
    def required():
        return "", 204

    @app.get("/admin")
    @require_firebase_user
    @require_platform_admin
    def admin():
        return "", 204

    return app.test_client(), verify


@pytest.mark.parametrize("path", ["/optional", "/required"])
@pytest.mark.parametrize("email_verified", [False, None])
def test_password_email_policy_matches_on_all_routes(routes, path, email_verified):
    client, verify = routes
    verify.return_value = {
        "uid": "account-a",
        "email_verified": email_verified,
        "firebase": {"sign_in_provider": "password"},
    }
    result = client.get(path, headers=HEADERS)
    assert result.status_code == 403
    assert result.get_json()["error"]["code"] == "email_not_verified"
    verify.assert_called_once_with("synthetic-id-token", check_revoked=True)


@pytest.mark.parametrize("provider", ["password", "anonymous"])
def test_optional_accepts_verified_password_or_anonymous_identity(routes, provider):
    client, verify = routes
    verify.return_value = {
        "uid": "account-a",
        "email_verified": provider == "password",
        "firebase": {"sign_in_provider": provider},
    }
    result = client.get("/optional", headers=HEADERS)
    assert result.status_code == 200
    assert result.get_json() == {"identified": True}


def test_optional_does_not_require_credentials_for_guests(routes):
    client, verify = routes
    assert client.get("/optional").get_json() == {"identified": False}
    verify.assert_not_called()


@pytest.mark.parametrize("path", ["/optional", "/required"])
def test_deleted_account_denies_identity(routes, path):
    client, verify = routes
    verify.side_effect = firebase_auth.UserNotFoundError("Fixture account deleted")
    result = client.get(path, headers=HEADERS)
    assert result.status_code == 401
    assert result.get_json()["error"]["code"] == "invalid_authentication_token"


@pytest.mark.parametrize(("email", "verified", "status"), [
    ("operator@example.test", True, 204),
    ("operator@example.test", False, 403),
    ("operator@example.test", None, 403),
    ("another-account@example.test", True, 403),
])
def test_platform_admin_requires_a_verified_allowlisted_email(routes, email, verified, status):
    client, verify = routes
    verify.return_value = {
        "uid": "operator-a",
        "email": email,
        "email_verified": verified,
        "firebase": {"sign_in_provider": "google.com"},
    }
    result = client.get("/admin", headers=HEADERS)
    assert result.status_code == status
    if status == 403:
        assert result.get_json()["error"]["code"] == "platform_admin_required"
