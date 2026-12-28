"""Regressions for scanned financial-cell amounts and public documentation."""
from pathlib import Path
import pytest
from nilefinreports.raster import Raster
from nilefinreports.cell_pdf import unsigned_cell


@pytest.mark.parametrize("first,second,wanted", [
    (["١٬٢٣٤"], ["1,234"], "1234"),
    (["۱۲۳"], ["123"], "123"),
    (["1,234"], [], "1234"),
    ([], ["١٢٣٤"], "1234"),
    (["1,234"], ["1,2345"], None),
    (["-1234"], ["1234"], None),
    (["1234"], ["123.4"], None),
    (["1234"], ["1235"], None),
    (["1", "234"], ["1", "234"], None),
    (["-1234"], ["-1234"], None),
    (["(1234)"], ["(1234)"], None),
    (["123.4"], ["123.4"], None),
    (["١٢٣٫٤"], ["١٢٣٫٤"], None),
    (["123A"], ["123A"], None),
    (["1,23"], ["1,23"], None),
    (["1234567890123456789"], [], None),
])
def test_strict_unsigned_crop(first, second, wanted):
    class Engine:
        def __init__(self):
            self.tokens = iter((first, second))
        def read(self, image):
            return [[{"text": token} for token in next(self.tokens)]]
    with Raster.new("RGB", (40, 20), "white") as image:
        assert unsigned_cell(Engine(), image) == wanted


def test_pages_paths_resolve_at_project_base():
    root = Path(__file__).resolve().parents[1]
    assert "logo: /images/nilefin.svg" in (root / "docs/_config.yml").read_text()
    text = (root / "docs/AUTHENTICATION.md").read_text()
    assert "](../src/" not in text
    for module in ("ai", "dashboard", "local_ai", "process_guard"):
        assert f"NileFinReports/blob/main/src/nilefinreports/{module}.py" in text



@pytest.mark.parametrize("tokens,wanted", [
    (["١٬٢٣٤٬٥٦٧"], "1234567"),
    (["123,456,789"], "123456789"),
    (["123456789"], None),
    (["1,234"], None),
    (["1,234,56"], None),
    (["1", "234", "567"], None),
    (["-1,234,567"], None),
    (["1,234,567.00"], None),
    (["1,234,567A"], None),
])
def test_raw_line_grouped_candidate(tokens, wanted):
    from nilefinreports.cell_pdf import grouped_cell
    class Lib:
        def __init__(self):
            self.modes=[]
        def TessBaseAPISetPageSegMode(self, handle, mode):
            self.modes.append(mode)
    class Engine:
        def __init__(self):
            self.lib=Lib()
            self.handle=object()
        def read(self, image):
            return [[{"text": word} for word in tokens]]
    e=Engine()
    with Raster.new("RGB", (40,20), "white") as img:
        assert grouped_cell(e,img)==wanted
    assert e.lib.modes==[13,7]
