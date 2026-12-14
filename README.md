# hwpx_kit

한글(HWPX) 공식 서식을 파이썬으로 채우는 작은 도구입니다. 한글 프로그램 없이 서식 파일을 열어 문단, 표, 그림, 서명을 넣고 다시 저장합니다.

공모전 신청서, 기관 공문, 결과 보고서처럼 서식이 정해진 문서를 반복해서 만들 때 씁니다. 2026년 공모전, 기관 제출 문서 248건을 만들며 같은 코드를 복사해 쓰던 것을 한 파일로 모았습니다.

## 하는 일

| 기능 | 설명 |
|------|------|
| 서식 열기, 저장 | `mimetype`을 맨 앞에 비압축으로 두어 한글에서 바로 열림 |
| 표 | 칸 높이를 글자 폭으로 미리 계산해 글 겹침 방지. 표는 글자처럼 취급하지 않고, 쪽 경계에서는 칸 단위로 나눔 |
| 줄바꿈 | 한글 어절 단위(BREAK_WORD) |
| 하이퍼링크 | 본문의 `https://` 주소를 누르면 열리는 링크로 |
| 그림, 서명 | 본문 그림과 설명, 글 뒤로 얹는 서명 그림 |
| 서식 칸 채우기 | 글자로 문단 찾기, 표 칸 찾아 바꾸기, 서식 안내문 지우기 |

## 설치

```bash
pip install git+https://github.com/kangbeenpark/hwpx-kit
```

필요한 것: Python 3.9 이상, `lxml`, 그림을 넣을 때 `Pillow`

## 사용 예

```python
from hwpx_kit import HwpxDoc

d = HwpxDoc("신청서_서식.hwpx")          # 한글에서 .hwpx로 저장한 서식
body = d.char_style(1100)                 # 11pt
bold = d.char_style(1100, bold=True)
p = d.para_style(0, 0, after=60, line=140)

anchor = d.find_para("1. 제안 배경")
d.insert_after(anchor, [
    d.para("2024년 기준 자료입니다. 출처 https://example.org", p, body),
    d.table(([["항목", "내용"], ["기간", "2027년 1월"], ["대상", "종사자 20명"]], None)),
])
d.save("out/신청서.hwpx")
```

`examples/fill_form.py`에 실행 가능한 예가 있습니다.

## 단위

- 글자 크기: pt x 100 (11pt = 1100)
- 길이: HWPUNIT. 1 mm = 283.46 (`mm()` 함수). A4 기본 여백의 본문 폭은 약 49,890

## 시험

```bash
pip install pytest lxml pillow
HWPX_TEMPLATE=서식.hwpx python -m pytest tests -q
```

서식 파일은 저장소에 넣지 않습니다. 한글 서식에는 작성자 이름 같은 문서 정보가 들어 있을 수 있습니다.

## 한계

- 새 문서를 처음부터 만들지 않습니다. 한글에서 저장한 서식이 있어야 합니다
- 칸 높이 계산은 어림값입니다. 글자 수가 많은 표는 한글에서 한 번 열어 확인하세요
- 한글 97 형식(.hwp)은 다루지 않습니다. 읽기만 필요하면 `hwp-hwpx-parser`, `syhwp`를 참고하세요

## 라이선스

MIT
