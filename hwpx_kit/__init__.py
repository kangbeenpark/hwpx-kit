"""hwpx_kit: 한글(HWPX) 서식 파일을 열어 문단, 표, 그림을 넣고 다시 저장하는 작은 도구.

한글 프로그램 없이 파이썬(lxml)만으로 공식 서식(.hwpx)을 채운다.
- 표는 글자처럼 취급하지 않고(treatAsChar=0), 쪽 경계에서는 칸 단위로 나눈다(pageBreak=CELL)
- 한글 줄바꿈은 어절 단위(BREAK_WORD)
- 칸 높이를 글자 폭으로 미리 계산해 글이 겹치지 않게 한다
- 본문 주소(https://...)는 누르면 열리는 하이퍼링크로 바꾼다

사용 예:
    from hwpx_kit import HwpxDoc
    d = HwpxDoc("form.hwpx")
    body = d.char_style(1100)
    p_body = d.para_style(0, 0, after=60, line=140)
    anchor = d.find_para("1. 제안 배경")
    d.insert_after(anchor, [d.para("본문 문장", p_body, body)])
    anchor.addnext(d.table(([["항목", "내용"], ["기간", "2027년"]], None)))
    d.save("out/filled.hwpx")
"""
__version__ = "0.1.0"

import math
import re
import zipfile
from xml.sax.saxutils import escape
from copy import deepcopy
from pathlib import Path

from lxml import etree as E

NS = {"hp": "http://www.hancom.co.kr/hwpml/2011/paragraph",
      "hh": "http://www.hancom.co.kr/hwpml/2011/head",
      "hc": "http://www.hancom.co.kr/hwpml/2011/core"}
URL_RE = re.compile(r"(https?://[^\s,)]+)")
HWPUNIT_PER_MM = 7200 / 25.4


def tag(n):
    a, b = n.split(":")
    return "{%s}%s" % (NS[a], b)


def vis(t):
    """글자 폭 어림. 한글, 전각 1, 영문, 숫자 0.55."""
    return sum(1 if ord(ch) > 0x2000 else 0.55 for ch in t)


def mm(v):
    return round(v * HWPUNIT_PER_MM)


PIC_XML = (
    '<hp:pic xmlns:hp="{hp}" xmlns:hc="{hc}" id="{pid}" zOrder="{z}" numberingType="PICTURE" textWrap="{wrap}" '
    'textFlow="BOTH_SIDES" lock="0" dropcapstyle="None" href="" groupLevel="0" instid="{iid}" reverse="0"><hp:offset x="0" y="0"/>'
    '<hp:orgSz width="{w}" height="{h}"/><hp:curSz width="{w}" height="{h}"/><hp:flip horizontal="0" vertical="0"/>'
    '<hp:rotationInfo angle="0" centerX="{cx}" centerY="{cy}" rotateimage="1"/><hp:renderingInfo>'
    '<hc:transMatrix e1="1" e2="0" e3="0" e4="0" e5="1" e6="0"/><hc:scaMatrix e1="1" e2="0" e3="0" e4="0" e5="1" e6="0"/>'
    '<hc:rotMatrix e1="1" e2="0" e3="0" e4="0" e5="1" e6="0"/></hp:renderingInfo>'
    '<hc:img binaryItemIDRef="{bid}" bright="0" contrast="0" effect="REAL_PIC" alpha="0"/><hp:imgRect>'
    '<hc:pt0 x="0" y="0"/><hc:pt1 x="{w}" y="0"/><hc:pt2 x="{w}" y="{h}"/><hc:pt3 x="0" y="{h}"/></hp:imgRect>'
    '<hp:imgClip left="0" right="{dw}" top="0" bottom="{dh}"/><hp:inMargin left="0" right="0" top="0" bottom="0"/>'
    '<hp:imgDim dimwidth="{dw}" dimheight="{dh}"/><hp:effects/>'
    '<hp:sz width="{w}" widthRelTo="ABSOLUTE" height="{h}" heightRelTo="ABSOLUTE" protect="0"/>'
    '<hp:pos treatAsChar="{tac}" affectLSpacing="0" flowWithText="1" allowOverlap="{ovl}" holdAnchorAndSO="0" vertRelTo="PARA" '
    'horzRelTo="PARA" vertAlign="TOP" horzAlign="{halign}" vertOffset="{vo}" horzOffset="{ho}"/>'
    '<hp:outMargin left="0" right="0" top="0" bottom="0"/><hp:shapeComment>{cap}</hp:shapeComment></hp:pic>')


