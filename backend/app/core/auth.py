from functools import wraps

from firebase_admin import auth as firebase_auth
from flask import g, jsonify, request


def authentication_error(
    message,
    status_code=401,
    code="authentication_required",
):
    return jsonify(
        {
            "error": {
                "code": code,
                "message": message,
            },
        },
    ), status_code


def _authenticate_firebase_user(id_token):
    """Load an accepted identity under the same rules for every route."""
    if not id_token:
        return authentication_error("A Firebase bearer token is required.")

    try:
        user = firebase_auth.verify_id_token(id_token, check_revoked=True)
    except firebase_auth.RevokedIdTokenError:
        return authentication_error(
            "Your session has been revoked. Please sign in again.",
            code="revoked_authentication_token",
        )
    except firebase_auth.UserDisabledError:
        return authentication_error(
            "This account has been disabled.",
            code="user_disabled",
        )
    except (
        firebase_auth.InvalidIdTokenError,
        firebase_auth.ExpiredIdTokenError,
        firebase_auth.UserNotFoundError,
        ValueError,
    ):
        return authentication_error(
            "The Firebase token is invalid or expired.",
            code="invalid_authentication_token",
        )

    sign_in_provider = user.get("firebase", {}).get("sign_in_provider")
    if sign_in_provider == "password" and user.get("email_verified") is not True:
        return authentication_error(
            "Verify your email address before using Vendly.",
            status_code=403,
            code="email_not_verified",
        )

    g.current_user = user
    return None


def require_firebase_user(view_function):
    """Verify a Firebase ID token from the Authorization header."""

    @wraps(view_function)
    def wrapped_view(*args, **kwargs):
        authorization = request.headers.get("Authorization", "")
        if not authorization.startswith("Bearer "):
            return authentication_error("A Firebase bearer token is required.")
        error = _authenticate_firebase_user(authorization.removeprefix("Bearer ").strip())
        if error is not None:
            return error
        return view_function(*args, **kwargs)

    return wrapped_view


def optional_firebase_user(view_function):
    """Allow guests without a token, validating supplied bearer identities."""

    @wraps(view_function)
    def wrapped_view(*args, **kwargs):
        authorization = request.headers.get("Authorization", "")
        g.current_user = None
        if authorization.startswith("Bearer "):
            error = _authenticate_firebase_user(authorization.removeprefix("Bearer ").strip())
            if error is not None:
                return error
        return view_function(*args, **kwargs)

    return wrapped_view
