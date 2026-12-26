#!/usr/bin/env python3
"""글쓰기 하네스 도우미.

  harness.py init <runDir> --id <글번호> --mode new|revise|review|figures|probe --post <경로> [--topic …] [--evidence …]… [--note …] [--diagnosis …] [--no-figures]
        args.json 에 글을 더한다(같은 id 면 바꾼다). 이미 있는 글은 원고 v1 로 남긴다. Workflow 의 args 로 그대로 넘긴다
  harness.py text <글>                 태그·그림·목차를 뺀 본문
  harness.py snapshot <글> <폴더>       내용이 바뀌었을 때만 v1, v2 … 로 남긴다
  harness.py check <글>                기계 검사. 통과하면 0, 틀린 곳이 있으면 1, 검사를 못 했으면 2
  harness.py figbase <글> <폴더>        그림을 고치기 전 글을 남긴다(이미 있으면 그대로 둔다)
  harness.py figs <글> <폴더>           그림 검사와 장면 모음. 종료 코드는 check 와 같다. 폴더 이름이 글번호다
  harness.py log <Workflow 결과 파일> <runDir>   단계별 로그(1-gen … 4-refine)와 점수 비교를 마크다운으로 쓴다
"""
import argparse, html, json, re, subprocess, sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
CHECKS = SKILL.parent / "blog-post-pipeline" / "assets"
AXIS = {"S": "구조", "E": "근거", "W": "문장", "O": "고유성"}


def text(path):
    s = Path(path).read_text(encoding="utf-8")
    if Path(path).suffix.lower() not in (".html", ".htm"):
        return s.strip()
    s = re.sub(r"<!--.*?-->|<style.*?</style>", "", s, flags=re.S)
    s = re.sub(r"<svg.*?</svg>", "[그림]", s, flags=re.S)
    s = re.sub(r'<div class="obsv-series".*?</div>', "", s, count=1, flags=re.S)
    s = re.sub(r"<h[1-3][^>]*>", "\n## ", s)
    s = re.sub(r"<(p|li|div|tr)[^>]*>", "\n", s)
    s = html.unescape(re.sub(r"<[^>]+>", "", s))
    return re.sub(r"\n\s*\n+", "\n", s).strip()


def snapshot(path, folder):
    folder = Path(folder); folder.mkdir(parents=True, exist_ok=True)
    now = Path(path).read_bytes()
    old = sorted(folder.glob("v*" + Path(path).suffix), key=lambda f: int(re.sub(r"\D", "", f.stem)))
    if old and old[-1].read_bytes() == now:
        return old[-1]
    new = folder / f"v{len(old) + 1}{Path(path).suffix}"
    new.write_bytes(now)
    return new


def git(path, *a):
    return subprocess.run(["git", "-C", str(Path(path).resolve().parent), *a], capture_output=True, text=True)


def check(path):
    p = Path(path)
    if not p.exists():
        print("FAIL 글 파일이 없다:", path); return 1
    jobs = [[str(CHECKS / "mask-check.py"), str(p)]]
    extra = Path.home() / ".config" / "blog-mask.txt"
    if extra.exists():
        jobs[0] += ["--extra", str(extra)]
    known = git(p, "ls-files", "--error-unmatch", p.name).returncode == 0
    if p.suffix.lower() == ".html" and known:
        jobs.append([str(CHECKS / "revise-check.py"), str(p)])
    rc = 0
    if p.suffix.lower() == ".html" and not known:
        s = p.read_text(encoding="utf-8")
        for t in ("div", "p", "span", "b", "code", "ul", "ol", "li", "table", "tr", "td", "th", "h2", "h3", "svg"):
            o, c = len(re.findall(rf"<{t}\b", s)), len(re.findall(rf"</{t}>", s))
            if o != c:
                print(f"FAIL 태그 짝: <{t}> {o}개, </{t}> {c}개"); rc = 1
    for j in jobs:
        if not Path(j[0]).exists():
            print("FAIL 검사를 못 했다. 도구가 없다:", j[0]); rc = 2; continue
        r = subprocess.run([sys.executable, *j], capture_output=True, text=True)
        print((r.stdout + r.stderr).strip())
        if r.returncode:
            print("FAIL", Path(j[0]).name); rc = rc or 1
    print("통과" if rc == 0 else "통과 못 함")
    return rc


def figbase(path, folder):
    f = Path(folder) / "before-fig.html"; f.parent.mkdir(parents=True, exist_ok=True)
    if not f.exists():
        f.write_bytes(Path(path).read_bytes())
    return f


