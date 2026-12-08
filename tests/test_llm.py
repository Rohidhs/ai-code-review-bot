from app.llm import parse_review_json


def test_plain_json():
    d = parse_review_json('{"summary":"ok","comments":[{"path":"a.py","line":1,"body":"x"}]}')
    assert d["summary"] == "ok" and len(d["comments"]) == 1


def test_fenced_and_chatty():
    d = parse_review_json('Sure!\n```json\n{"summary":"s","comments":[]}\n```\nHope that helps')
    assert d == {"summary": "s", "comments": []}


def test_garbage_never_raises():
    assert parse_review_json("not json") == {"summary": "", "comments": []}
    assert parse_review_json("") == {"summary": "", "comments": []}
    assert parse_review_json("[1,2]") == {"summary": "", "comments": []}
