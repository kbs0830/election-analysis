from export_json import county_only


def test_county_only_lists_counties_without_towns():
    x = {"cycles": ["a", "b"], "nat": {"a": {"甲": 1, "乙": 1}, "b": {"甲": 1}}, "town": {"甲": {"a": {"一": 1}, "b": {"一": 1}}}}
    assert county_only(x) == {"a": ["乙"]}
