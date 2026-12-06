from pathlib import Path

from outfit_matcher.sizing import Measure, Reference, load_references, load_size_chart, recommend_size

DATA = Path(__file__).resolve().parents[1] / "data"


def top_ref(**kw):
    values = dict(length=70, shoulder=58, chest=63, sleeve=60)
    return Reference("ref", values, kind="coat", **kw)


def m(size, **values):
    return Measure(size, values)


def test_wrist_reach_formula():
    assert m("L", shoulder=58, sleeve=60).wrist_reach() == 89.0


def test_long_sleeve_loses_even_with_good_shoulders():
    chart = [m("L", length=70, shoulder=58, chest=63, sleeve=60),
             m("XL", length=72, shoulder=60, chest=66, sleeve=63)]
    best = recommend_size(chart, top_ref())[0]
    assert best.size == "L"


def test_wrist_max_allows_a_little_longer_sleeve():
    chart = [m("M", length=70, shoulder=57, chest=61, sleeve=59),    # chest a bit small
             m("L", length=70, shoulder=60, chest=63, sleeve=61.5)]  # wrist 91.5
    assert recommend_size(chart, top_ref())[0].size == "M"
    assert recommend_size(chart, top_ref(wrist_max=92))[0].size == "L"


def test_wrist_max_is_not_needed_when_sleeve_is_fine():
    chart = [m("M", length=70, shoulder=54, chest=60, sleeve=58),
             m("L", length=70, shoulder=58, chest=63, sleeve=60)]
    assert recommend_size(chart, top_ref())[0].size == "L"



def test_ribbed_cuff_tolerates_longer_sleeve():
    chart = [m("L", length=70, shoulder=62, chest=65, sleeve=62)]
    plain = recommend_size(chart, top_ref())[0]
    ribbed = recommend_size(chart, top_ref(ribbed_cuff=True))[0]
    assert ribbed.penalty < plain.penalty


def test_pants_pick_closest_waist():
    ref = Reference("pants", dict(length=107, waist=39, hip=56, thigh=35, rise=34, hem=26), kind="pants")
    chart = [m("28", length=105, waist=37, hip=55, thigh=35, rise=33, hem=26),
             m("30", length=107, waist=39.5, hip=57, thigh=37, rise=34, hem=27),
             m("32", length=109, waist=42, hip=59, thigh=39, rise=35, hem=28)]
    assert recommend_size(chart, ref)[0].size == "30"


def test_example_files_load():
    refs = load_references(DATA / "measurements.example.csv")
    assert {"coat", "knit", "pants"} <= set(refs)
    assert refs["hoodie"].ribbed_cuff
    chart = load_size_chart(DATA / "example_chart.csv")
    assert [c.name for c in chart] == ["M", "L", "XL"]
