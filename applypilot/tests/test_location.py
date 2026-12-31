import pytest

from applypilot.config import load_location_filter, location_ok


def test_reads_the_keys_the_example_config_uses():
    cfg = {"location": {"accept_patterns": ["NY"], "reject_patterns": ["India"]}}
    assert load_location_filter(cfg) == (["NY"], ["India"])


@pytest.mark.parametrize("location, accept, reject, expected", [
    ("New York, NY", [], [], True),          # wizard config: no patterns
    ("New York, NY", ["NY"], [], True),
    ("Chicago, IL", ["CA"], [], False),      # not a substring match
    ("Indianapolis, Indiana", [], ["India"], True),
    ("Bangalore, India", [], ["India"], False),
    ("Remote", ["NY"], [], True),
    (None, ["NY"], [], True),
])
def test_location_ok(location, accept, reject, expected):
    assert location_ok(location, accept, reject) is expected
