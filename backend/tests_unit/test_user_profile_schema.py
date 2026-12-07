import pytest
from pydantic import ValidationError

from app.schemas.user import UpdateMeRequest


def test_update_me_request_trims_and_converts_blank_optional_fields_to_none():
    req = UpdateMeRequest(
        nickname="  Alice  ",
        bio="   \n ",
        organization="  ACM 集训队  ",
        website="",
        default_language=" cpp17 ",
        avatar_color="indigo",
    )
    assert req.nickname == "Alice"
    assert req.bio is None
    assert req.organization == "ACM 集训队"
    assert req.website is None
    assert req.default_language == "cpp17"
    assert req.avatar_color == "indigo"


@pytest.mark.parametrize(
    "payload",
    [
        {"nickname": "   "},
        {"nickname": "x" * 33},
        {"bio": "x" * 161},
        {"organization": "x" * 65},
        {"website": "javascript:alert(1)"},
        {"website": "ftp://example.com"},
        {"website": "https://"},
        {"website": "https://example.com/with space"},
        {"website": "x" * 201},
        {"avatar_color": "neon-green"},
        {"bio": "bad\x00text"},
    ],
)
def test_update_me_request_rejects_invalid_values(payload: dict[str, object]):
    with pytest.raises(ValidationError):
        UpdateMeRequest.model_validate(payload)
