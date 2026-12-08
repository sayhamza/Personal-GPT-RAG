"""
Auth package – consolidates authentication dependencies and security utilities.
"""

from app.auth.dependencies import (  # noqa: F401
    authenticate_websocket,
    get_current_user,
    get_current_user_any,
    get_current_user_api_key,
    get_verified_user,
    get_verified_user_api_key,
    require_admin,
)
from app.auth.security import (  # noqa: F401
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_api_key,
    generate_csrf_token,
    hash_api_key,
    hash_password,
    hash_token,
    verify_password,
)
