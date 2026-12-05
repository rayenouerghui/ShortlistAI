import json
import pytest

from backend.scorer import parse_model_json

VALID = {
    "candidate_name": "Ivy Chen",
    "match_score": 85,
    "verdict": "Strong Match",
    "extracted_skills": ["FastAPI", "Python"],
    "years_experience": 1.5,
    "key_strengths": ["Proven FastAPI experience"],
    "concerns": ["Limited years"],
}
BODY = json.dumps(VALID)


def test_bare_json():
    assert parse_model_json(BODY) == VALID


def test_json_fence():
    assert parse_model_json(f"```json\n{BODY}\n```") == VALID


def test_uppercase_fence():
    assert parse_model_json(f"```JSON\n{BODY}\n```") == VALID


def test_bare_fence():
    assert parse_model_json(f"```\n{BODY}\n```") == VALID


def test_prose_around_fence():
    noisy = f"Sure, here is the analysis:\n\n```json\n{BODY}\n```\n\nLet me know."
    assert parse_model_json(noisy) == VALID


def test_prose_without_fence():
    assert parse_model_json(f"Here you go: {BODY} -- hope that helps") == VALID


def test_unterminated_fence():
    assert parse_model_json(f"```json\n{BODY}") == VALID


def test_whitespace_tolerated():
    assert parse_model_json(f"\n\n  {BODY}  \n\n") == VALID


def test_none_raises_value_error():
    with pytest.raises(ValueError):
        parse_model_json(None)


def test_empty_raises_value_error():
    with pytest.raises(ValueError):
        parse_model_json("   ")


def test_malformed_json_raises():
    with pytest.raises(json.JSONDecodeError):
        parse_model_json("{ not valid json ")
