"""승인한 JAR만으로 호출 대상을 찾고, 빠지거나 바뀐 JAR과 네트워크 차단을 비교한다.
python3 run.py <JDK 17 홈> <JDK 21 홈>
"""
import hashlib, os, pathlib, shutil, socket, subprocess, sys, tempfile, threading

HERE = pathlib.Path(__file__).resolve().parent
OFFLINE = ["sandbox-exec", "-p", "(version 1)(allow default)(deny network*)"] if shutil.which("sandbox-exec") else None

def sh(*cmd):
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True)

def jar(jdk, source, out, class_path=None):
    with tempfile.TemporaryDirectory() as classes:
        r = sh(jdk / "bin/javac", "--release", "17", "-d", classes, *source.rglob("*.java")); assert r.returncode == 0, r.stderr
        manifest = []
        if class_path:
            (out.parent / "manifest.txt").write_text(f"Class-Path: {class_path}\n"); manifest = ["--manifest", out.parent / "manifest.txt"]
        # 날짜를 고정해 같은 소스에서 늘 같은 바이트가 나오게 한다.
        r = sh(jdk / "bin/jar", "--create", "--date", "2027-01-01T00:00:00Z", "--file", out, *manifest, "-C", classes, "."); assert r.returncode == 0, r.stderr

def calls(jdk, work, lib, *flags, app="app", approved="approved.txt", prefix=()):
    version, home = jdk
    return sh(*prefix, home / "bin/java", "-cp", work / f"tool-{version}", "Calls", HERE / app, lib, work / approved, *flags)

def run(jdk, work, label, lib, *flags, **options):
    r = calls(jdk, work, lib, *flags, **options)
    print(f"[{label}] 종료 {r.returncode}\n{r.stdout.rstrip()}{r.stderr[:400]}")

def main(homes):
    with tempfile.TemporaryDirectory() as tmp:
        work = pathlib.Path(tmp)
        jdks = []
        for home in homes:
            home = pathlib.Path(home); version = sh(home / "bin/java", "-version").stderr.split('"')[1]
            jdks.append((version, home))
            r = sh(home / "bin/javac", "-d", work / f"tool-{version}", HERE / "Calls.java"); assert r.returncode == 0, r.stderr
        builder = jdks[0][1]
        for name in ("good", "missing", "swapped", "extra", "linked"): (work / name).mkdir()
        jar(builder, HERE / "dep-v1", work / "good/dep.jar")
        jar(builder, HERE / "dep-v2", work / "swapped/dep.jar")
        shutil.copy(work / "good/dep.jar", work / "extra/dep.jar")
        shutil.copy(work / "swapped/dep.jar", work / "extra/a-other.jar")       # 승인하지 않은 JAR이 이름순으로 앞에 온다
        jar(builder, HERE / "dep-v1", work / "linked/dep.jar", class_path="more.jar")   # 승인한 JAR이 more.jar를 가리킨다
        jar(builder, HERE / "extra", work / "linked/more.jar")
        for approved, name in (("approved.txt", "good"), ("approved-linked.txt", "linked")):
            digest = hashlib.sha256((work / name / "dep.jar").read_bytes()).hexdigest()
            (work / approved).write_text(f"{digest}  dep.jar\n"); print(f"{approved}: {digest[:16]}…  dep.jar")
        for jdk in jdks:
            print(f"\n== JDK {jdk[0]}")
            run(jdk, work, "승인한 JAR 그대로", work / "good")
            run(jdk, work, "JAR이 없음", work / "missing")
            run(jdk, work, "JAR이 없음, 승인 확인 끔", work / "missing", "--no-approval")
            run(jdk, work, "같은 이름, 다른 내용", work / "swapped")
            run(jdk, work, "같은 이름, 다른 내용, 승인 확인 끔", work / "swapped", "--no-approval")
            run(jdk, work, "승인하지 않은 JAR이 하나 더 있음", work / "extra")
            run(jdk, work, "승인하지 않은 JAR이 하나 더 있음, 승인 확인 끔", work / "extra", "--no-approval")
            linked = dict(app="app-extra", approved="approved-linked.txt")
            run(jdk, work, "승인한 JAR의 매니페스트가 승인하지 않은 JAR을 불러옴, 매니페스트 확인 끔", work / "linked", "--no-manifest-check", **linked)
            run(jdk, work, "승인한 JAR의 매니페스트가 승인하지 않은 JAR을 불러옴", work / "linked", **linked)
            run(jdk, work, "JDK 21에 생긴 메서드를 부르는 소스", work / "good", app="app21")
        print("\n== 네트워크 차단")
        if not OFFLINE: print("sandbox-exec이 없어 건너뜀"); return
        server = socket.create_server(("127.0.0.1", 0)); port = server.getsockname()[1]
        def serve():
            while True:
                try: server.accept()[0].close()
                except OSError: return
        threading.Thread(target=serve, daemon=True).start()
        probe = [sys.executable, "-c", f"import socket; socket.create_connection(('127.0.0.1', {port}), 2); print('연결됨')"]
        for label, prefix in (("차단 안 함", []), ("차단함", OFFLINE)):
            r = sh(*prefix, *probe); print(f"[{label}] 로컬 서버 접속: {(r.stdout.strip() or r.stderr.strip().splitlines()[-1])}")
        for jdk in jdks:
            plain, offline = (calls(jdk, work, work / "good", prefix=p) for p in ([], OFFLINE))
            print(f"[JDK {jdk[0]}] 차단한 채 분석: 종료 {offline.returncode}, 차단하지 않은 결과와 {'같음' if plain.stdout == offline.stdout else '다름'}")

if __name__ == "__main__":
    main(sys.argv[1:])
