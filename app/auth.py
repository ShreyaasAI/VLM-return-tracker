import hashlib, hmac, os, re

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def hash_pw(pw):
    salt = os.urandom(16)
    return salt.hex() + "$" + hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def verify_pw(pw, stored):
    salt, h = stored.split("$")
    return hmac.compare_digest(hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex(), h)


def check_signup(email, pw):
    """Returns an error message, or None if the email/password are acceptable."""
    if not EMAIL.match(email):
        return "Enter a valid email address."
    if len(pw) < 8:
        return "Password must be at least 8 characters."
    return None