def figs(path, folder):
    base = Path(folder) / "before-fig.html"
    if not base.exists():
        print("FAIL 검사를 못 했다. 고치기 전 글이 없다(figbase 를 먼저 부른다)"); return 2
    pythons = [sys.executable, str(Path.home() / ".local/share/tistory-uploader/venv/bin/python")]
    py = next((x for x in pythons if Path(x).exists() and subprocess.run([x, "-c", "import playwright"], capture_output=True).returncode == 0), None)
    if not py:
        print("FAIL 검사를 못 했다. playwright 가 깔린 python 이 없다"); return 2
    r = subprocess.run([py, str(SKILL / "assets" / "fig-check.py"), str(path), "--id", Path(folder).name, "--base", str(base), "--out", str(Path(folder) / "shots")], capture_output=True, text=True)
    print(r.stdout.strip())
    if r.returncode not in (0, 1) or not r.stdout.strip().endswith(("OK", "실패")):
        print("FAIL 검사를 못 했다:", r.stderr.strip()[-500:]); return 2
    return r.returncode


def init(a):
    if not re.fullmatch(r"[a-z][a-z0-9-]*", a.id):
        sys.exit("글번호는 영문 소문자로 시작하고 소문자·숫자·줄표만 쓴다(그림 클래스 이름이 된다)")
    run = Path(a.run).resolve(); run.mkdir(parents=True, exist_ok=True)
    f = run / "args.json"
    d = json.loads(f.read_text()) if f.exists() else {"posts": [], "maxRounds": 2}
    top = git(a.post, "rev-parse", "--show-toplevel").stdout.strip() if Path(a.post).resolve().parent.exists() else ""
    d.update(root=top or str(Path.cwd()), skill=str(SKILL), runDir=str(run))
    if a.mode != "new" and not Path(a.post).exists():
        sys.exit(f"글 파일이 없다: {a.post}")
    if a.mode == "new" and Path(a.post).exists():
        sys.exit(f"새 글인데 이미 파일이 있다. 덮어쓰지 않는다: {a.post}")
    if a.mode == "new" and not (a.topic and a.evidence):
        sys.exit("새 글에는 --topic 과 --evidence 가 있어야 한다")
    lost = [e for e in a.evidence if not e.startswith("http") and not Path(e).expanduser().exists()]
    if lost:
        sys.exit("근거 자료가 없다: " + ", ".join(lost))
    if a.diagnosis and (a.mode != "revise" or not Path(a.diagnosis).exists()):
        sys.exit("--diagnosis 는 revise 에서만 쓰고, 파일이 있어야 한다")
    post = {"id": a.id, "path": str(Path(a.post).resolve()), "mode": a.mode, "evidence": a.evidence, "topic": a.topic, "note": a.note, "diagnosis": a.diagnosis and str(Path(a.diagnosis).resolve())}
    if a.no_figures:
        post["figures"] = "off"
    d["posts"] = [p for p in d["posts"] if p["id"] != a.id] + [{k: v for k, v in post.items() if v}]
    f.write_text(json.dumps(d, ensure_ascii=False, indent=1))
    if a.mode != "new":
        print("원고", snapshot(a.post, run / a.id))
    print("args", f, "글", len(d["posts"]), "편")


def result(path):
    s = Path(path).read_text(encoding="utf-8")
    d = json.loads(s)
    d = d.get("result", d) if isinstance(d, dict) else d
    return json.loads(d) if isinstance(d, str) else d


def table(scores):
    out = ["| 채점 | " + " | ".join(AXIS.values()) + " | 합계 | 판정 |", "|---|" + "---|" * 6]
    for name, t in scores:
        out.append(f"| {name} | " + " | ".join(str(t["axis"][k]) for k in AXIS) + f" | {t['sum'] if t['valid'] else '무효'} | {'통과' if t['pass'] else '미달'} |")
    return "\n".join(out)


def issues_md(items):
    return "\n".join(f"{n}. **{i['severity']}** 「{i['quote']}」\n   - 문제: {i['problem']}\n   - 제안: {i['suggestion']}" for n, i in enumerate(items, 1)) or "지적 없음"


