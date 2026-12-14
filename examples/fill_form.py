"""서식 한 장 채우기 예.

사용: python examples/fill_form.py 서식.hwpx "찾을 문단 글자" out.hwpx
"""
import sys

from hwpx_kit import HwpxDoc


def main(template: str, anchor_text: str, out: str) -> None:
    d = HwpxDoc(template)
    body = d.char_style(1100)
    p = d.para_style(0, 0, after=60, line=140)
    anchor = d.find_para(anchor_text)
    d.insert_after(anchor, [
        d.para("이 문단은 hwpx_kit으로 넣었습니다. 자료 https://example.org", p, body),
        d.table(([["항목", "내용"], ["기간", "2027년 1월"], ["대상", "20명"]], None)),
    ])
    print(d.save(out))


if __name__ == "__main__":
    main(*sys.argv[1:4])
