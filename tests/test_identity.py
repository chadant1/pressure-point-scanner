import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from pps.identity import identity_problem


def test_identity_rules():
    assert identity_problem("Pat Smith", "pat@gmail.com") == ""
    assert identity_problem("", "pat@gmail.com")
    assert identity_problem("Jane Doe", "pat@gmail.com")
    assert identity_problem("Pat Smith", "chad@example.com")
    assert identity_problem("Pat Smith", "not-an-email")