def write_log(path, run):
    for r in result(path):
        d = Path(run) / r["id"]; d.mkdir(parents=True, exist_ok=True)
        w = lambda name, body: (d / name).write_text(body.strip() + "\n", encoding="utf-8")
        w("1-gen.md", f"# 1. 초안\n\n모드: {r['mode']}\n\n" + "\n\n".join(f"## {k}\n\n```json\n{json.dumps(r[k], ensure_ascii=False, indent=1)}\n```" for k in ("plan", "draft") if r.get(k)) if r.get("plan") or r.get("draft") else f"# 1. 초안\n\n모드: {r['mode']}. 이번 실행에서는 초안을 새로 쓰지 않았어요.")
        w("2-critique.md", "# 2. 비평\n\n" + "\n\n".join(f"## {c['who']}\n\n{c['verdict']}\n\n{issues_md(c['issues'])}" for c in r.get("critics") or [] if c))
        scores = [("1차", r["score1"])] if r.get("score1") else []
        scores += [(f"{x['n'] + 1}차", x["score"]) for x in r["rounds"]]
        w("3-eval.md", "# 3. 평가\n\n" + (table(scores) if scores else "채점하지 못했어요.") + "".join(
            f"\n\n## {name} 항목별\n\n" + "\n".join(f"- {'✅' if i['pass'] else '❌'} **{i['code']}** {i['reason']} 「{i['evidence']}」" for i in t.get("items") or []) for name, t in scores))
        w("4-refine.md", "# 4. 퇴고\n\n" + ("\n\n".join(
            f"## {x['n']}바퀴\n\n지적 {x['given']}건 중 반영 {sum(k['action'] == 'applied' for k in x['fix']['decisions'])}건, 거절 {sum(k['action'] == 'rejected' for k in x['fix']['decisions'])}건, 답이 없는 것 {x['unanswered']}건\n\n"
            + "\n".join(f"- {'반영' if k['action'] == 'applied' else '**거절**'}: {k['issue']} → {k['reason']}" for k in x["fix"]["decisions"])
            + "\n\n재검: " + ("깨끗함" if x["check"]["clean"] else "남음") + "".join(f"\n- 더 고침: {k}" for k in x["check"]["fixedNow"]) + "".join(f"\n- 남음: {k}" for k in x["check"]["remaining"])
            + "\n\n국문학자 재독: " + (f"{x['reread']['verdict']}\n\n{issues_md(x['reread']['issues'])}" if x.get("reread") else "끝나지 않음") for x in r["rounds"]) or "퇴고까지 가지 않았어요.")
          + "".join("\n\n## 문장만 고치기 " + str(n) + "\n\n" + "\n".join(f"- {'반영' if k['action'] == 'applied' else '**거절**'}: {k['issue']} → {k['reason']}" for k in l["finish"]["decisions"])
                    + "\n\n국문학자 재독: " + (f"{l['reread']['verdict']}\n\n{issues_md(l['reread']['issues'])}" if l.get("reread") else "끝나지 않음") for n, l in enumerate(r.get("light") or [], 1))
          + ("\n\n## 마무리\n\n" + "\n".join(f"- {'반영' if k['action'] == 'applied' else '**거절**'}: {k['issue']} → {k['reason']}" for k in r["finish"]["decisions"]) if r.get("finish") else ""))
        f = r.get("figures")
        if f:
            w("5-figures.md", f"# 5. 그림\n\n상태: {f['status']} {f.get('why', '')}\n\n" + "\n".join(f"- 그림 {k['n']}{' (새로 그림)' if k['isNew'] else ''}: {k['point']}\n  - 움직임: {k['motion']}\n  - 글자: {', '.join(k['textChanges']) or '그대로'}" for k in (f.get("draw") or {}).get("figures", []))
              + ("\n\n## 글 단계에서 넘어온 지적\n\n" + "\n".join(f"- {k.get('from', '')}: {k['problem']}" for k in r["forFigures"]) if r.get("forFigures") else "")
              + ("\n\n## 넘어온 지적에 답한 것\n\n" + "\n".join(f"- {'반영' if k['action'] == 'applied' else '**거절**'}: {k['issue']} → {k['reason']}" for k in f["draw"]["handled"]) if (f.get("draw") or {}).get("handled") else "")
              + "".join(f"\n\n## {n}번째 검수\n\n{v['verdict']}\n\n" + ("\n".join(f"- **{k['severity']}** 그림 {k['figure']}: {k['problem']} → {k['suggestion']}" for k in v["issues"]) or "지적 없음") for n, v in enumerate(f.get("reviews") or [], 1)))
        print(r["id"], r["status"], r.get("why", ""), "→", d)
        if scores:
            print(table(scores))


ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
sub = ap.add_subparsers(dest="cmd", required=True)
s = sub.add_parser("init"); s.add_argument("run"); s.add_argument("--id", required=True); s.add_argument("--post", required=True)
s.add_argument("--mode", required=True, choices=["new", "revise", "review", "figures", "probe"]); s.add_argument("--topic"); s.add_argument("--note"); s.add_argument("--diagnosis"); s.add_argument("--no-figures", action="store_true"); s.add_argument("--evidence", action="append", default=[])
for n in ("text", "check"):
    sub.add_parser(n).add_argument("path")
for n, second in (("snapshot", "folder"), ("figbase", "folder"), ("figs", "folder"), ("log", "run")):
    s = sub.add_parser(n); s.add_argument("path"); s.add_argument(second)

if __name__ == "__main__":
    a = ap.parse_args()
    if a.cmd == "text": print(text(a.path))
    elif a.cmd == "snapshot": print(snapshot(a.path, a.folder))
    elif a.cmd == "figbase": print(figbase(a.path, a.folder))
    elif a.cmd == "figs": sys.exit(figs(a.path, a.folder))
    elif a.cmd == "check": sys.exit(check(a.path))
    elif a.cmd == "init": init(a)
    else: write_log(a.path, a.run)
