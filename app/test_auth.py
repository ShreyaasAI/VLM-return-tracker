from app.auth import check_signup, hash_pw, verify_pw


def test_hash_roundtrip():
    h = hash_pw("correct horse")
    assert verify_pw("correct horse", h)
    assert not verify_pw("wrong horse", h)
    assert h != hash_pw("correct horse")  # salted


def test_signup_validation():
    assert check_signup("a@b.co", "longenough") is None
    assert check_signup("not-an-email", "longenough")
    assert check_signup("a@b.co", "short")
