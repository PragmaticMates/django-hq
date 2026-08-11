"""Reducing a secret to something safe to put on a screen."""

from django.test import override_settings

from hq.redaction import fingerprint


class TestFingerprint:
    def test_stable_for_the_same_input(self):
        assert fingerprint("SECRET_KEY", "abc") == fingerprint("SECRET_KEY", "abc")

    def test_salted_by_name(self):
        """Two variables holding the same value must not reveal that by matching."""
        assert fingerprint("A_TOKEN", "same") != fingerprint("B_TOKEN", "same")

    def test_eight_hex_characters(self):
        value = fingerprint("SECRET_KEY", "abc")
        assert len(value) == 8
        assert all(character in "0123456789abcdef" for character in value)

    def test_unset_is_none(self):
        assert fingerprint("SECRET_KEY", "") is None
        assert fingerprint("SECRET_KEY", None) is None

    def test_keyed_off_secret_key(self):
        """Not a bare digest: an attacker who guesses the input still cannot reproduce it."""
        before = fingerprint("SECRET_KEY", "abc")
        with override_settings(SECRET_KEY="a-different-secret"):
            assert fingerprint("SECRET_KEY", "abc") != before
