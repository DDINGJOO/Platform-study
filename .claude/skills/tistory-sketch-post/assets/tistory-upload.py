#!/usr/bin/env python3
"""posts/**/*.html 을 티스토리에 올린다 — 오픈 API 가 2024-02 에 닫혀 브라우저를 조작한다.

    tistory-upload.py login                 # 창을 띄워 사람이 로그인한다 (최초 1회, 만료 시)
    tistory-upload.py plan                  # 무엇을 올릴지 보여 준다. 아무것도 쓰지 않는다
    tistory-upload.py reorder [--apply]     # 이미 만든 글 번호를 발행 순서대로 재배정 (매니페스트만)
    tistory-upload.py keepalive             # 세션 유지. launchd 가 15분마다 부른다
    tistory-upload.py sync [--limit N] [--only 경로조각] [--update-linked] [--visibility private|public]

상태는 저장소의 두 파일이 전부다.
  posts/<카테고리>/<시리즈>/NN_제목.html
                         카테고리는 경로에서 나온다: 시리즈 폴더의 부모 경로가 곧 블로그 카테고리
                         (posts/Work/IaC/iac-log/ -> Work/IaC). posts/_archive/ 아래는 올리지 않는다.
  tistory-series.json    시리즈 폴더 -> 제목 접두어·titles(파일명 -> 제목 덮어쓰기)·tags(시리즈 공통 태그).
                         글마다 더할 태그는 HTML 첫머리 `<!-- tags: a, b -->`. 합쳐서 10개까지
                         제목 = "접두어 " + 파일명(번호_ 뒤). 파일명을 못 바꿀 때 titles 로 고친다
  tistory-manifest.json  경로 -> 글 번호·제목·카테고리·내용 해시. 하나라도 다르면 수정, 없으면 새 글.
                         그래서 제목(파일명·접두어)이나 카테고리를 나중에 바꿔도 같은 글이 고쳐진다.
                         sha256 이 null 인 항목은 손으로 올린 글을 짝지어 둔 것이다.
                         내용이 저장소와 다를 수 있어 --update-linked 없이는 건드리지 않는다.

새 글은 기본 비공개로 저장한다. 공개 발행은 사람이 한다.
기존 글을 수정할 때는 블로그의 현재 공개 범위를 읽어 그대로 다시 고르고, 저장 뒤 검증한다.

TSSESSION 은 30~40분 쓰지 않으면 끊긴다(연속으로 쓰는 동안은 몇 시간도 버틴다).
카카오 간편로그인 복구는 될 때도 있고 비밀번호 화면으로 갈 때도 있어 믿을 수 없다.
그래서 keepalive 가 15분마다 관리 페이지를 한 번 열어 세션을 살려 둔다.

틀리기 쉬운 두 가지 (둘 다 겉으로는 성공처럼 보인다):
  - TSSESSION 은 세션 쿠키라 브라우저를 닫으면 사라진다. state.json 에 저장했다가 매번 복원한다.
  - CodeMirror.setValue() 로 넣으면 화면만 바뀌고 **빈 본문으로 저장된다.**
    포커스 후 keyboard.insert_text 로 넣어야 한다. 그래서 저장 뒤 글 페이지를 열어 검증한다.
"""
import argparse
import difflib
import fcntl
import http.cookiejar
import urllib.request
import hashlib
import json
import re
import subprocess
import sys
import time
from urllib.parse import quote
from datetime import datetime, timezone
from pathlib import Path

BLOG = "https://dding-shark.tistory.com"
HOME = Path.home() / ".local/share/tistory-uploader"
PROFILE, STATE = HOME / "profile", HOME / "state.json"
MASK_EXTRA = Path.home() / ".config/blog-mask.txt"
ROOT = Path(__file__).resolve().parents[4]
SRC = ROOT / "posts"
SERIES = ROOT / "tistory-series.json"
MANIFEST = ROOT / "tistory-manifest.json"
MASK_CHECK = ROOT / ".claude/skills/blog-post-pipeline/assets/mask-check.py"
CM = "[...document.querySelectorAll('.CodeMirror')].find(e => e.offsetParent)"
RADIO = {"private": "#open0", "protected": "#open15", "public": "#open20"}
EXIT_RELOGIN = 3
EXIT_DAILY_LIMIT = 4  # 티스토리는 하루 새 글 50개까지. 초과하면 post.json 이 403 과 안내문을 준다


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def rel(p):
    return p.relative_to(ROOT).as_posix()


