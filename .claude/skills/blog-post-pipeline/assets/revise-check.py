#!/usr/bin/env python3
"""이미 올린 글을 퇴고한 뒤, 고치면 안 되는 것이 그대로인지 원본(git)과 대조한다.

    python3 revise-check.py <글.html> [--base HEAD]

실패(종료 코드 1):
  - <style> 블록, 모든 <svg>…</svg>, .obsv-code 블록, .obsv-series(목차) 블록이 원본과 바이트 단위로 다르다
  - 태그 짝이 안 맞는다(div·p·span·b·code·ul·ol·li·table·tr·td·th·h2·h3·svg)
  - 엠대시(— 와 &mdash;)가 원본보다 늘었다
  - 머리 주석(tags·lead)이 사라졌다
보고만(종료 코드에 영향 없음, 소제목 번호와 「N편」「N절」 참조는 세지 않는다):
  - 본문(위 보존 구역 밖)에서 사라지거나 새로 생긴 숫자 토큰. 퇴고는 사실을 바꾸지 않으므로
    여기 찍힌 숫자는 하나하나 이유가 있어야 한다(내부 파일 이름을 본문에서 뺀 경우 등)
  - 본문 글자 수 변화
파일 이름은 발행 제목이자 매니페스트 키다. 바꾸면 중복 글이 생기므로 이 스크립트는 원본 경로가
git 에 있는지도 본다.
"""
import argparse
import collections
import re
import subprocess
import sys
from pathlib import Path

TAGS = ["div", "p", "span", "b", "code", "ul", "ol", "li", "table", "tr", "td", "th", "h2", "h3", "svg", "pre", "strong", "em"]


def balanced_divs(html, cls):
    """class 에 cls 가 들어간 div 를 짝 맞는 </div> 까지 통째로 돌려준다."""
    out = []
    for m in re.finditer(r'<div class="[^"]*\b%s\b[^"]*"[^>]*>' % re.escape(cls), html):
        depth, i = 0, m.start()
        for t in re.finditer(r"<div\b[^>]*>|</div>", html[m.start():]):
            depth += 1 if t.group().startswith("<div") else -1
            if depth == 0:
                out.append(html[m.start():m.start() + t.end()])
                break
    return out


def preserved(html):
    return {
        "style": re.findall(r"<style>.*?</style>", html, re.S),
        "svg": re.findall(r"<svg\b.*?</svg>", html, re.S),
        "code": balanced_divs(html, "obsv-code"),
        "series": balanced_divs(html, "obsv-series"),
    }


def prose(html):
    for blocks in preserved(html).values():
        for b in blocks:
            html = html.replace(b, " ")
    html = re.sub(r"<!--.*?-->", " ", html, flags=re.S)
    html = re.sub(r"(<h[23]\b[^>]*>)\s*\d+(?:-\d+)?\.", r"\1", html)  # 소제목 번호
    return re.sub(r"<[^>]+>", " ", html)


def numbers(text):
    # 「24편」「3절」 같은 참조 번호는 사실 숫자가 아니라서 세지 않는다
    return collections.Counter(re.findall(r"\d+(?:[.,]\d+)*(?![\d.,]*\s*(?:편|절|번째 절))", text))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--base", default="HEAD")
    a = ap.parse_args()
    p = Path(a.path).resolve()
    root = Path(subprocess.check_output(["git", "-C", str(p.parent), "rev-parse", "--show-toplevel"], text=True).strip())
    rel = p.relative_to(root).as_posix()
    try:
        old = subprocess.check_output(["git", "-C", str(root), "show", f"{a.base}:{rel}"], text=True)
    except subprocess.CalledProcessError:
        sys.exit(f"FAIL 원본에 이 경로가 없다(파일 이름을 바꿨나?): {rel}")
    new = p.read_text(encoding="utf-8")
    fails = []

    po, pn = preserved(old), preserved(new)
    for k in po:
        if po[k] != pn[k]:
            fails.append(f"보존 구역 '{k}' 가 원본과 다르다 (원본 {len(po[k])}개, 지금 {len(pn[k])}개)")
    for t in TAGS:
        o = len(re.findall(r"<%s\b" % t, new))
        c = len(re.findall(r"</%s>" % t, new))
        if o != c:
            fails.append(f"태그 짝: <{t}> {o}개, </{t}> {c}개")
    dash = lambda s: s.count("—") + s.count("&mdash;")
    if dash(new) > dash(old):
        fails.append(f"엠대시 증가: {dash(old)} → {dash(new)}")
    for head in ("tags:", "lead:"):
        if f"<!-- {head}" in old and f"<!-- {head}" not in new:
            fails.append(f"머리 주석 '{head}' 가 사라졌다")

    no, nn = numbers(prose(old)), numbers(prose(new))
    gone, added = no - nn, nn - no
    to, tn = re.sub(r"\s+", "", prose(old)), re.sub(r"\s+", "", prose(new))
    print(f"본문 글자 수(공백 제외): {len(to)} → {len(tn)}")
    if gone:
        print("본문에서 사라진 숫자:", " ".join(f"{k}×{v}" for k, v in sorted(gone.items())))
    if added:
        print("본문에 새로 생긴 숫자:", " ".join(f"{k}×{v}" for k, v in sorted(added.items())))
    for f in fails:
        print("FAIL", f)
    print("OK" if not fails else f"{len(fails)}건 실패")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
