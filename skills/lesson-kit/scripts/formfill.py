# -*- coding: utf-8 -*-
"""양식 칸 채우기: 칸 안의 본보기 줄(▣ ◦ ∙ - ♣ 【 ▶ ☞)을 복제해 글만 바꾸고, 넘치는 줄은 같은 글꼴의 자간 변형으로 당긴다.
양식의 표, 칸, 음영, 그림, 글꼴은 건드리지 않는다."""
import copy, re
from lxml import etree

NS = {'hp': 'http://www.hancom.co.kr/hwpml/2011/paragraph', 'hh': 'http://www.hancom.co.kr/hwpml/2011/head',
      'hc': 'http://www.hancom.co.kr/hwpml/2011/core'}
HP = '{%s}' % NS['hp']
MARKS = '▣◦∙-♣【▶☞'


class Styles:
    """header.xml에서 글자 모양(글꼴, 크기, 장평, 자간)과 문단 여백을 읽는다."""
    def __init__(self, header_path):
        self.tree = etree.parse(header_path)
        h = self.tree
        fonts = {}
        for ff in h.iterfind('.//hh:fontface', NS):
            if ff.get('lang') == 'HANGUL':
                for f in ff.iterfind('hh:font', NS):
                    fonts[f.get('id')] = f.get('face')
        self.cp = {}
        self.by_key = {}
        for cp in h.iterfind('.//hh:charPr', NS):
            key = (fonts.get(cp.find('hh:fontRef', NS).get('hangul')), int(cp.get('height')),
                   int(cp.find('hh:ratio', NS).get('hangul')), int(cp.find('hh:spacing', NS).get('hangul')),
                   cp.get('textColor'), cp.find('hh:bold', NS) is not None)
            self.cp[cp.get('id')] = key
            self.by_key.setdefault(key, cp.get('id'))
        self.pp = {}
        for pp in h.iterfind('.//hh:paraPr', NS):
            m = {}
            for tag in ('left', 'right', 'intent'):
                e = pp.find('.//hc:' + tag, NS)
                m[tag] = int(e.get('value')) if e is not None else 0
            self.pp[pp.get('id')] = m

    def variant(self, cid, spacing):
        """같은 글꼴·크기·장평·색·굵기에 자간만 다른 글자 모양 id(없으면 None)."""
        f, hgt, r, s, col, b = self.cp[cid]
        return self.by_key.get((f, hgt, r, spacing, col, b))


def em(ch):
    o = ord(ch)
    if ch == ' ': return 0.5
    if o < 0x80: return 0.55
    return 1.0


def text_of(p):
    return ''.join(p.itertext())


def kind(t):
    s = t.lstrip(' 　')
    return s[0] if s and s[0] in MARKS else 'T'


def cell(tbl, r, c):
    for tc in tbl.iter(HP + 'tc'):
        a = tc.find('hp:cellAddr', NS)
        if a is not None and a.get('rowAddr') == str(r) and a.get('colAddr') == str(c) and tc.getparent().getparent() is tbl:
            return tc
    raise KeyError((r, c))


def cell_width(tc):
    w = int(tc.find('hp:cellSz', NS).get('width'))
    m = tc.find('hp:cellMargin', NS)
    if m is not None:
        w -= int(m.get('left', 0)) + int(m.get('right', 0))
    return w


def fill(tc, lines, st, fit=True, report=None):
    """칸의 문단을 lines로 바꾼다. 줄 끝에 '@B'를 붙이면 그림(배지)이 든 본보기 줄을 쓴다."""
    sub = tc.find('hp:subList', NS)
    paras = sub.findall('hp:p', NS)
    tmpl, badge = {}, {}
    for p in paras:
        k = kind(text_of(p))
        has_obj = p.find('.//hp:container', NS) is not None or p.find('.//hp:pic', NS) is not None
        (badge if has_obj else tmpl).setdefault(k, p)
        badge.setdefault('any', p) if has_obj else None
    fallback = {'-': '∙', '∙': '◦', '◦': 'T', '♣': 'T', '【': 'T', '▶': 'T', '☞': '▶', '▣': 'T', 'T': '◦'}
    def pick(k, want_badge):
        if want_badge:
            for x in (badge.get(k), badge.get('any')):
                if x is not None: return x
            return pick(k, False)
        seen = set()
        while k not in tmpl and k not in seen and k in fallback:
            seen.add(k); k = fallback[k]
        x = tmpl.get(k)
        return x if x is not None else paras[0]
    avail = cell_width(tc)
    new = []
    for line in lines:
        want = line.endswith('@B')
        line = line[:-2] if want else line
        k = kind(line)
        src = pick(k, want)
        p = copy.deepcopy(src)
        for la in p.findall('hp:linesegarray', NS):
            p.remove(la)
        orig = text_of(src)
        lead = ''
        if k != 'T' and kind(orig) == k:
            lead = orig[:len(orig) - len(orig.lstrip(' 　'))]
        body = lead + line.lstrip(' 　')
        runs = p.findall('hp:run', NS)
        first = None
        for r in runs:
            if r.find('hp:t', NS) is not None:
                first = r; break
        if first is None:
            first = runs[0]; etree.SubElement(first, HP + 't')
        for r in runs:
            if r is first:
                continue
            if r.find('hp:container', NS) is None and r.find('hp:pic', NS) is None and r.find('hp:ctrl', NS) is None:
                p.remove(r)
            else:
                for t in r.findall('hp:t', NS):
                    t.text = ''; [t.remove(c) for c in list(t)]
        ts = first.findall('hp:t', NS)
        for i, t in enumerate(ts):
            for c in list(t):
                t.remove(c)
            t.text = body if i == 0 else ''
        # 자간 맞추기
        if fit:
            cid = first.get('charPrIDRef')
            f, hgt, ratio, sp, col, b = st.cp[cid]
            m = st.pp.get(p.get('paraPrIDRef'), {})
            room = avail - m.get('left', 0) - m.get('right', 0) - max(0, m.get('intent', 0))
            need = sum(em(ch) for ch in body) * hgt * ratio / 100
            if room > 0 and need * (1 + sp / 100) > room and need * 0.91 <= room:
                for s in range(sp - 1, -10, -1):
                    if need * (1 + s / 100) <= room * 0.995:
                        v = st.variant(cid, s)
                        if v:
                            first.set('charPrIDRef', v)
                            if report is not None:
                                report.append((line[:24], s))
                        break
        new.append(p)
    for p in paras:
        sub.remove(p)
    for p in new:
        sub.append(p)