def load_json(p, default):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def save_manifest(m):
    MANIFEST.write_text(json.dumps(dict(sorted(m.items())), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


MAX_TAGS = 10  # 티스토리 한 글의 태그 상한


def tags_of(path, series, html=None):
    """태그 = 시리즈 공통(tistory-series.json 의 tags) + 글 첫머리 주석 `<!-- tags: a, b -->`.
    검색 유입을 위한 것이라 글에 맞는 구체적인 말을 앞에 둔다. 중복을 빼고 10개까지."""
    html = html if html is not None else path.read_text(encoding="utf-8")
    m = re.search(r"<!--\s*tags:\s*(.*?)-->", html[:4000], re.S)
    own = [t.strip() for t in m.group(1).split(",")] if m else []
    out = []
    for t in own + series.get(rel(path.parent), {}).get("tags", []):
        if t and t.lower() not in {x.lower() for x in out}:
            out.append(t)
    return out[:MAX_TAGS]


def archived(path):
    return path.relative_to(SRC).parts[0] == "_archive"


def category_of(path, series):
    """시리즈 폴더의 부모 경로 = 블로그 카테고리. 경로와 카테고리를 두 곳에 적지 않기 위해서다."""
    return series.get(rel(path.parent), {}).get("category") or path.parent.parent.relative_to(SRC).as_posix()


def title_of(path, series):
    """제목 = titles 덮어쓰기 > "접두어 " + 파일명(번호_ 뒤).
    접두어는 파일명이 "N편"·"번외"·"실습-N" 으로 시작할 때만 붙인다. "Micrometer 1편" 처럼
    하위 시리즈 이름으로 시작하는 파일에 상위 시리즈 이름을 겹쳐 붙이지 않기 위해서다.
    실습 글은 "실습-1 - 주제" 파일명을 "실습-1 : 주제" 제목으로 바꾼다. 파일명에는 콜론을 못 쓴다."""
    conf = series.get(rel(path.parent), {})
    stem = re.sub(r"^\d+[a-z]?_", "", path.stem)
    if stem in conf.get("titles", {}):
        return conf["titles"][stem]
    stem = re.sub(r"^(실습-\d+) - ", r"\1 : ", stem)
    prefix = conf.get("prefix")
    return f"{prefix} {stem}" if prefix and re.match(r"(\d+편|번외|실습-\d+)", stem) else stem


def order_key(files):
    """발행 순서 = 처음 커밋된 날짜. 단 같은 시리즈 안에서는 번호가 날짜보다 우선한다.
    (여러 편을 한 커밋에 넣거나 번호와 다른 순서로 커밋한 시리즈가 있다)
    티스토리는 발행일을 과거로 되돌릴 수 없으므로, 목록 순서는 만드는 순서로만 정해진다."""
    first = {}
    for f in files:
        out = subprocess.run(["git", "log", "--follow", "--diff-filter=A", "--format=%aI", "--", str(f)],
                             cwd=ROOT, capture_output=True, text=True).stdout.split()
        first[f] = out[-1] if out else "9999"
    key = {}
    for d in {f.parent for f in files}:
        latest = ""
        for f in sorted(x for x in files if x.parent == d):
            latest = max(latest, first[f])
            key[f] = (latest, rel(f))
    return key


def plan(series, manifest, update_linked=False):
    """(동작, 경로, 제목, 해시, 기존 항목) 목록. 동작: new / update / rename / skip-linked."""
    files = post_files()
    key = order_key(files)
    files.sort(key=key.get)
    present = {rel(f) for f in SRC.rglob("*.html")}
    orphans = {e["sha256"]: k for k, e in manifest.items() if k not in present and e.get("sha256")}
    # 짝지어 둔 글(해시 없음)의 파일이 사라졌다면 이름이 바뀐 것일 수 있다. 해시가 없어
    # 새 파일과 이어 줄 수 없으므로, 그대로 두면 새 글로 중복 발행된다. 사람이 매니페스트 키를 고칠 때까지 막는다.
    lost = [k for k, e in manifest.items() if k not in present and e.get("sha256") is None]
    if lost:
        sys.exit("짝지어 둔 글의 파일이 없다. 이름을 바꿨다면 tistory-manifest.json 의 키를 새 경로로 고칠 것:\n  "
                 + "\n  ".join(lost))
    out = []
    for f in files:
        text = f.read_text(encoding="utf-8")
        # 해시는 렌더 결과로 잰다. 다른 글이 새로 올라가 목차 링크가 생기면 이 글도 다시 쓰게 된다
        h, key, title = sha(render(f, text, manifest, files)), rel(f), title_of(f, series)
        category = category_of(f, series)
        entry = manifest.get(key)
        if entry is None:
            # 목차 전환과 파일명 변경이 겹치면 이전 목차의 해시로도 찾아 중복 생성을 막는다.
            if orphans and h not in orphans:
                legacy_hash = sha(add_lead(_legacy_series(f, text, manifest)))
                if legacy_hash in orphans:
                    h = legacy_hash
            if h in orphans:
                out.append(("rename", f, title, h, (orphans[h], manifest[orphans[h]])))
            else:
                out.append(("new", f, title, h, None))
        elif entry.get("sha256") is None:
            out.append(("update" if update_linked else "skip-linked", f, title, h, (key, entry)))
        elif (entry["sha256"] != h or entry.get("title") != title or entry.get("category") != category
              or entry.get("tags", []) != tags_of(f, series, text)):
            out.append(("update", f, title, h, (key, entry)))
    return sorted(out, key=lambda r: r[0] == "new")  # 안정 정렬: 순서는 유지하고 수정을 앞으로


def header_leak(html):
    """스타일 태그 앞에 주석 밖 글자가 있으면 그 글자를 돌려준다. 없으면 빈 문자열.
    템플릿 머리 주석을 잘라 붙이다 주석이 일찍 닫혀, 안내문이 본문 글자로 보이고
    가짜 스타일 태그가 폰트 규칙을 망가뜨린 글이 여러 편 나왔다(2026-09-30)."""
    m = re.search(r"<style>\s*\n\s*@import", html)
    if not m:
        return "(스타일 블록을 찾지 못했다)"
    pre = html[:m.start()]
    if pre.count("<!--") != pre.count("-->"):
        return "(머리 주석의 여닫이 수가 맞지 않는다)"
    return re.sub(r"<!--.*?-->", "", pre, flags=re.S).strip()[:80]


# ---------------------------------------------------------------- 올리기 직전 변환
# 저장소 파일은 그대로 두고 블로그에 올라가는 HTML 만 바꾼다. 두 변환 모두 다른 글의 글 번호나
# 글의 내용에서 나오는 값이라, 파일에 적어 두면 번호가 바뀔 때마다 여러 파일을 손으로 고쳐야 한다.

def _toc_key(s, subtitle=False):
    """목차 줄과 파일명을 같은 모양으로 맞춘다: 태그·"N편." 같은 머리를 떼고 글자만 남긴다.
    목차에는 파일명에 없는 " : 부제" 가 붙기도 한다. subtitle=False 면 그 부제를 뗀다."""
    s = re.sub(r"<[^>]+>|&[a-z]+;", "", s).strip()
    s = re.sub(r"^.{0,20}?\d+편\s*[-.·:]\s*", "", s)
    return re.sub(r"[\s\W_]+", "", s if subtitle else s.split(" : ")[0]).lower()


def _toc_target(line, here, files):
    """목차 한 줄이 가리키는 파일. 같은 폴더를 먼저, 없으면 전체에서 찾는다. 못 찾으면 None."""
    m = re.match(r"\s*(\d+)~\d+편", re.sub(r"<[^>]+>", "", line))
    if m:  # "8~11편. 둘째 날…" 은 묶음의 첫 편으로
        return next((f for f in files if f.parent == here.parent
                     and re.match(rf"\d+[a-z]?_{m.group(1)}편\b", f.stem)), None)
    wants = {_toc_key(line), _toc_key(line, subtitle=True)}  # "StatsD : UDP로…" ↔ 파일명 "StatsD, UDP로…"
    if min(map(len, wants)) < 4:
        return None

    def score(f):
        return max(difflib.SequenceMatcher(None, w, _toc_key(_stem(f))).ratio() for w in wants)
    for pool in ([f for f in files if f.parent == here.parent], files):
        best = max(pool, key=score, default=None)
        if best and score(best) >= 0.8:
            return best
    return None


def _stem(f):
    return re.sub(r"^\d+[a-z]?_", "", f.stem)


SERIES_LIMIT = 5
SERIES_BOX = re.compile(r'(<div class="obsv-series">\s*<div class="obsv-st">.*?</div>)(.*?)(\n</div>)', re.S)
CURRENT_ROW = re.compile(r'<b>([^<>]+)</b>\s*(?:&larr;|←)\s*지금 이 글')


def _series_order(path):
    number = re.match(r'^(\d+)([a-z]?)_', path.name)
    if not number:
        raise ValueError(f"시리즈 파일의 순번을 확인할 수 없음: {path}")
    return int(number[1]), number[2]


def _current_label(path, html):
    box = SERIES_BOX.search(html)
    labels = CURRENT_ROW.findall(box[2]) if box else []
    if len(labels) != 1:
        raise ValueError(f"시리즈 박스에 현재 글 표시가 정확히 하나 필요함: {path}")
    return labels[0]


def link_series(path, html, manifest, files):
    """같은 폴더의 파일 순번으로 직전 공개 글을 고른다. 실습과 번외도 각각 한 편이다."""
    if '<div class="obsv-series">' not in html:
        return html
    entry = manifest.get(rel(path))
    if entry and entry.get("visibility") != "public":
        # 기존 비공개 글은 저장 당시와 같을 때만 구형 목차를 유지한다.
        # 새 글의 기본 저장 상태도 비공개이므로 공개 범위만 보고 이전 형식으로 되돌리면 안 된다.
        legacy = _legacy_series(path, html, manifest)
        if sha(add_lead(legacy)) == entry.get("sha256"):
            return legacy

    current = _current_label(path, html)
    order = _series_order(path)
    previous = [f for f in files if f.parent == path.parent
                and manifest.get(rel(f), {}).get("visibility") == "public"
                and _series_order(f) < order]
    rows = []
    for f in sorted(previous, key=_series_order)[-SERIES_LIMIT:]:
        post_id = manifest[rel(f)]["id"]
        label = _current_label(f, f.read_text(encoding="utf-8"))
        rows.append(f'<a href="{BLOG}/{post_id}" style="color:inherit">{label}</a>')
    rows.append(f'<b>{current}</b> &larr; 지금 이 글')
    body = "\n  " + "<br>\n  ".join(rows)
    return SERIES_BOX.sub(lambda m: m[1] + body + m[3], html, count=1)


def _legacy_series(path, html, manifest):
    """이전 목차의 해시를 복원할 때는 이름이 바뀌기 전의 파일 목록을 쓴다."""
    files = [ROOT / key for key in manifest]
    def box(m):
        # 시리즈 이름 줄(<div class="obsv-st">)은 첫 편 줄과 <br> 없이 붙어 있으므로 먼저 떼어 낸다
        head = re.match(r'\s*<div class="obsv-st">.*?</div>', m.group(2), re.S)
        out = [head.group(0)] if head else []
        rest = m.group(2)[head.end():] if head else m.group(2)
        for line in re.split(r"(<br\s*/?>)", rest):
            if "obsv-st" in line or "지금 이 글" in line or "<a " in line or not line.strip() or line.startswith("<br"):
                out.append(line)
                continue
            t = _toc_target(line, path, files)
            post = manifest.get(rel(t)) if t and t != path else None
            if not post:
                out.append(line)
                continue
            lead, body = re.match(r"(\s*)(.*?)\s*$", line, re.S).groups()
            out.append(f'{lead}<a href="{BLOG}/{post["id"]}" style="color:inherit">{body}</a>')
        return m.group(1) + "".join(out) + m.group(3)
    return re.sub(r'(<div class="obsv-series">)(.*?)(\n</div>)', box, html, count=1, flags=re.S)


def add_lead(html):
    """글 첫머리 주석 `<!-- lead: … -->` 를 목차 앞 첫 문단으로 꺼낸다.
    티스토리는 본문 첫 글자들을 목록·검색 미리보기 문구로 쓴다. 목차가 맨 앞이면 미리보기가
    "1편. … 2편. …" 이 돼서, 검색 결과에서 글이 무엇에 관한 것인지 보이지 않았다."""
    m = re.search(r"<!--\s*lead:\s*(.*?)\s*-->", html[:6000], re.S)
    if not m or 'class="obsv-lead"' in html:
        return html
    p = (f'<p class="obsv-lead" style="font-size:17px;line-height:1.75;color:#5f594d;margin:0 0 20px">'
         f'{m.group(1)}</p>\n\n')
    i = html.find('<div class="obsv-series">')
    if i < 0:
        i = html.find('<div class="obsv-wrap">')
        i = html.find("\n", i) + 1 if i >= 0 else -1
    return html[:i] + p + html[i:] if i >= 0 else html


def render(path, html, manifest, files):
    return add_lead(link_series(path, html, manifest, files))


def post_files():
    return [f for f in SRC.rglob("*.html") if not archived(f)]


def mask_ok(path):
    if not MASK_EXTRA.exists():
        sys.exit(f"조직 목록({MASK_EXTRA})이 없어 마스킹 검사를 할 수 없다. 올리지 않는다.")
    r = subprocess.run([sys.executable, str(MASK_CHECK), str(path), "--extra", str(MASK_EXTRA),
                        "--allow", str(ROOT / ".mask-allow")], capture_output=True, text=True)
    if r.returncode:
        print(r.stdout)
    return r.returncode == 0


def expected(html):
    body = re.sub(r"<(style|script)\b.*?</\1>", "", html, flags=re.S)
    body = re.sub(r"<svg\b.*?</svg>", "", body, flags=re.S)
    text = re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", body))
    return html.count("<svg"), len(text)


# ---------------------------------------------------------------- 브라우저

def open_ctx(p, headless=True):
    ctx = p.chromium.launch_persistent_context(str(PROFILE), channel="chrome", headless=headless)
    if STATE.exists():
        ctx.add_cookies(json.loads(STATE.read_text())["cookies"])
    return ctx


LOCK = HOME / ".lock"


def hold_lock(blocking):
    """sync 와 keepalive 가 state.json 을 동시에 쓰지 않게 한다. 잡지 못하면 None."""
    fd = open(LOCK, "w")
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        return fd
    except BlockingIOError:
        fd.close()
        return None


def keep_state(ctx):
    ctx.storage_state(path=str(STATE))
    STATE.chmod(0o600)


def on_dialog(d):
    # "…에 저장된 글이 있습니다" 를 수락하면 예전 임시저장본이 비동기로 복원되며 넣은 본문을 덮는다.
    # 본문은 매번 새로 넣으므로 복원은 거절한다. 모드 변경 확인 등 나머지는 수락한다.
    if "저장된 글" in d.message:
        d.dismiss()
    else:
        d.accept()


def ensure_login(page):
    page.goto(f"{BLOG}/manage/newpost/")
    page.wait_for_load_state("networkidle")
    if "auth/login" not in page.url:
        return
    # TSSESSION 은 몇 시간 만에도 끊긴다. 카카오 간편로그인(_kawlt, 약 1개월)이 살아 있으면
    # 간편로그인 화면에 저장된 계정이 뜨고, 그 계정을 누르면 비밀번호 없이 돌아온다.
    # 계정을 누르지 않고 기다리기만 하면 복구되지 않는다 (2026-09-29 두 번 그랬다)
    page.get_by_text("카카오계정으로 로그인").first.click()
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(2000)
    if "login/simple" in page.url:
        picked = page.evaluate("""() => {
            const e = [...document.querySelectorAll('a.wrap_profile, li, button, a')]
                .find(e => e.offsetParent && e.innerText.includes('@') && !e.innerText.includes('삭제'));
            if (e) e.setAttribute('data-pick', '1');
            return !!e }""")
        if picked:
            page.click("[data-pick='1']")
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(3000)
    page.goto(f"{BLOG}/manage/newpost/")
    page.wait_for_load_state("networkidle")
    if "auth/login" not in page.url and "kakao.com" not in page.url:
        keep_state(page.context)
        print("  (간편로그인으로 세션 복구)")
    if "auth/login" in page.url or "kakao.com" in page.url:
        print(f"재로그인 필요(간편로그인도 만료): {sys.argv[0]} login", file=sys.stderr)
        sys.exit(EXIT_RELOGIN)


def pick_category(page, path_name):
    """'상위/하위' 이름으로 카테고리를 고른다. 목록에서 하위는 '- 이름' 으로 나온다."""
    if not path_name:
        return
    page.click("#category-btn")
    page.wait_for_timeout(500)
    items = page.evaluate("() => [...document.querySelectorAll('[id^=category-item-]')].map(e => [e.id, e.innerText.trim()])")
    parent, full = None, {}
    for id_, label in items:
        if label.startswith("- "):
            full[f"{parent}/{label[2:]}"] = id_
        else:
            parent = label
            full[label] = id_
    if path_name not in full:
        sys.exit(f"티스토리에 카테고리 '{path_name}' 가 없다. 먼저 만들거나 tistory-series.json 을 고칠 것.")
    page.click(f"#{full[path_name]}")


def cm_value(page):
    return page.evaluate(f"() => {CM}.CodeMirror.getValue()")


def fill_editor(page, html):
    """본문을 키보드 입력으로 넣는다.

    기존 글을 열면 원래 본문이 모드 전환 뒤에 비동기로 늦게 들어와 넣은 내용을 덮는다.
    그래서 에디터 값이 1초간 변하지 않을 때까지 기다린 뒤 전체를 바꾸고, 다르면 다시 한다."""
    for attempt in range(3):
        prev, still = None, 0
        for _ in range(20):
            page.wait_for_timeout(500)
            cur = cm_value(page)
            still = still + 1 if cur == prev else 0
            prev = cur
            if still >= 2:
                break
        page.evaluate(f"() => {{ const c = {CM}.CodeMirror; c.focus(); c.execCommand('selectAll') }}")
        page.keyboard.insert_text(html)
        for _ in range(20):
            page.wait_for_timeout(500)
            if cm_value(page) == html:
                return
    import difflib
    got = cm_value(page)
    diff = list(difflib.unified_diff(html.splitlines(), got.splitlines(), lineterm="", n=0))[:12]
    raise RuntimeError(f"에디터에 넣은 내용이 원문과 다르다 ({len(got)}/{len(html)}자)\n" + "\n".join(l[:160] for l in diff))


def set_tags(page, tags):
    """기존 태그를 전부 지우고 다시 넣는다. 입력 후 Enter 로 한 개씩 확정된다."""
    for _ in range(40):
        btn = page.query_selector(".editor_tag .txt_tag .btn_delete")
        if not btn:
            break
        btn.click()
        page.wait_for_timeout(100)
    for t in tags:
        page.fill("#tagText", t)
        page.keyboard.press("Enter")
        page.wait_for_timeout(150)
    got = page.evaluate("() => [...document.querySelectorAll('.editor_tag .txt_tag a:not(.btn_delete)')].map(a => a.innerText.trim().replace(/^#/, ''))")
    if sorted(x.lower() for x in got) != sorted(x.lower() for x in tags):
        raise RuntimeError(f"태그 입력이 어긋났다: {got} / {tags}")


def write_post(page, html, title, category, post_id=None, visibility="private", tags=()):
    url = f"{BLOG}/manage/newpost/{post_id}?type=post&returnURL=ENTRY" if post_id else f"{BLOG}/manage/newpost/"
    page.goto(url)
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(1500)
    if post_id and f"/newpost/{post_id}" not in page.url:
        # 삭제된 글이면 "잘못된 요청이거나 삭제된 글입니다" 후 빈 새 글 화면으로 튕긴다.
        # 여기서 계속 쓰면 새 글이 엉뚱한 순서로 생기므로 멈춘다
        sys.exit(f"/{post_id} 가 없다(삭제됨?). tistory-manifest.json 에서 이 번호를 빼거나 reorder 할 것")
    page.click("#editor-mode-layer-btn-open")
    page.click("#editor-mode-html")  # 모드 변경 confirm 은 dialog 핸들러가 수락한다
    page.wait_for_timeout(1000)
    page.fill("#post-title-inp", title)
    pick_category(page, category)
    fill_editor(page, html)
    set_tags(page, list(tags))
    page.click("#publish-layer-btn")
    page.wait_for_timeout(1200)
    # 발행 창의 기본값은 그 글의 현재 공개 범위가 아니라 직전에 저장한 설정일 때가 있다.
    # 그래서 수정할 때도 항상 명시적으로 고른다 (한 번 비공개 글 9편이 공개로 저장됐다)
    page.check(RADIO[visibility])
    page.wait_for_timeout(300)
    page.check(RADIO[visibility])
    page.click("#publish-btn")
    try:
        page.wait_for_url(lambda u: "/manage/newpost" not in u, timeout=30000)
    except Exception:
        shot = HOME / "last-failure.png"
        page.screenshot(path=str(shot))
        toast = page.evaluate("() => [...document.querySelectorAll('[class*=toast],[class*=alert],[class*=layer_]')].map(e => e.innerText.trim()).filter(Boolean).join(' | ')")
        raise RuntimeError(f"저장 후 화면이 넘어가지 않았다. 화면: {shot}  메시지: {toast[:300]}")
    m = re.search(r"tistory\.com/(\d+)$", page.url)
    return m.group(1) if m else None


def find_post_id(page, title, tries=1):
    """관리 목록에서 제목이 정확히 같은 글의 번호. 저장 직후에는 목록 반영이 늦어 여러 번 본다."""
    for n in range(tries):
        if n:
            page.wait_for_timeout(3000)
        page.goto(f"{BLOG}/manage/posts/?searchKeyword={quote(title)}&searchType=title&visibility=all")
        page.wait_for_load_state("networkidle")
        ids = page.evaluate("""t => [...document.querySelectorAll('a')]
            .filter(a => /tistory\\.com\\/\\d+$/.test(a.href) && a.innerText.trim() === t)
            .map(a => +a.href.split('/').pop())""", title)
        if ids:
            return str(max(ids))
    return None


def current_visibility(page, post_id):
    page.goto(f"{BLOG}/{post_id}")
    page.wait_for_load_state("networkidle")
    v = page.evaluate("() => document.querySelector('[data-entry-visibility]')?.dataset.entryVisibility")
    return {"private": "private", "protected": "protected", "public": "public"}.get(v)


def verify(page, post_id, html, visibility, tags=()):
    want_svg, want_len = expected(html)
    got_vis = current_visibility(page, post_id)  # 글 페이지를 연다
    if got_vis != visibility:
        return False, f"공개 범위가 {got_vis} 다 (목표 {visibility})"
    got_tags = page.evaluate("() => [...document.querySelectorAll('.box-tag a[rel=tag]')].map(a => a.innerText.trim())")
    got_tags = sorted({t.lower() for t in got_tags})
    if got_tags != sorted({t.lower() for t in tags}):
        return False, f"태그가 다르다: {got_tags} / {sorted(tags)}"
    got = page.evaluate("""() => { const a = document.querySelector('.contents_style');
        if (!a) return null;
        const c = a.cloneNode(true); c.querySelectorAll('svg,style,script').forEach(e => e.remove());
        return { svg: a.querySelectorAll('svg').length, len: c.innerText.replace(/\\s+/g, '').length } }""")
    if not got:
        return False, "본문 영역을 못 찾았다"
    ok = got["svg"] == want_svg and got["len"] >= 0.9 * want_len
    return ok, f"svg {got['svg']}/{want_svg} · 글자 {got['len']}/{want_len}"


# ---------------------------------------------------------------- 명령

def cmd_keepalive(_):
    """브라우저 없이 쿠키만으로 관리 페이지를 열고, 새로 받은 쿠키를 state.json 에 되쓴다."""
    lock = hold_lock(blocking=False)
    if lock is None:
        return  # sync 가 도는 중이면 그쪽이 세션을 쓰고 있다
    state = json.loads(STATE.read_text())
    jar = http.cookiejar.CookieJar()
    for c in state["cookies"]:
        jar.set_cookie(http.cookiejar.Cookie(
            0, c["name"], c["value"], None, False, c["domain"], True, c["domain"].startswith("."),
            c["path"], True, c.get("secure", False), None if c["expires"] < 0 else int(c["expires"]),
            c["expires"] < 0, None, None, {"HttpOnly": None} if c.get("httpOnly") else {}))
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    opener.addheaders = [("User-Agent", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                                        "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36")]
    stamp = datetime.now().isoformat(timespec="seconds")
    try:
        final = opener.open(f"{BLOG}/manage/", timeout=30).geturl()
    except Exception as e:
        print(f"{stamp} 네트워크 오류, 다음 주기에 다시: {e}")
        return
    if "auth/login" in final:
        print(f"{stamp} 세션 만료. 사람이 '{sys.argv[0]} login' 해야 한다")
        sys.exit(EXIT_RELOGIN)
    known = {(c["name"], c["domain"], c["path"]): c for c in state["cookies"]}
    for k in jar:
        key = (k.name, k.domain, k.path)
        if key in known:
            known[key]["value"] = k.value
            if k.expires:
                known[key]["expires"] = float(k.expires)
    state["cookies"] = list(known.values())
    STATE.write_text(json.dumps(state))
    STATE.chmod(0o600)
    print(f"{stamp} 세션 유지됨")


def cmd_login(_):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx = open_ctx(p, headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://www.tistory.com/auth/login")
        print("창에서 로그인할 것. 카카오 화면에서 '간편로그인 정보 저장'을 체크하면 만료 시 자동 복구된다.")
        deadline = time.time() + 600
        while time.time() < deadline:
            if any(c["name"] == "TSSESSION" for c in ctx.cookies("https://www.tistory.com")):
                page.goto(f"{BLOG}/manage")
                page.wait_for_load_state("networkidle")
                if "/manage" in page.url and "login" not in page.url:
                    keep_state(ctx)
                    print("로그인 저장됨")
                    ctx.close()
                    return
            time.sleep(3)
        sys.exit("10분 안에 로그인하지 않았다")


def cmd_plan(a):
    series, manifest = load_json(SERIES, {}), load_json(MANIFEST, {})
    rows = plan(series, manifest, a.update_linked)
    for act, f, title, _, _ in rows:
        print(f"{act:12} {title}   [{rel(f.parent)}]")
    counts = {}
    for r in rows:
        counts[r[0]] = counts.get(r[0], 0) + 1
    print("\n" + (" · ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "올릴 것 없음"))
    missing = sorted({rel(f.parent) for _, f, *_ in rows if rel(f.parent) not in series})
    if missing:
        print("tistory-series.json 에 없는 폴더(접두어 없이 파일명만 제목이 된다):", *missing, sep="\n  ")


def _drain(queue, refill):
    """큐를 하나씩 꺼낸다. 비면 refill() 로 한 번 더 채워 본다. 꺼낸 항목의 처리가 끝난 뒤에
    다음을 달라고 할 때 refill 이 불리므로, 마지막 항목의 결과까지 보고 채울 수 있다."""
    while True:
        if not queue:
            queue += refill()
        if not queue:
            return
        yield queue.pop(0)


def cmd_sync(a):
    from playwright.sync_api import sync_playwright
    series, manifest = load_json(SERIES, {}), load_json(MANIFEST, {})
    lock = hold_lock(blocking=True)  # keepalive 가 state.json 을 쓰는 중이면 기다린다
    def todo():
        rows = [r for r in plan(series, manifest, a.update_linked) if r[0] != "skip-linked"]
        return [r for r in rows if a.only in rel(r[1])] if a.only else rows
    rows = todo()
    rows = rows[: a.limit] if a.limit else rows
    if not rows:
        print("올릴 것 없음")
        return
    failed, series_changed = 0, False
    files = post_files()
    with sync_playwright() as p:
        ctx = open_ctx(p)
        page = ctx.new_page()
        page.on("dialog", on_dialog)
        refused = []

        def on_response(r):
            if r.url.endswith("/manage/post.json") and r.status >= 400:
                try:
                    refused.append(r.text()[:200])
                except Exception:
                    refused.append(f"HTTP {r.status}")
        page.on("response", on_response)
        ensure_login(page)
        def refill():
            # 시리즈 구성이나 확인한 공개 범위가 달라지면 뒤쪽 글의 목차도 다시 확인한다.
            nonlocal series_changed
            if not series_changed or a.limit:
                return []
            series_changed = False
            return [r for r in todo() if r[0] == "update"]

        for i, (act, f, title, _, prev) in enumerate(_drain(list(rows), refill)):
            if i:
                time.sleep(a.interval)
            key, raw = rel(f), f.read_text(encoding="utf-8")
            leak = header_leak(raw)
            if leak:
                print(f"✗ 머리 주석 밖에 글자가 있다, 건너뜀: {key} → {leak!r}")
                failed += 1
                continue
            if not mask_ok(f):
                print(f"✗ 마스킹 검사 실패, 건너뜀: {key}")
                failed += 1
                continue
            post_id = prev[1]["id"] if prev else None
            if not post_id:
                # 앞선 실행이 저장 후 멈췄다면 글은 이미 있다. 다시 만들지 않고 그 글을 고친다
                post_id = find_post_id(page, title, tries=3)  # 목록 반영이 늦으면 한 번으로는 놓친다
                if post_id in {e["id"] for e in manifest.values()}:
                    sys.exit(f"같은 제목의 글 /{post_id} 가 이미 다른 파일에 배정돼 있다. 매니페스트를 확인할 것: {title}")
                if post_id:
                    act = "adopt"
            category = category_of(f, series)
            # 기존 글은 블로그의 현재 공개 범위를 그대로 지킨다. 매니페스트 값을 쓰면 사람이 공개로
            # 바꾼 글을 다음 수정 때 비공개로 되돌리고, 검증도 그 값과 비교하니 통과해 버린다
            visibility = current_visibility(page, post_id) if post_id else a.visibility
            if post_id and not visibility:
                sys.exit(f"/{post_id} 의 공개 범위를 읽지 못했다. 글이 있는지 확인할 것")
            # 사람이 공개 범위를 바꾼 경우에도 현재 상태로 목차를 만들고 후속 글을 다시 계산한다.
            render_manifest = manifest
            if prev and (act == "rename" or prev[1].get("visibility") != visibility):
                render_manifest = {**manifest, key: {**prev[1], "visibility": visibility}}
            html = render(f, raw, render_manifest, files)
            h = sha(html)
            tags = tags_of(f, series, html)
            print(f"… {act} {title}" + (f" (/{post_id})" if post_id else ""))
            try:
                got = write_post(page, html, title, category, post_id, visibility, tags)
            except RuntimeError:
                if refused:
                    print(f"✗ 티스토리가 저장을 거부했다: {refused[-1]}")
                    ctx.close()
                    sys.exit(EXIT_DAILY_LIMIT if "최대" in refused[-1] else 1)
                raise
            series_changed |= not prev or prev[1].get("visibility") != visibility or act == "rename"
            post_id = post_id or got or find_post_id(page, title, tries=5)
            if not post_id:
                print("✗ 저장 후 글 번호를 못 찾았다. 중복을 막기 위해 여기서 멈춘다.")
                sys.exit(1)
            ok, detail = verify(page, post_id, html, visibility, tags)
            if act == "rename":
                manifest.pop(prev[0], None)
            # 검증 실패여도 글은 이미 있으므로 번호는 기록한다. 해시를 비워 다음 sync 에서 다시 쓰게 한다.
            manifest[key] = {"id": post_id, "title": title, "category": category, "visibility": visibility, "tags": tags,
                             "sha256": h if ok else "",
                             "synced_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            save_manifest(manifest)
            keep_state(ctx)
            print(f"{'✓' if ok else '✗ 검증 실패'} /{post_id}  {detail}")
            failed += not ok
        ctx.close()
    sys.exit(1 if failed else 0)


def cmd_reorder(a):
    """이미 만든 글(짝지은 글 제외)의 번호를 발행 순서대로 다시 배정한다.
    번호가 작은 글에 순서가 앞선 파일을 넣는다. 남는 파일은 다음 sync 가 순서대로 새로 만든다.
    매니페스트만 바꾼다. 실제 글 내용은 다음 sync 가 고친다."""
    series, manifest = load_json(SERIES, {}), load_json(MANIFEST, {})
    slots = sorted((e["id"] for e in manifest.values() if e.get("sha256") is not None), key=int)
    linked = {k for k, e in manifest.items() if e.get("sha256") is None}
    files = [f for f in SRC.rglob("*.html")
             if not archived(f) and rel(f) not in linked]
    key = order_key(files)
    files.sort(key=key.get)
    new = {k: e for k, e in manifest.items() if k in linked}
    for slot, f in zip(slots, files):
        old = next((k for k, e in manifest.items() if e["id"] == slot), None)
        print(f"/{slot}  {title_of(f, series)}" + ("" if old == rel(f) else f"   (이전: {manifest[old]['title']})"))
        # 해시를 비워 다음 sync 가 반드시 다시 쓰게 한다
        new[rel(f)] = {"id": slot, "title": "", "category": None, "sha256": "", "synced_at": None}
    if not a.apply:
        print("\n미리보기다. --apply 로 매니페스트에 쓴다.")
        return
    save_manifest(new)
    print(f"\n{len(slots)}개 재배정. 이제 sync 를 돌릴 것.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("login")
    sub.add_parser("keepalive")
    sub.add_parser("reorder").add_argument("--apply", action="store_true")
    for name in ("plan", "sync"):
        s = sub.add_parser(name)
        s.add_argument("--update-linked", action="store_true", help="손으로 올려 짝지어 둔 글도 저장소 내용으로 덮는다")
    s.add_argument("--limit", type=int)
    s.add_argument("--only", help="경로에 이 문자열이 든 파일만")
    s.add_argument("--visibility", choices=["private", "public"], default="private",
                   help="새 글의 공개 범위. 기존 글은 블로그의 현재 값을 읽어 유지한다")
    s.add_argument("--interval", type=int, default=15, help="글 사이 대기(초)")
    a = ap.parse_args()
    {"login": cmd_login, "plan": cmd_plan, "sync": cmd_sync, "reorder": cmd_reorder,
     "keepalive": cmd_keepalive}[a.cmd](a)


if __name__ == "__main__":
    main()
