"""hwpx_kit 시험.

순수 함수 시험은 항상 돈다. 서식 채우기 시험은 HWPX_TEMPLATE 환경변수에
한글에서 저장한 .hwpx 경로를 주면 돈다(저장소에는 서식 파일을 넣지 않는다:
서식 안에 작성자 이름 같은 문서 정보가 들어 있을 수 있다).

    HWPX_TEMPLATE=~/form.hwpx python3 -m pytest tests -q
"""
import os
import zipfile

import pytest
from lxml import etree as E

from hwpx_kit import NS, URL_RE, HwpxDoc, mm, vis

TEMPLATE = os.environ.get("HWPX_TEMPLATE")
needs_template = pytest.mark.skipif(not TEMPLATE, reason="HWPX_TEMPLATE 없음")


def test_mm_to_hwpunit():
    assert mm(10) == 2835


def test_visual_width_korean_is_wider_than_latin():
    assert vis("가나") == 2
    assert vis("ab") == pytest.approx(1.1)


def test_url_pattern_only_matches_http_urls():
    assert URL_RE.split("자료 https://example.org/a 참고")[1] == "https://example.org/a"
    assert len(URL_RE.split("주소 없음 example.org")) == 1


def test_column_fractions_sum_to_one():
    fr = HwpxDoc.col_fracs([["항목", "아주 긴 설명이 들어가는 칸"], ["기간", "2027년 1월부터 6월까지"]])
    assert sum(fr) == pytest.approx(1)
    assert fr[1] > fr[0]


@needs_template
def test_fill_template_roundtrip(tmp_path):
    d = HwpxDoc(TEMPLATE)
    body, bold = d.char_style(1100), d.char_style(1100, bold=True)
    pid = d.para_style(0, 0, after=60, line=140)
    first = d.top_paras()[0]
    table_p = d.table(([["항목", "내용"], ["기간", "2027년 1월"], ["대상", "종사자 20명"]], None))
    d.insert_after(first, [d.para("시험 문장 https://example.org", pid, body), d.para("굵게", pid, bold), table_p])
    out = d.save(tmp_path / "out.hwpx")

    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        assert names[0] == "mimetype"
        assert z.getinfo("mimetype").compress_type == zipfile.ZIP_STORED
        root = E.fromstring(z.read("Contents/section0.xml"))
    text = "".join(root.itertext())
    assert "시험 문장" in text and "종사자 20명" in text
    tbl = root.find(".//hp:tbl", NS)
    assert tbl.get("pageBreak") == "CELL"
    assert tbl.find("hp:pos", NS).get("treatAsChar") == "0"
    assert root.find(".//hp:fieldBegin[@type='HYPERLINK']", NS) is not None
    assert root.find(".//hp:linesegarray", NS) is None