class HwpxDoc:
    def __init__(self, template, section="Contents/section0.xml", base_char_id="0", base_para_id="0",
                 text_width=49890):
        """template: 공식 서식을 한글에서 hwpx로 저장한 파일.
        base_char_id: 새 글자 모양의 바탕이 될 charPr id. 서식 본문 글꼴이 든 id를 고른다.
        text_width: 본문 폭(HWPUNIT). A4 기본 여백이면 약 49890."""
        self.section = section
        with zipfile.ZipFile(template) as z:
            infos = z.infolist()
            self.files = {i.filename: z.read(i.filename) for i in infos}
        self.order = [i.filename for i in infos]
        self.root = E.fromstring(self.files[section])
        self.head = E.fromstring(self.files["Contents/header.xml"])
        self.paras = self.head.find(".//hh:paraProperties", NS)
        self.chars = self.head.find(".//hh:charProperties", NS)
        self.bfs = self.head.find(".//hh:borderFills", NS)
        self.base_char_id, self.base_para_id = base_char_id, base_para_id
        self.text_width = text_width
        self.pics = []
        self._seq = [2100000000]
        self._fid = [1900000100]
        self._link = {}
        for bs in self.paras.iter(tag("hh:breakSetting")):  # 한글 어절 단위 줄바꿈
            bs.set("breakNonLatinWord", "BREAK_WORD")
        self._table_styles = None

    # ── 찾기
    def top_paras(self):
        return self.root.findall("hp:p", NS)

    def find_para(self, text):
        """글자가 들어 있는 첫 최상위 문단."""
        for p in self.top_paras():
            if text in "".join(p.itertext()):
                return p
        raise KeyError(text)

    def tables(self):
        return list(self.root.iter(tag("hp:tbl")))

    @staticmethod
    def cell(tbl, col, row):
        for tc in tbl.iter(tag("hp:tc")):
            a = tc.find("hp:cellAddr", NS)
            if tc.getparent().getparent() is tbl and a.get("colAddr") == str(col) and a.get("rowAddr") == str(row):
                return tc
        raise KeyError((col, row))

    @staticmethod
    def fill(tc, new_ps, valign="CENTER"):
        """칸 안 문단을 new_ps로 바꾼다."""
        sl = tc.find("hp:subList", NS)
        sl.set("vertAlign", valign)
        for p in sl.findall("hp:p", NS):
            sl.remove(p)
        for p in new_ps:
            sl.append(p)

    # ── 스타일
    @staticmethod
    def _new_id(parent):
        return str(max(int(x.get("id")) for x in parent) + 1)

    def nid(self):
        self._seq[0] += 1
        return str(self._seq[0])

    def para_style(self, left=0, intent=0, after=0, prev=0, line=150, align="JUSTIFY", keep=False):
        """문단 모양. left, intent(내어쓰기는 음수), after, prev는 HWPUNIT. line은 줄간격 %."""
        p = deepcopy(self.paras.find(f"hh:paraPr[@id='{self.base_para_id}']", NS))
        p.set("id", self._new_id(self.paras))
        p.find("hh:align", NS).set("horizontal", align)
        bs = p.find("hh:breakSetting", NS)
        bs.set("keepWithNext", "1" if keep else "0")
        bs.set("widowOrphan", "0")
        sw = p.find("hp:switch", NS)
        boxes = [(sw.find("hp:case", NS), 0.5), (sw.find("hp:default", NS), 1)] if sw is not None else [(p, 1)]
        for box, k in boxes:
            m = box.find("hh:margin", NS)
            for name, v in (("intent", intent), ("left", left), ("prev", prev), ("next", after)):
                m.find(f"hc:{name}", NS).set("value", str(int(v * k)))
            ls = box.find("hh:lineSpacing", NS)
            ls.set("type", "PERCENT")
            ls.set("value", str(line))
        self.paras.append(p)
        self.paras.set("itemCnt", str(len(self.paras)))
        return p.get("id")

    def char_style(self, height, bold=False, color="#000000", underline=False):
        """글자 모양. height는 pt×100 (11pt = 1100)."""
        c = deepcopy(self.chars.find(f"hh:charPr[@id='{self.base_char_id}']", NS))
        c.set("id", self._new_id(self.chars))
        c.set("height", str(height))
        c.set("textColor", color)
        ul = c.find("hh:underline", NS)
        if ul is not None:
            ul.set("type", "BOTTOM" if underline else "NONE")
            ul.set("color", color)
        for x in c.findall("hh:bold", NS) + c.findall("hh:italic", NS):
            c.remove(x)
        if bold:
            off = c.find("hh:offset", NS)
            c.insert(list(c).index(off) + 1 if off is not None else len(c), E.Element(tag("hh:bold")))
        self.chars.append(c)
        self.chars.set("itemCnt", str(len(self.chars)))
        return c.get("id")

    def border_fill(self, face=None, top="0.12 mm", bottom="0.12 mm", side="0.12 mm"):
        """칸 테두리, 배경. 굵은 선(0.12 mm 아닌 것)은 검정, 얇은 선은 회색."""
        b = deepcopy(self.bfs.findall("hh:borderFill", NS)[-1])
        b.set("id", self._new_id(self.bfs))
        for s, w in (("left", side), ("right", side), ("top", top), ("bottom", bottom)):
            e = b.find(f"hh:{s}Border", NS)
            e.set("type", "SOLID" if w else "NONE")
            e.set("width", w or "0.12 mm")
            e.set("color", "#000000" if w and w != "0.12 mm" else "#808080")
        d = b.find("hh:diagonal", NS)
        if d is not None:
            d.set("type", "NONE")
        for fb in b.findall("hc:fillBrush", NS):
            b.remove(fb)
        if face:
            fb = E.SubElement(b, tag("hc:fillBrush"))
            E.SubElement(fb, tag("hc:winBrush"), faceColor=face, hatchColor="#999999", alpha="0")
        self.bfs.append(b)
        self.bfs.set("itemCnt", str(len(self.bfs)))
        return b.get("id")

    # ── 문단
    def _link_cid(self, cid, color="#1F4E9E"):
        if cid not in self._link:
            hgt = int(self.chars.find(f"hh:charPr[@id='{cid}']", NS).get("height"))
            self._link[cid] = self.char_style(hgt, True, color, underline=True)
        return self._link[cid]

    def add_text(self, p, t, cid, links=True):
        """문단에 글을 붙인다. links=True면 주소를 누르면 열리는 하이퍼링크로."""
        parts = URL_RE.split(t) if links else [t]
        for i, part in enumerate(parts):
            if not part:
                continue
            if i % 2 == 0:
                E.SubElement(E.SubElement(p, tag("hp:run"), charPrIDRef=cid), tag("hp:t")).text = part
                continue
            url = part if part.startswith("http") else "https://" + part
            self._fid[0] += 1
            fid, gid = str(self._fid[0]), str(627600000 + self._fid[0] % 100000)
            r1 = E.SubElement(p, tag("hp:run"), charPrIDRef=cid)
            fb = E.SubElement(E.SubElement(r1, tag("hp:ctrl")), tag("hp:fieldBegin"), id=fid, type="HYPERLINK",
                              name="", editable="0", dirty="1", zorder="-1", fieldid=gid, metaTag="")
            ps = E.SubElement(fb, tag("hp:parameters"), cnt="6", name="")
            E.SubElement(ps, tag("hp:integerParam"), name="Prop").text = "0"
            for k, v in (("Command", url.replace(":", "\\:", 1) + ";1;0;0;"), ("Path", url),
                         ("Category", "HWPHYPERLINK_TYPE_URL"), ("TargetType", "HWPHYPERLINK_TARGET_BOOKMARK"),
                         ("DocOpenType", "HWPHYPERLINK_JUMP_CURRENTTAB")):
                E.SubElement(ps, tag("hp:stringParam"), name=k).text = v
            E.SubElement(E.SubElement(p, tag("hp:run"), charPrIDRef=self._link_cid(cid)), tag("hp:t")).text = part
            r3 = E.SubElement(p, tag("hp:run"), charPrIDRef=cid)
            E.SubElement(E.SubElement(r3, tag("hp:ctrl")), tag("hp:fieldEnd"), beginIDRef=fid, fieldid=gid)
            E.SubElement(r3, tag("hp:t"))

    def para(self, t, pid, cid, page_break=False, links=True):
        p = E.Element(tag("hp:p"), id="0", paraPrIDRef=pid, styleIDRef="0",
                      pageBreak="1" if page_break else "0", columnBreak="0", merged="0")
        self.add_text(p, t, cid, links)
        if not len(p):
            E.SubElement(E.SubElement(p, tag("hp:run"), charPrIDRef=cid), tag("hp:t")).text = t
        return p

    def lead_para(self, t, pid, cid, bold_cid, pattern=r"((?:◦|ㅇ|-) \([^)]*\))(.*)"):
        """'◦ (머리) 본문' 형식이면 괄호 머리만 굵게."""
        m = re.match(pattern, t)
        if not m:
            return self.para(t, pid, cid)
        p = self.para(m.group(1), pid, bold_cid)
        self.add_text(p, m.group(2), cid)
        return p

    @staticmethod
    def insert_after(anchor, new_ps):
        for p in new_ps:
            anchor.addnext(p)
            anchor = p
        return anchor

    @staticmethod
    def remove_between(start, stop_re):
        """start 다음부터 글자가 stop_re에 맞는 문단 직전까지 지운다 (서식 안내문 지우기)."""
        nxt = start.getnext()
        while nxt is not None and not re.match(stop_re, "".join(nxt.itertext()).strip()):
            dead, nxt = nxt, nxt.getnext()
            dead.getparent().remove(dead)

    # ── 표
    def table_styles(self, pt=1000):
        if self._table_styles is None or self._table_styles["pt"] != pt:
            self._table_styles = dict(
                pt=pt, txt=self.char_style(pt), bold=self.char_style(pt, True),
                pl=self.para_style(0, 0, 0, line=120, align="LEFT"),
                pc=self.para_style(0, 0, 0, line=120, align="CENTER"),
                wrap=self.para_style(0, 0, 0, line=100, align="CENTER"),
                head=self.border_fill("#E7E6E6", top="0.4 mm"), first=self.border_fill("#F2F2F2"),
                body=self.border_fill(), last_first=self.border_fill("#F2F2F2", bottom="0.4 mm"),
                last_body=self.border_fill(None, bottom="0.4 mm"))
        return self._table_styles

    @staticmethod
    def col_fracs(rows):
        n = len(rows[0])
        need = [max(vis(r[i]) for r in rows) + 2 for i in range(n)]
        tot = sum(need)
        f = [max(0.12, min(0.55, x / tot)) for x in need]
        return [x / sum(f) for x in f]

    @staticmethod
    def row_lines(row, widths, pt):
        return max(max(1, math.ceil(vis(t) / ((w - 560) / (pt * 1.02)))) for t, w in zip(row, widths))

    def table(self, spec, pt=1000, width=None, first_col_head=True, left_align_body=True):
        """spec = (rows, 열 너비 비율 또는 None). 첫 행은 머리, 첫 열은 회색 칸.
        칸 높이는 글자 폭으로 미리 계산해 겹침을 막는다. 반환: 표를 담은 문단."""
        rows, fr = spec
        st = self.table_styles(pt)
        n = len(rows[0])
        tw = width or self.text_width - 400
        fr = [x / sum(fr) for x in fr] if fr else self.col_fracs(rows)
        widths = [round(tw * f) for f in fr]
        widths[-1] = tw - sum(widths[:-1])
        heights = [int(self.row_lines(row, widths, pt) * pt * 1.2 + 400) for row in rows]
        tbl = E.Element(tag("hp:tbl"), id=self.nid(), zOrder="0", numberingType="TABLE", textWrap="TOP_AND_BOTTOM",
                        textFlow="BOTH_SIDES", lock="0", dropcapstyle="None", pageBreak="CELL", repeatHeader="1",
                        rowCnt=str(len(rows)), colCnt=str(n), cellSpacing="0", borderFillIDRef=st["body"],
                        noAdjust="0")
        E.SubElement(tbl, tag("hp:sz"), width=str(tw), widthRelTo="ABSOLUTE", height=str(sum(heights)),
                     heightRelTo="ABSOLUTE", protect="0")
        E.SubElement(tbl, tag("hp:pos"), treatAsChar="0", affectLSpacing="0", flowWithText="1", allowOverlap="0",
                     holdAnchorAndSO="0", vertRelTo="PARA", horzRelTo="PARA", vertAlign="TOP", horzAlign="CENTER",
                     vertOffset="0", horzOffset="0")
        E.SubElement(tbl, tag("hp:outMargin"), left="0", right="0", top="100", bottom="200")
        E.SubElement(tbl, tag("hp:inMargin"), left="280", right="280", top="100", bottom="100")
        for ri, row in enumerate(rows):
            tr = E.SubElement(tbl, tag("hp:tr"))
            last = ri == len(rows) - 1
            for ci, t in enumerate(row):
                head = ri == 0
                first = first_col_head and ci == 0 and ri > 0
                if head:
                    bf = st["head"]
                elif last:
                    bf = st["last_first"] if first else st["last_body"]
                else:
                    bf = st["first"] if first else st["body"]
                tc = E.SubElement(tr, tag("hp:tc"), name="", header="1" if head else "0", hasMargin="1",
                                  protect="0", editable="0", dirty="0", borderFillIDRef=bf)
                sl = E.SubElement(tc, tag("hp:subList"), id="", textDirection="HORIZONTAL", lineWrap="BREAK",
                                  vertAlign="CENTER", linkListIDRef="0", linkListNextIDRef="0", textWidth="0",
                                  textHeight="0", hasTextRef="0", hasNumRef="0")
                centered = head or first or not left_align_body
                sl.append(self.para(t, st["pc"] if centered else st["pl"], st["bold"] if head or first else st["txt"]))
                E.SubElement(tc, tag("hp:cellAddr"), colAddr=str(ci), rowAddr=str(ri))
                E.SubElement(tc, tag("hp:cellSpan"), colSpan="1", rowSpan="1")
                E.SubElement(tc, tag("hp:cellSz"), width=str(widths[ci]), height=str(heights[ri]))
                E.SubElement(tc, tag("hp:cellMargin"), left="280", right="280", top="100", bottom="100")
        p = self.para("", st["wrap"], st["txt"])
        p.find("hp:run", NS).insert(0, tbl)
        return p

    # ── 그림, 서명
    def picture(self, path, width_mm, caption="", inline=True, behind_text=False, x_mm=0, y_mm=0,
                halign="CENTER"):
        """그림 요소와 높이(HWPUNIT)를 돌려준다. 문단에 넣으려면 run.insert(0, el).
        inline=True: 글자처럼 취급(본문 그림). 서명은 inline=False, behind_text=True."""
        from PIL import Image
        fp = Path(path)
        pw, ph = Image.open(fp).size
        w = min(mm(width_mm), self.text_width)
        h = round(w * ph / pw)
        used = {Path(k).stem for k in self.files if k.startswith("BinData/")} | {b for b, _ in self.pics}
        k = len(self.pics) + 1
        while f"image{k}" in used:  # 서식에 이미 있는 그림 이름과 겹치지 않게
            k += 1
        bid = f"image{k}"
        self.pics.append((bid, fp))
        n = len(self.pics)
        el = E.fromstring(PIC_XML.format(
            hp=NS["hp"], hc=NS["hc"], pid=1960000000 + n, iid=1860000000 + n, z=400 + n, w=w, h=h, cx=w // 2,
            cy=h // 2, bid=bid, dw=pw * 75, dh=ph * 75, cap=escape(caption or fp.name),
            wrap="BEHIND_TEXT" if behind_text else "TOP_AND_BOTTOM", tac="1" if inline else "0",
            ovl="1" if behind_text else "0", halign=halign if inline else "LEFT",
            vo=0 if inline else mm(y_mm), ho=0 if inline else mm(x_mm)))
        return el, h

    def figure(self, path, width_mm, caption, cap_cid, body_cid):
        """본문 그림 + 설명 문단 두 개를 돌려준다."""
        p_fig = self.para_style(0, 0, 0, prev=120, line=100, align="CENTER", keep=True)
        p_cap = self.para_style(0, 0, 120, line=120, align="CENTER")
        el, _ = self.picture(path, width_mm, caption)
        p = self.para("", p_fig, body_cid)
        p.find("hp:run", NS).insert(0, el)
        return [p, self.para(caption, p_cap, cap_cid)]

    def sign(self, p, sign_path, width_mm=14, x_mm=0, y_mm=-3):
        """서명 그림(sign_path)을 문단 p 위에 글 뒤로 얹는다. 글자처럼 취급하지 않아 줄 간격이 흔들리지 않는다."""
        el, _ = self.picture(sign_path, width_mm, "서명", inline=False, behind_text=True,
                             x_mm=x_mm, y_mm=y_mm)
        run = p.find("hp:run", NS)
        if run is None:
            run = E.SubElement(p, tag("hp:run"), charPrIDRef="0")
        run.insert(0, el)
        return el

    # ── 저장
    def strip_lineseg(self):
        """한글이 다시 줄 배치를 하도록 저장된 줄 정보를 지운다."""
        for lsa in list(self.root.iter(tag("hp:linesegarray"))):
            lsa.getparent().remove(lsa)

    def save(self, out, strip=True):
        if strip:
            self.strip_lineseg()
        files = dict(self.files)
        order = list(self.order)
        files[self.section] = E.tostring(self.root, xml_declaration=True, encoding="UTF-8", standalone=True)
        files["Contents/header.xml"] = E.tostring(self.head, xml_declaration=True, encoding="UTF-8", standalone=True)
        if self.pics:
            hpf = files["Contents/content.hpf"].decode("utf-8")
            add = "".join(f'<opf:item id="{b}" href="BinData/{b}{fp.suffix.lower()}" '
                          f'media-type="image/{"jpeg" if fp.suffix.lower() in (".jpg", ".jpeg") else "png"}" '
                          f'isEmbeded="1"/>' for b, fp in self.pics)
            files["Contents/content.hpf"] = hpf.replace("</opf:manifest>", add + "</opf:manifest>").encode("utf-8")
            for b, fp in self.pics:
                name = f"BinData/{b}{fp.suffix.lower()}"
                files[name] = fp.read_bytes()
                order.append(name)
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out, "w") as z:
            for n in order:  # mimetype은 맨 앞, 압축 없이
                if n in files:
                    z.writestr(n, files[n], zipfile.ZIP_STORED if n == "mimetype" else zipfile.ZIP_DEFLATED)
        return out
