"""준비한 파일에 최종 이름을 붙이는 방법을 비교한다. 이미 파일이 있을 때, 둘이 동시에 붙일 때, 쓰다가 멈췄을 때를 본다.
python3 claim.py <시험할 폴더>...
"""
import ctypes, errno, multiprocessing, os, platform, shutil, signal, sys, tempfile

MAC = sys.platform == "darwin"
libc = ctypes.CDLL(None, use_errno=True)
SIZE = 64 * 1024
mp = multiprocessing.get_context("fork")

def libcall(name, *args):
    if getattr(libc, name)(*args) != 0:
        code = ctypes.get_errno(); raise OSError(code, os.strerror(code))

def write(fd, data, hook):
    os.write(fd, data[:SIZE // 2]); hook("half"); os.write(fd, data[SIZE // 2:]); os.fsync(fd)

def temp(folder, data, hook):
    """최종 이름과 같은 폴더에 임시 파일을 만들고 내용을 다 쓴다."""
    fd, path = tempfile.mkstemp(prefix=".tmp-", dir=folder)
    try: write(fd, data, hook)
    finally: os.close(fd)
    return path

def publish_temp(publish):
    def install(final, data, hook):
        path = temp(os.path.dirname(final), data, hook)
        try: publish(path, final, hook)
        finally:
            if os.path.exists(path): os.unlink(path)
    return install

def rename(path, final, hook): hook("publish"); os.rename(path, final)
def check_rename(path, final, hook):
    if os.path.exists(final): raise FileExistsError(errno.EEXIST, "있음")
    hook("publish"); os.rename(path, final)
def link(path, final, hook): hook("publish"); os.link(path, final)
def rename_excl(path, final, hook):
    hook("publish")
    if MAC: libcall("renamex_np", path.encode(), final.encode(), 0x4)                     # RENAME_EXCL
    else: libcall("renameat2", -100, path.encode(), -100, final.encode(), 1)              # RENAME_NOREPLACE
def clone(path, final, hook): hook("publish"); libcall("clonefile", path.encode(), final.encode(), 0)

def open_excl(final, data, hook):
    hook("publish"); fd = os.open(final, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try: write(fd, data, hook)
    finally: os.close(fd)

def tmpfile_link(final, data, hook):
    folder = os.open(os.path.dirname(final), os.O_RDONLY | os.O_DIRECTORY)
    try:
        fd = os.open(".", os.O_TMPFILE | os.O_RDWR, 0o644, dir_fd=folder)                 # 이름이 없는 파일
        try:
            write(fd, data, hook); hook("publish")
            # dst_dir_fd를 넘기지 않으면 파이썬이 linkat 대신 link를 불러 /proc 안의 링크 자체를 연결하려 한다.
            os.link(f"/proc/self/fd/{fd}", os.path.basename(final), dst_dir_fd=folder, follow_symlinks=True)
        finally: os.close(fd)
    finally: os.close(folder)

METHODS = {"rename": publish_temp(rename), "있는지 확인하고 rename": publish_temp(check_rename), "O_EXCL로 열고 쓰기": open_excl,
           "link": publish_temp(link), "renamex_np RENAME_EXCL" if MAC else "renameat2 RENAME_NOREPLACE": publish_temp(rename_excl)}
if MAC: METHODS["clonefile"] = publish_temp(clone)
else: METHODS["O_TMPFILE + linkat"] = tmpfile_link

def attempt(install, final, data, hook=lambda step: None):
    try: install(final, data, hook); return "성공"
    except OSError as e: return errno.errorcode.get(e.errno, str(e.errno))

def content(path):
    if not os.path.exists(path): return "없음"
    data = open(path, "rb").read()
    return f"{chr(data[0])} {len(data) * 100 // SIZE}%" if len(set(data)) == 1 else f"섞임 {len(data)}"

def racer(install, root, letter, barrier, results, rounds):
    for i in range(rounds):
        # 이름을 붙이는 호출 바로 앞에서 둘이 만난다. 확인이 따로 있는 방법은 확인을 마친 뒤다.
        results.put((i, letter, attempt(install, f"{root}/{i}/app.jar", letter.encode() * SIZE, lambda s: barrier.wait(10) if s == "publish" else None)))

def race(install, root, rounds):
    for i in range(rounds): os.mkdir(f"{root}/{i}")
    barrier, results = mp.Barrier(2), mp.Queue()
    workers = [mp.Process(target=racer, args=(install, root, letter, barrier, results, rounds)) for letter in "AB"]
    for w in workers: w.start()
    done = {}
    for _ in range(rounds * 2): i, letter, result = results.get(timeout=30); done.setdefault(i, {})[letter] = result
    for w in workers: w.join()
    both = sum(list(r.values()) == ["성공"] * 2 for r in done.values())
    one = sum(list(r.values()).count("성공") == 1 for r in done.values())
    kept = sum(content(f"{root}/{i}/app.jar") in [f"{k} 100%" for k, v in r.items() if v == "성공"] for i, r in done.items() if list(r.values()).count("성공") == 1)
    return both, one, kept

def die_half(install, final):
    def half(step):
        if step == "half": os.kill(os.getpid(), signal.SIGKILL)
    attempt(install, final, b"A" * SIZE, half)

def filesystem(folder):
    if MAC:
        device = os.popen(f"df '{folder}' | tail -1 | cut -d' ' -f1").read().strip()
        return next(l.split("(")[1].split(",")[0] for l in os.popen("mount") if l.startswith(device + " "))
    mounts = [l.split()[1:3] for l in open("/proc/mounts")]
    return max((m for m in mounts if (folder.rstrip("/") + "/").startswith(m[0].rstrip("/") + "/")), key=lambda m: len(m[0]))[1]

def main(folders, rounds=200):
    print(f"{platform.system()} {platform.release()} / Python {platform.python_version()} / 경쟁 {rounds}번")
    for folder in folders:
        fs = filesystem(folder)
        print(f"\n== {fs}")
        for name, install in METHODS.items():
            root = tempfile.mkdtemp(prefix="claim-", dir=folder)
            try:
                final = f"{root}/app.jar"; open(final, "wb").write(b"O" * SIZE)
                first = attempt(install, final, b"A" * SIZE)
                if first in ("EOPNOTSUPP", "ENOTSUP", "EISDIR", "EINVAL"): print(f"  {name}: 쓸 수 없음({first})"); continue
                print(f"  {name}")
                print(f"    이미 파일이 있음: {first}, 남은 내용 {'기존 그대로' if content(final)[0] == 'O' else '새 파일로 바뀜'}")
                os.mkdir(f"{root}/race"); both, one, kept = race(install, f"{root}/race", rounds)
                print(f"    둘이 동시에: 둘 다 성공 {both}번, 하나만 성공 {one}번(성공한 쪽 내용이 남음 {kept}번)")
                os.mkdir(f"{root}/die"); final = f"{root}/die/app.jar"
                p = mp.Process(target=die_half, args=(install, final)); p.start(); p.join()
                left = len([f for f in os.listdir(f"{root}/die") if f != "app.jar"]); state = content(final)
                print(f"    절반 쓰고 강제 종료: 최종 이름 {state}, 임시 파일 {left}개, 다시 설치하면 {attempt(install, final, b'B' * SIZE)}")
            finally: shutil.rmtree(root)

if __name__ == "__main__":
    main(sys.argv[1:] or ["."])
