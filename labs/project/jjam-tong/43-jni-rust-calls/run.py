"""한 번 빌드한 Rust 라이브러리에서 정적 호출 후보를 뽑고, Java로 불러 남은 실행 기록과 나란히 놓는다.
python3 run.py <JDK 홈> [rustc 경로]
"""
import os, pathlib, re, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
JAVA, RUSTC = pathlib.Path(sys.argv[1]) / "bin", (sys.argv[2:] or ["rustc"])[0]
INPUTS = [7, 60, -3, 0]

def sh(*cmd, **env):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, env={**os.environ, **env})
    assert r.returncode == 0, r.stderr
    return r

def short(symbol):
    """_ZN3lab6adjust17h…E 를 adjust 로 바꾼다. 이 크레이트의 함수가 아니면 None."""
    if symbol.startswith("Java_"): return symbol
    m = re.fullmatch(r"_ZN3lab(\d+)(\w+?)17h[0-9a-f]{16}E", symbol)
    return m[2] if m and len(m[2]) == int(m[1]) else None

def candidates(ir):
    """LLVM 중간 표현에서 함수마다 직접 부르는 같은 크레이트의 함수와, 대상을 모르는 호출 수를 센다."""
    edges, indirect, current = {}, {}, None
    for line in ir.splitlines():
        if line.startswith("define "): current = short(re.search(r'@"?([\w.$]+)"?\(', line)[1]); edges.setdefault(current, [])
        elif line == "}": current = None
        elif current and re.search(r"\b(call|invoke)\b", line):
            direct = re.search(r'\b(?:call|invoke)\b.*?@"?([\w.$]+)"?\(', line)
            if direct: target = short(direct[1]); target and edges[current].append(target)
            elif re.search(r"\b(?:call|invoke)\b[^@]*%\w+\(", line): indirect[current] = indirect.get(current, 0) + 1
    return {k: [t for t in v if t != "enter"] for k, v in edges.items() if k and k != "enter"}, indirect

def main():
    with tempfile.TemporaryDirectory() as tmp:
        out = pathlib.Path(tmp); library = out / "liblab.native"
        print(sh(RUSTC, "--version").stdout.strip(), "/", sh(JAVA / "java", "-version").stderr.splitlines()[0])
        for level in (0, 3):
            common = ("--crate-name", "lab", "--crate-type", "cdylib", "--edition=2021", "-Ccodegen-units=1", f"-Copt-level={level}")
            emit = f"--emit=llvm-ir={out}/lab-{level}.ll" + (f",link={library}" if level == 0 else "")
            sh(RUSTC, *common, emit, HERE / "lab.rs")
        static, indirect = candidates((out / "lab-0.ll").read_text())
        print("\n1. 정적 호출 후보 (최적화 끔, 실행할 라이브러리와 같은 빌드)")
        for caller, targets in static.items():
            if targets or caller in indirect:
                print(f"  {caller} -> {', '.join(targets)}" + (f", 대상을 모르는 호출 {indirect[caller]}개" if caller in indirect else ""))
        optimized, _ = candidates((out / "lab-3.ll").read_text())
        print(f"  같은 소스를 -Copt-level=3으로 빌드하면: 같은 크레이트 안의 직접 호출 {sum(map(len, static.values()))}개 -> {sum(map(len, optimized.values()))}개")

        sh(JAVA / "javac", "-d", out, HERE / "Lab.java")
        code = sh(JAVA / "javap", "-c", "-p", "-cp", out, "Lab").stdout
        print("\n2. Java 쪽 정적 호출:", "main -> score" if re.search(r"invokestatic.*Method score:", code) else "없음",
              "/ 구현이 Java 밖에 있음(native)" if "static native int score(int)" in code else "")

        def call(value, **env): return sh(JAVA / "java", "--enable-native-access=ALL-UNNAMED", "-cp", out, "Lab", library, value, **env)
        reached = {"Java_Lab_score"}
        while True:
            more = {t for c in reached for t in static.get(c, [])} - reached
            if not more: break
            reached |= more
        names = [n for n in ("score", "adjust", "clamp", "fallback", "bonus")]
        print("\n3. 입력마다 남은 실행 기록")
        seen = {}
        for value in INPUTS:
            r = call(value, LAB_RECORD="1"); seen[value] = r.stderr.split()
            print(f"  score({value}) = {r.stdout.strip()}: {' | '.join(r.stderr.splitlines())}")
        silent = [call(value) for value in INPUTS]
        print("  기록을 끄면:", ", ".join(f"score({v}) = {r.stdout.strip()}" for v, r in zip(INPUTS, silent)), "/ 기록", sum(len(r.stderr.split()) for r in silent), "줄")

        print("\n4. 나란히 놓기 (숫자는 기록된 횟수)")
        print("  함수      정적 후보  " + "  ".join(f"{f'입력 {v}':>6}" for v in INPUTS))
        for n in names:
            print(f"  {n:<9} {'있음' if n in reached else '없음'}       " + "  ".join(f"{seen[v].count(n):>6}" for v in INPUTS))

main()
