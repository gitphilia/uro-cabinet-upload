# -*- coding: utf-8 -*-
"""
의사랑 Cabinet 자동 업로드 (방광스캔 / 우로플로우)

사용:
  python cabinet_upload.py                  -> 오늘 파일, 시험모드(열기 안 누름)
  python cabinet_upload.py --since 20261101 -> 11/1 이후 파일, 시험모드
  python cabinet_upload.py --real           -> 실제 업로드
  python cabinet_upload.py --list           -> 목록/보류만 출력, 화면 조작 없음

원칙
- 파일명에서 이름+ID를 뽑고, 우로플로우는 같은 날 같은 이름 방광스캔에서 ID를 가져온다.
- 이상한 파일(ID 없음, 이름에 숫자, pre/post ID 불일치, 동명이인 등)은 '보류'로 빼고 손대지 않는다.
- 차트를 연 뒤 메인 창 제목과 Cabinet 창 제목의 이름이 파일 이름과 같을 때만 올린다.
- 업로드 후 서버 Cabinet 폴더(X:)에 'CABINET_*_{ID}_{원본파일명}' 이 생겼는지 확인한다.
  (이 파일명 속 차트번호 = 실제로 열려 있던 차트번호 -> 차트번호까지 검증됨)
- 이미 X:에 올라가 있는 파일은 건너뛴다.
"""
import argparse, csv, datetime as dt, os, re, sys, time, traceback, warnings
warnings.filterwarnings("ignore")
from collections import defaultdict

# ===== 설정 =====
def _host_up(path, timeout=1.5):
    """\\\\IP\\공유 경로면 그 PC가 켜져 있는지 1.5초 안에 확인 (꺼진 PC를 건드리면 윈도우가 1분 넘게 멈춤)"""
    import socket
    m = re.match(r"^\\\\([^\\]+)\\", path)
    if not m:
        return True
    try:
        socket.create_connection((m.group(1), 445), timeout=timeout).close()
        return True
    except OSError:
        return False

def _first_dir(cands):
    for c in cands:
        if c.startswith("\\\\") and not _host_up(c):
            continue
        try:
            if os.path.isdir(c):
                return c
        except Exception:
            pass
    return None

BLADDER_DIR = r"D:\환자차트\Bladder Scan"
UROFLOW_CANDS = [r"\\192.168.0.8\Uroflow"]   # 우로플로우 검사 PC 공유 - 읽기만 (새 파일 복사에만 씀, 꺼져 있으면 건너뜀)
UROFLOW_SRC = _first_dir(UROFLOW_CANDS) or UROFLOW_CANDS[0]
UROFLOW_DIR = r"D:\환자차트\Ufoflowmetry"     # 여기로 복사해 와서 여기서 업로드

# 드라이브 문자(X:, Z:)는 재부팅·관리자 권한 실행 때 안 보일 수 있어서 네트워크 주소를 먼저 씀
CABINET_CANDS = [r"\\192.168.0.100\CABFile", "X:\\"]
CABINET_SHARE = _first_dir(CABINET_CANDS) or CABINET_CANDS[0]
MAX_CHART = 15000          # 가장 큰 차트번호(대략). 실행 때 파일 기준으로 갱신
CHART_LIMIT = 99999        # 10만 이상 번호는 오타로 봄(예: 111595)
LOOKUP_MAX = 120           # 한 번 실행에 의사랑 이름 조회 최대 횟수(1회 15~30초)
USE_NAME_HISTORY = False   # True: 우로플로우 단독 검사도 과거 방광스캔의 같은 이름 ID(1개일 때)로 자동 업로드
CAT_PATH = {"bladder": r"\FileCabinet\Mediraum\Bladder Scan",
            "uroflow": r"\FileCabinet\Mediraum\Uroflowmetry"}
HERE = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(HERE, "logs")
os.makedirs(LOG_DIR, exist_ok=True)
RUN_ID = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
LOG_PATH = os.path.join(LOG_DIR, f"run_{RUN_ID}.log")

def log(msg):
    line = f"{dt.datetime.now():%H:%M:%S} {msg}"
    print(line)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(line + "\n")

# ===== 1. 파일 목록 만들기 =====
# 방광스캔: 이름_[pre|post(1,2)_]ID_YYYYMMDD-HHMMSS.jpg   (공백·오타 psot 허용)
RE_BL = re.compile(r"^(?P<name>[가-힣A-Za-z]+)_(?:(?P<pp>pre|post|psot)\d?\s*_\s*)?(?P<id>\d{1,6})_(?P<d>\d{8})-(?P<t>\d{6})\.jpg$", re.I)
RE_BL_NOID = re.compile(r"^(?P<name>[가-힣A-Za-z]+)_(?P<pp>pre|post|psot)\d?\s*_\s*(?P<d>\d{8})-(?P<t>\d{6})\.jpg$", re.I)
# 우로플로우: YYYYMMDD_HHMMSS_이름[ID].jpg  (이름 뒤에 차트번호를 붙여 입력하면 ID로 인식: 홍길동12345 / 홍길동_12345)
RE_UF = re.compile(r"^(?P<d>\d{8})_(?P<t>\d{6})_\s*(?P<name>[가-힣A-Za-z]+)\s*_?\s*(?P<id>\d{1,6})?\s*\.jpg$", re.I)
RE_TS = re.compile(r"(\d{8})[-_](\d{6})")
RE_SUB = re.compile(r"^\d{6}$")          # 월 폴더 YYYYMM

def list_jpgs(base):
    """루트 + YYYY/YYYYMM 하위폴더의 jpg -> [(파일명, 전체경로)]"""
    out = []
    def add(d):
        try:
            for f in os.listdir(d):
                fp = os.path.join(d, f)
                if f.lower().endswith(".jpg") and os.path.isfile(fp):
                    out.append((f, fp))
        except Exception as e:
            log(f"[오류] 폴더 읽기 실패 {d}: {e}")
    add(base)
    try:
        for y in os.listdir(base):
            yp = os.path.join(base, y)
            if re.fullmatch(r"20\d\d", y) and os.path.isdir(yp):
                for m in os.listdir(yp):
                    if RE_SUB.fullmatch(m) and os.path.isdir(os.path.join(yp, m)):
                        add(os.path.join(yp, m))
    except Exception as e:
        log(f"[오류] 하위폴더 읽기 실패 {base}: {e}")
    return out

def cabinet_index():
    """X: 전체에서 이미 올라간 파일 -> {(종류, 검사일시): {차트번호}}  (파일명 오타가 고쳐져도 일시로 대조)"""
    idx = defaultdict(set)
    for y in os.listdir(CABINET_SHARE):
        yp = os.path.join(CABINET_SHARE, y)
        if not (re.fullmatch(r"20\d\d", y) and os.path.isdir(yp)):
            continue
        for m in os.listdir(yp):
            mp = os.path.join(yp, m)
            if not os.path.isdir(mp):
                continue
            for f in os.listdir(mp):
                mm = re.match(r"^CABINET_\d{12}_(\d+)_(.*)$", f)
                if not mm:
                    continue
                rest = mm.group(2)
                t1 = re.search(r"(\d{8})-(\d{6})", rest)
                t2 = re.search(r"^(\d{8})_(\d{6})_", rest)
                if t1:
                    idx[("bladder", t1.group(1) + t1.group(2))].add(mm.group(1))
                elif t2:
                    idx[("uroflow", t2.group(1) + t2.group(2))].add(mm.group(1))
    return idx

def mcf_index():
    """우로플로우 원본(.mcf)에서 검사일시 -> (이름, 차트번호). 원본 안 'PAIN' 블록에 직원이 입력한 이름·ID가 들어 있음"""
    idx = {}
    raw = os.path.join(UROFLOW_DIR, "Raw")
    for root, dirs, files in os.walk(raw):
        for f in files:
            if not f.lower().endswith(".mcf"):
                continue
            t = re.match(r"^(\d{8})_(\d{6})_", f)
            if not t:
                continue
            try:
                with open(os.path.join(root, f), "rb") as fh:
                    d = fh.read(1024)
                i = d.find(b"PAIN")
                if i < 0:
                    continue
                nm = d[i+4:i+132].decode("utf-16le", "replace").split("\x00")[0].strip()
                pid = d[i+132:i+196].decode("utf-16le", "replace").split("\x00")[0].strip()
            except Exception:
                continue
            if re.fullmatch(r"\d{1,6}", pid):
                idx[t.group(1) + t.group(2)] = (nm, pid)
    return idx

def apply_id_fixes():
    """id_fix.csv (파일명,올바른ID) 에 적힌 방광스캔 파일의 ID를 고쳐서 이름 변경. 처리한 줄은 id_fix_done.csv로 옮김"""
    fp = os.path.join(HERE, "id_fix.csv")
    if not os.path.exists(fp):
        return
    rows = [r for r in csv.reader(open(fp, encoding="utf-8-sig")) if len(r) >= 2 and r[0].strip().lower().endswith(".jpg")]
    if not rows:
        return
    where = {f: p for f, p in list_jpgs(BLADDER_DIR)}
    left, done = [], []
    for r in rows:
        f, new_id = r[0].strip(), r[1].strip()
        m = RE_BL.match(f)
        if f not in where or not m or not re.fullmatch(r"\d{1,6}", new_id):
            left.append(r); continue
        g = f[:m.start("id")] + new_id + f[m.end("id"):]
        try:
            os.rename(where[f], os.path.join(os.path.dirname(where[f]), g))
            log(f"[ID 정정] {f} -> {g}"); done.append([f, new_id, g, dt.datetime.now().isoformat(timespec="seconds")])
        except Exception as e:
            log(f"[ID 정정 실패] {f}: {e}"); left.append(r)
    with open(fp, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh); w.writerow(["파일명", "올바른ID"]); w.writerows(left)
    with open(os.path.join(HERE, "id_fix_done.csv"), "a", newline="", encoding="utf-8-sig") as fh:
        csv.writer(fh).writerows(done)

FILEINFO = {}       # 파일명 -> {kind, path, date, ts, alt}
NAME_IDS = {}       # 이름 -> {과거 방광스캔 ID}
BL_DAY = {}         # (날짜, 이름) -> {ID}
ALREADY = {}        # 파일명 -> {이미 올라가 있는 차트}
UF_DAY = defaultdict(set)   # (날짜, 이름) -> {우로플로우 원본 ID}
NAME_CACHE_PATH = os.path.join(HERE, "chart_names.json")

def load_name_cache():
    import json
    try:
        with open(NAME_CACHE_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}

def save_name_cache(c):
    import json
    try:
        with open(NAME_CACHE_PATH, "w", encoding="utf-8") as fh:
            json.dump(c, fh, ensure_ascii=False, indent=0)
    except Exception as e:
        log(f"[이름표 저장 실패] {e}")

NEAR_DAYS = 7      # 검사일과 파일 저장일이 다를 수 있어 앞뒤 7일까지 같은 검사로 봄

def near_ids(table, d, name, days=NEAR_DAYS):
    """(날짜,이름)->{ID} 표에서 d 앞뒤 days일 안의 ID. 가까운 날짜부터 [(거리, {ID})]"""
    try:
        base = dt.datetime.strptime(d, "%Y%m%d").date()
    except ValueError:
        return []
    out = []
    for k in range(days + 1):
        got = set()
        for sgn in ((0,) if k == 0 else (-1, 1)):
            dd = (base + dt.timedelta(days=sgn * k)).strftime("%Y%m%d")
            got |= table.get((dd, name), set())
        if got:
            out.append((k, got))
    return out

def nearest_unique(table, d, name):
    """가장 가까운 날짜의 ID가 하나면 그 ID, 아니면 None. 범위 안 전체 ID도 같이 돌려줌"""
    lst = near_ids(table, d, name)
    allids = set().union(*[g for _, g in lst]) if lst else set()
    if lst and len(lst[0][1]) == 1:
        return next(iter(lst[0][1])), allids
    return None, allids

def build_queue(since, until, fix_names=False):
    items, hold = [], []
    bl_by_day_name = defaultdict(set)   # (date, name) -> {id}
    ids_by_day = defaultdict(lambda: defaultdict(set))  # date -> id -> {name}
    bl_files = list_jpgs(BLADDER_DIR)

    # 1차: 정상 파일로 같은 날 이름->ID 표 만들기 (기간 무관, ID 추정용)
    parsed = []
    for f, fp in bl_files:
        m = RE_BL.match(f)
        parsed.append((f, fp, m))
        if m:
            bl_by_day_name[(m["d"], m["name"])].add(m["id"])
            ids_by_day[m["d"]][m["id"]].add(m["name"])

    name_ids = defaultdict(set)
    for f, fp, m in parsed:
        if m:
            name_ids[m["name"]].add(m["id"])
    for f, fp, m in parsed:
        if not m:
            n = RE_BL_NOID.match(f)
            # ID 빠진 pre/post: 같은 날 같은 이름의 다른 파일에 ID가 딱 1개면 그 ID로 파일명 수정
            near = nearest_unique(bl_by_day_name, n["d"], n["name"])[0] if n else None
            if n and near and since <= n["d"] <= until:
                cid = near
                new = f"{n['name']}_{n['pp']}_{cid}_{n['d']}-{n['t']}.jpg"
                if fix_names:
                    newp = os.path.join(os.path.dirname(fp), new)
                    os.rename(fp, newp)
                    log(f"[파일명 수정] {f} -> {new}")
                    f, fp = new, newp
                    m = RE_BL.match(f)
                else:
                    hold.append(("bladder", f, n["name"], cid, f"ID 누락 - 실제모드에서 {new} 로 자동 수정 예정")); continue
            if not m:
                if RE_TS.search(f) and since <= RE_TS.search(f).group(1) <= until:
                    hold.append(("bladder", f, "", "", "파일명 형식 이상(ID 없음/순서 다름/오타 등)"))
                continue
        d = m["d"]
        if not (since <= d <= until):
            continue
        FILEINFO[f] = {"kind": "bladder", "path": fp, "date": d, "ts": d + m["t"], "alt": None}
        items.append({"kind": "bladder", "file": f, "path": fp, "name": m["name"], "id": m["id"],
                      "date": d, "ts": d + m["t"]})

    mcf = mcf_index()
    for f, fp in (list_jpgs(UROFLOW_DIR) if os.path.isdir(UROFLOW_DIR) else []):
        m = RE_UF.match(f)
        if not m:
            t = RE_TS.search(f)
            if t and since <= t.group(1) <= until:
                hold.append(("uroflow", f, "", "", "파일명 형식 이상(이름 없음 등)"))
            continue
        d = m["d"]
        if not (since <= d <= until):
            continue
        mc = mcf.get(d + m["t"])
        if mc and mc[1]:
            UF_DAY[(d, m["name"])].add(mc[1])
        FILEINFO[f] = {"kind": "uroflow", "path": fp, "date": d, "ts": d + m["t"],
                       "alt": (mc[0] if mc and mc[0] and mc[0] != m["name"] else None)}
        # 우선순위: 1) 검사기에 입력한 ID(.mcf)  2) 파일명 ID  3) 앞뒤 7일 안 같은 이름 방광스캔 ID(가까운 날 우선)
        #  -> 올릴 때 의사랑에서 이름까지 맞는지 확인, 안 맞으면 의사랑 기준으로 다시 찾음
        near, near_all = nearest_unique(bl_by_day_name, d, m["name"])
        if mc and mc[1]:
            cid = mc[1]
        elif m["id"]:
            cid = m["id"]
        elif near:
            cid = near
        elif near_all:
            hold.append(("uroflow", f, m["name"], "", f"앞뒤 {NEAR_DAYS}일 같은 이름 ID 여러개 {sorted(near_all)}")); continue
        else:                                        # 우로플로우 단독: 과거 방광스캔 전체에서 이 이름의 ID
            hist = name_ids.get(m["name"], set())
            if len(hist) == 1 and USE_NAME_HISTORY:
                cid = next(iter(hist))
                log(f"[이름으로 ID 추정] {f} -> {cid} (과거 방광스캔 기준, 동명이인 주의)")
            else:
                why = "우로플로우 단독 - 과거 방광스캔 기록 없음" if not hist else f"우로플로우 단독 - 과거 기록 ID {sorted(hist)}"
                hold.append(("uroflow", f, m["name"], "", why + " / 파일명 끝에 차트번호 붙이면 자동 처리")); continue
        items.append({"kind": "uroflow", "file": f, "path": fp, "name": m["name"], "id": cid,
                      "date": d, "ts": d + m["t"]})

    NAME_IDS.clear(); NAME_IDS.update(name_ids)
    BL_DAY.clear(); BL_DAY.update(bl_by_day_name)
    ok = []
    for it in items:
        if int(it["id"]) < 10:
            hold.append((it["kind"], it["file"], it["name"], it["id"], "차트번호가 한 자리 - 테스트 파일로 보임")); continue
        if int(it["id"]) > CHART_LIMIT:
            hold.append((it["kind"], it["file"], it["name"], it["id"], f"차트번호 {it['id']} 너무 큼 - 오타로 보임")); continue
        ok.append(it)
    return ok, hold

def sync_uroflow():
    """우로플로우 PC(Z:)의 새 파일을 로컬 Ufoflowmetry 폴더로 복사. Z:는 읽기만.
    jpg: 지난달 이전은 YYYY/YYYYMM, 이번 달은 루트. Raw(.mcf 원본)는 Raw 폴더."""
    import shutil
    if not _host_up(UROFLOW_SRC) or not os.path.isdir(UROFLOW_SRC):
        log(f"[복사] 우로플로우 PC({UROFLOW_SRC}) 접근 불가 - 복사 생략, 이미 가져온 파일로 진행")
        return
    have = set()
    for root, dirs, files in os.walk(UROFLOW_DIR):
        have.update(f.lower() for f in files)
    cur = dt.date.today().strftime("%Y%m")
    n = fail = 0
    for root, dirs, files in os.walk(UROFLOW_SRC):
        for f in files:
            if f.lower() in have or f.lower() == "thumbs.db":
                continue
            src = os.path.join(root, f)
            if f.lower().endswith(".jpg"):
                t = RE_TS.search(f)
                ym = t.group(1)[:6] if t else None
                dst_dir = UROFLOW_DIR if (not ym or ym >= cur) else os.path.join(UROFLOW_DIR, ym[:4], ym)
            elif "raw" in os.path.relpath(root, UROFLOW_SRC).lower().split(os.sep):
                dst_dir = os.path.join(UROFLOW_DIR, "Raw")
            else:
                dst_dir = os.path.join(UROFLOW_DIR, "기타")
            try:
                os.makedirs(dst_dir, exist_ok=True)
                shutil.copy2(src, os.path.join(dst_dir, f))
                have.add(f.lower()); n += 1
            except Exception as e:
                fail += 1
                if fail <= 5:
                    log(f"[복사 실패] {src}: {e}")
    log(f"[복사] 우로플로우 PC -> {UROFLOW_DIR}: 새 파일 {n}개" + (f", 실패 {fail}개" if fail else ""))

def organize(base, real):
    """루트에 있는 지난달 이전 파일을 YYYY/YYYYMM 으로 이동 (원장님 기존 방식). 이번 달 파일은 그대로."""
    cur = dt.date.today().strftime("%Y%m")
    moved = 0
    try:
        names = os.listdir(base)
    except Exception as e:
        log(f"[정리] 폴더 읽기 실패 {base}: {e}"); return
    for f in names:
        fp = os.path.join(base, f)
        if not (f.lower().endswith(".jpg") and os.path.isfile(fp)):
            continue
        t = RE_TS.search(f)
        if not t:
            continue
        ym = t.group(1)[:6]
        if ym >= cur:
            continue
        dst_dir = os.path.join(base, ym[:4], ym)
        dst = os.path.join(dst_dir, f)
        if os.path.exists(dst):
            log(f"[정리] 같은 이름 있음, 건너뜀: {f}"); continue
        if real:
            os.makedirs(dst_dir, exist_ok=True)
            os.replace(fp, dst)
        moved += 1
    log(f"[정리] {base}: 지난달 이전 파일 {moved}개 {'이동함' if real else '이동 대상(시험)'}")

# ===== 2. 의사랑 조작 =====
def ui():
    import warnings; warnings.filterwarnings("ignore")
    from pywinauto import Application, Desktop, timings
    return Application, Desktop, timings

class NameMismatch(RuntimeError):
    def __init__(self, opened, expected):
        super().__init__(f"[건너뜀] 열린 차트 이름 다름: 의사랑 '{opened}' / 파일 이름 '{expected}'")
        self.opened = opened

def similar_name(a, b):
    """한 글자 차이(오타)인지: 같은 길이에 1글자 다름, 또는 1글자 빠짐/더함"""
    if a == b:
        return True
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    if abs(len(a) - len(b)) == 1:
        s_, l_ = (a, b) if len(a) < len(b) else (b, a)
        return any(l_[:i] + l_[i+1:] == s_ for i in range(len(l_)))
    return False

def ask_timeout(msg, secs=90):
    """콘솔에서 Y/N 묻기. 사람이 없으면(시간 초과) N"""
    try:
        import msvcrt
    except Exception:
        return False
    print(f"\n{msg} (Y/N, {secs}초 안에 답 없으면 N) : ", end="", flush=True)
    end = time.time() + secs
    while time.time() < end:
        if msvcrt.kbhit():
            k = msvcrt.getwch().lower()
            print(k)
            return k == "y"
        time.sleep(0.2)
    print("(시간 초과 -> N)")
    return False

class Ysr:
    def __init__(self):
        Application, Desktop, timings = ui()
        self.Desktop = Desktop
        import win32gui, win32process
        h = win32gui.FindWindow("TfmMain", None)
        if not h:
            raise RuntimeError("의사랑 진료실 창이 없습니다")
        self.pid = win32process.GetWindowThreadProcessId(h)[1]
        self.w32 = Application(backend="win32").connect(process=self.pid)
        self.uia = Application(backend="uia").connect(process=self.pid)

    def wins(self):
        """이 프로세스의 최상위 창 목록 (열거 중 사라진 창은 무시)"""
        import win32gui, win32process
        out = []
        def cb(h, _):
            try:
                if win32process.GetWindowThreadProcessId(h)[1] == self.pid:
                    out.append((h, win32gui.GetClassName(h), win32gui.GetWindowText(h), win32gui.IsWindowVisible(h)))
            except Exception:
                pass
            return True
        try:
            win32gui.EnumWindows(cb, None)
        except Exception:
            pass
        return out

    def top(self, cls, title_re=None, timeout=10):
        end = time.time() + timeout
        while True:
            for h, c, t, vis in self.wins():
                if c == cls and vis and (title_re is None or re.search(title_re, t)):
                    return self.w32.window(handle=h)
            if time.time() >= end:
                return None
            time.sleep(0.3)

    def close_if(self, cls):
        try:
            w = self.top(cls, timeout=0.5)
            if not w:
                return
            if cls == "TfmFindPa":
                try:
                    w.child_window(title="닫기(&X)", class_name="TButton").click(); time.sleep(0.8)
                except Exception:
                    pass
                if not self.top(cls, timeout=0.3):
                    return
            w.close(); time.sleep(0.8)
        except Exception:
            pass

    def clear_popups(self):
        """차트 연 뒤 남아 있는 환자검색 창·사전점검 메시지 창 닫기 (Cabinet 버튼을 가리지 않게)"""
        self.close_if("TfmFindPa")
        for h, c, t, vis in self.wins():
            if vis and c == "TF_MesgDisplay":
                try:
                    self.w32.window(handle=h).close(); time.sleep(0.5)
                    log(f"   남아있던 사전점검창 닫음: {t[:40]}")
                except Exception:
                    pass

    def main(self):
        return self.top("TfmMain", timeout=3)

    def toolbar_button(self, name):
        m = self.uia.window(class_name="TfmMain")
        return m.child_window(title=name, control_type="Button")

    def wait_responsive(self, timeout=120):
        """의사랑이 바빠서 '응답 없음'이면 풀릴 때까지 기다림"""
        import win32gui, win32con
        h = win32gui.FindWindow("TfmMain", None)
        end = time.time() + timeout; warned = False
        while time.time() < end:
            try:
                import win32api
                win32gui.SendMessageTimeout(h, win32con.WM_NULL, 0, 0, win32con.SMTO_ABORTIFHUNG, 2000)
                return True
            except Exception:
                if not warned:
                    log("   의사랑 응답 없음 - 풀릴 때까지 기다림"); warned = True
                time.sleep(2)
        return False

    def press(self, btn_name, hotkey, expect_cls):
        """툴바 버튼 누르기: 단축키 -> invoke -> 실제 클릭 순으로 시도, expect_cls 창이 뜨면 성공"""
        # 키보드 단축키는 쓰지 않음 (진료실 입력칸에 글자가 들어갈 위험)
        self.wait_responsive()
        m = self.main()
        b = self.toolbar_button(btn_name)
        tries = [("클릭", lambda: (m.set_focus(), b.click_input())),
                 ("invoke", lambda: b.invoke())]
        for how, fn in tries:
            try:
                fn()
            except Exception as e:
                log(f"   ({btn_name} {how} 실패: {e})"); continue
            w = self.top(expect_cls, timeout=4)
            if w:
                log(f"   ({btn_name}: {how}로 열림)")
                return w
        return None

    def dump(self, why):
        log(f"   [진단:{why}] 의사랑 창 목록:")
        for h, c, t, vis in self.wins():
            if c in ("TPUtilWindow", "tooltips_class32", "ComboLBox", "IME", "MSCTFIME UI") or c.startswith("Afx:"):
                continue
            log(f"      {'보임' if vis else '숨김'} {c} {t[:50]!r}")

    def snap(self, wnd, tag):
        try:
            img = wnd.capture_as_image()
            fn = os.path.join(LOG_DIR, f"snap_{RUN_ID}_{tag}_{dt.datetime.now():%H%M%S}.png")
            img.save(fn); log(f"   화면 저장: {fn}")
        except Exception as e:
            log(f"   화면 저장 실패: {e}")

    def dialog_text(self, q):
        """메시지창 내용 읽기: 창을 앞으로 가져와 Ctrl+C (메시지창 표준 기능) -> 클립보드"""
        import win32clipboard
        from pywinauto.keyboard import send_keys
        def clip():
            try:
                win32clipboard.OpenClipboard()
                try:
                    return win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
                finally:
                    win32clipboard.CloseClipboard()
            except Exception:
                return ""
        try:
            win32clipboard.OpenClipboard(); win32clipboard.EmptyClipboard(); win32clipboard.CloseClipboard()
        except Exception:
            pass
        for _ in range(3):
            try:
                q.set_focus(); time.sleep(0.3)
                import win32gui
                if win32gui.GetForegroundWindow() != q.handle:
                    continue          # 메시지창이 맨 앞이 아니면 키를 보내지 않음
                send_keys("^c"); time.sleep(0.4)
                t = clip()
                if t:
                    return t
            except Exception:
                pass
        return ""

    def answer_no_if_new_record(self, q):
        """'진료기록이 없습니다 ... 새로 작성하시겠습니까?' 일 때만 아니오. 그 외(저장 여부 등)는 절대 안 누름"""
        txt = self.dialog_text(q)
        flat = " ".join(txt.split())
        if "진료기록이 없습니다" in flat and "새로 작성" in flat:
            q.child_window(title="아니오(&N)").click()
            log("   질문창(진료기록 새로 작성?): 아니오 선택"); time.sleep(0.8)
            return True
        self.snap(q, "질문")
        raise RuntimeError(f"모르는 질문창이라 누르지 않음: {flat[:120]!r}")

    def handle_notice(self):
        """'질문' 외 메시지창(주의·알림 등): 내용 기록 후, 버튼이 '확인' 하나뿐인 안내창이면 확인. 그 외는 중단"""
        for h, c, t, vis in self.wins():
            if vis and c == "TMessageForm" and t != "질문":
                w = self.w32.window(handle=h)
                time.sleep(1.0)
                try:
                    btns = [x.window_text() for x in w.children() if x.window_text()]
                except Exception:
                    return False
                txt = " ".join(self.dialog_text(w).split())
                log(f"   [{t}] 창: {txt[:150]!r} 버튼 {btns}")
                if "저장하지 않았습니다" in txt and "아니오(&N)" in btns:
                    # 진료기록이 수정된 채 저장 안 됨 -> 자동화는 진료기록을 고치지 않으므로 저장하지 않음(아니오)
                    w.child_window(title="아니오(&N)").click(); time.sleep(1.0)
                    log(f"   [{t}] '수정된 진료기록 저장?' -> 아니오(저장 안 함)")
                    return True
                ok_btns = [b for b in btns if b.replace("&", "").startswith(("확인", "OK", "닫기"))]
                if len(btns) == 1 and ok_btns:
                    w.child_window(title=btns[0]).click(); time.sleep(0.8)
                    log(f"   [{t}] 안내창 확인 누름")
                    return True
                self.snap(w, t)
                raise RuntimeError(f"모르는 [{t}] 창 (버튼 {btns}) - 누르지 않음")
        return False

    def find_question(self):
        """'질문' 창을 찾고 '아니오(&N)'가 생길 때까지 최대 15초 기다림.
        그동안 창이 스스로 사라지면 None. 끝까지 모르는 창이면 화면 저장 후 중단."""
        for h, c, t, vis in self.wins():
            if vis and t == "질문":
                q = self.w32.window(handle=h)
                btns, snapped = [], False
                end = time.time() + 15
                while time.time() < end:
                    try:
                        if not q.is_visible():
                            return None
                        btns = sorted(x.window_text() for x in q.children())
                    except Exception:
                        return None          # 창이 닫힘
                    if "아니오(&N)" in btns:
                        time.sleep(0.5)
                        return q
                    if not snapped and time.time() > end - 13:
                        self.snap(q, "질문"); snapped = True
                    time.sleep(0.3)
                self.dump("모르는 질문창")
                raise RuntimeError(f"예상 못한 질문창 버튼: {btns} (logs 폴더의 snap 그림 확인)")
        return None

    def cleanup(self):
        """실패 후 정리. 정리 못 하면 False"""
        try:
            q = self.find_question()
            if q:
                self.answer_no_if_new_record(q)
        except Exception:
            pass
        try:
            self.handle_notice()
        except Exception:
            pass
        try:
            od = self.top("#32770", title_re=r"^열기$", timeout=0.5)
            if od:
                od.child_window(title_re="취소.*", class_name="Button").click(); time.sleep(0.8)
        except Exception:
            pass
        self.close_if("TfmCabinet"); self.close_if("TfmFindPa")
        try:
            return (self.find_question() is None and not self.top("TfmFindPa", timeout=0.5)
                    and not self.top("#32770", title_re=r"^열기$", timeout=0.3)
                    and not self.top("TfmCabinet", timeout=0.3))
        except Exception:
            return False

    def open_chart(self, chart_id, name, sort_by_chart=False):
        self.close_if("TfmCabinet"); self.close_if("TfmFindPa")
        try:
            self.title_before = self.main().window_text()
        except Exception:
            self.title_before = ""
        if not self.press("전체환자", None, "TfmFindPa"):
            self.dump("환자검색 안 뜸")
            try:
                import win32gui
                fg = win32gui.GetForegroundWindow()
                log(f"   맨 앞 창: {win32gui.GetClassName(fg)} {win32gui.GetWindowText(fg)[:40]!r}")
            except Exception:
                pass
            raise RuntimeError("환자검색 창이 안 뜸")
        time.sleep(1.0)
        dlg = self.top("TfmFindPa", timeout=5)
        if not dlg:
            raise RuntimeError("환자검색 창이 사라짐")
        if sort_by_chart:
            # 짧은 번호(891 등)는 8910~8919도 같이 검색되고 목록이 이름순이라 맨 위가 다른 환자.
            # '차트번호' 열 제목을 누르면 차트번호 오름차순 -> 찾는 번호가 맨 위로 옴
            import pywinauto.mouse as mouse
            g = dlg.child_window(class_name="TDBGrid").wrapper_object().rectangle()
            dlg.set_focus(); time.sleep(0.3)
            mouse.click(coords=(g.left + 30, g.top + 10)); time.sleep(1.5)
            log("   (짧은 차트번호 - 목록을 차트번호 순으로 정렬)")
        # 키보드 포커스와 무관하게 검색칸에 직접 메시지로 입력 (진료실 창으로 키가 새지 않게)
        import win32api, win32con
        ed = dlg.child_window(class_name="TEdit").wrapper_object()
        hwnd = ed.handle
        ed.set_edit_text("")
        for ch in chart_id:
            win32api.PostMessage(hwnd, win32con.WM_CHAR, ord(ch), 0)
            time.sleep(0.05)
        time.sleep(0.4)
        if ed.window_text() != chart_id:
            log(f"   검색칸 값 이상 {ed.window_text()!r} -> 다시 입력")
            ed.set_edit_text(chart_id); time.sleep(0.4)
        if ed.window_text() != chart_id:
            raise RuntimeError(f"검색칸 입력 실패: {ed.window_text()!r}")
        win32api.PostMessage(hwnd, win32con.WM_KEYDOWN, win32con.VK_RETURN, 0)
        win32api.PostMessage(hwnd, win32con.WM_CHAR, 13, 0)
        win32api.PostMessage(hwnd, win32con.WM_KEYUP, win32con.VK_RETURN, 0)
        time.sleep(1.5)
        # Enter가 가끔 안 먹어서(이전 환자 목록 그대로) 조회 버튼도 한 번 더 누름
        if self.top("TfmFindPa", timeout=0.5) and ed.window_text() == chart_id:
            try:
                dlg.child_window(title="조회(&Q)", class_name="TButton").click()
            except Exception:
                pass
        time.sleep(2.0)
        if self.top("TfmFindPa", timeout=0.5):
            dlg.child_window(title="선택(&A)", class_name="TButton").click()
        # 선택 후 뜨는 창 처리
        #  - '질문'(진료기록 새로 작성?) -> 항상 아니오 (메시지 글자는 읽을 수 없어서 제목+버튼으로 판단)
        #  - '사전점검 메시지 - 차트번호 : N, 이름 : X' -> 차트번호/이름 대조 후 닫기
        self.chart_checked = False
        end = time.time() + 10
        while time.time() < end:
            busy = False
            q = self.find_question()
            if q:
                busy = True
                self.answer_no_if_new_record(q)
            if self.handle_notice():
                busy = True
            if name is None:
                m = self.top("TF_MesgDisplay", title_re=r"차트번호\s*:\s*\d+", timeout=0.2)
                if m:
                    mt = re.search(r"차트번호\s*:\s*(\d+)\D.*이름\s*:\s*([가-힣A-Za-z]+)", m.window_text())
                    if mt:
                        self.mesg_info = (mt.group(1), mt.group(2))
            else:
                m = self.top("TF_MesgDisplay", title_re=rf"차트번호\s*:\s*{chart_id}\D.*이름\s*:\s*{re.escape(name)}", timeout=0.2)
            if m:
                busy = True
                self.chart_checked = name is not None
                log("   사전점검창 닫음" + (": 차트번호·이름 일치 확인" if name else ""))
                m.close(); time.sleep(0.5)
            if not busy and not self.top("TfmFindPa", timeout=0.2):
                break
            time.sleep(0.3)
        time.sleep(1.5)
        t = self.main().window_text()
        self.title_changed = (t != self.title_before)
        mm0 = re.match(r"^진료실-(.+?) \[", t)
        if self.title_changed and mm0 and not sort_by_chart:
            # 긴 번호(검색 결과 1명)로 화면이 바뀌었으면 그 번호의 환자 이름이 확실함 -> 기억
            if not hasattr(self, "seen"):
                self.seen = {}
            self.seen[str(int(chart_id))] = mm0.group(1)
        self.opened_once = True
        if name is None:
            mm = re.match(r"^진료실-(.+?) \[", t)
            self.clear_popups()
            return mm.group(1) if mm else None
        if not t.startswith(f"진료실-{name} "):
            mm = re.match(r"^진료실-(.+?) \[", t)
            e = NameMismatch(mm.group(1) if mm else t[:20], name)
            e.changed = self.title_changed          # 화면이 실제로 그 환자로 바뀌었는지
            raise e
        log(f"   차트 열림: {t[:20]}" + (" (차트번호도 확인됨)" if self.chart_checked else ""))
        self.clear_popups()

    def chart_name(self, cid, cache):
        """차트번호로 의사랑 환자 이름 조회 (차트만 열어보고 아무것도 안 바꿈). 확실하지 않으면 None"""
        cid = str(int(cid))
        if cid in cache:
            return cache[cid]
        if cid in getattr(self, "seen", {}):
            cache[cid] = self.seen[cid]; save_name_cache(cache)
            log(f"   [조회] 차트 {cid} = {cache[cid]} (방금 열어본 기록)")
            return cache[cid]
        if getattr(self, "lookup_bad", 0) >= 5 and not getattr(self, "lookup_ok", 0):
            return None                             # 조회가 계속 안 되면 시간 낭비 안 함
        if getattr(self, "lookup_ok", 0) + getattr(self, "lookup_bad", 0) >= LOOKUP_MAX:
            return None
        short = int(cid) * 10 <= MAX_CHART
        res = []
        for k in range(2 if short else 1):         # 짧은 번호는 정렬 뒤집힘 대비 두 번 보고 같을 때만 인정
            before = self.main().window_text()
            self.mesg_info = None
            try:
                n = self.open_chart(cid, None, sort_by_chart=short)
            except Exception as e:
                log(f"   [조회 실패] {cid}: {e}"); self.cleanup(); return None
            why = ""
            if n is None:
                why = "제목 못 읽음"
            elif self.mesg_info and self.mesg_info[0] != cid:
                why = f"사전점검창 번호 {self.mesg_info} 다름"; n = None
            elif self.mesg_info and self.mesg_info[0] == cid:
                pass                                # 사전점검창 차트번호 일치 = 확실
            elif k == 0 and not getattr(self, "title_changed", False):
                why = "화면이 안 바뀜(없는 번호이거나 이미 열려 있던 환자)"; n = None
            if why:
                log(f"   [조회 {cid}] {why} / 제목 {self.main().window_text()[:25]!r}")
            res.append(n)
            self.cleanup(); time.sleep(0.5)
        if None in res or len(set(res)) != 1:
            log(f"   [조회] 차트 {cid} -> 확인 불가 {res}")
            self.lookup_bad = getattr(self, "lookup_bad", 0) + 1
            return None
        self.lookup_ok = getattr(self, "lookup_ok", 0) + 1
        cache[cid] = res[0]; save_name_cache(cache)
        log(f"   [조회] 차트 {cid} = {res[0]}")
        return res[0]

    def open_cabinet(self, name, cat_path):
        self.press("Cabinet", None, "TfmCabinet")
        cab = self.top("TfmCabinet", title_re=rf"^{re.escape(name)}님의 File Cabinet$", timeout=5)
        if not cab:
            # 숨겨진 Cabinet 창이 남아 있으면 보이게
            import win32gui, win32con
            for h, c, t, vis in self.wins():
                if c == "TfmCabinet" and not vis:
                    log(f"   숨은 Cabinet 창 발견 {t!r} -> 표시")
                    win32gui.ShowWindow(h, win32con.SW_SHOW); time.sleep(1)
            cab = self.top("TfmCabinet", title_re=rf"^{re.escape(name)}님의 File Cabinet$", timeout=3)
        if not cab:
            self.dump("Cabinet 실패")
            raise RuntimeError(f"Cabinet 창 없음 또는 이름 불일치({name})")
        tree = cab.child_window(class_name="TTreeView").wrapper_object()
        item = tree.get_item(cat_path)
        item.ensure_visible(); item.select(); time.sleep(0.5)
        want = cat_path.lstrip("\\") + "\\"
        path_txt = [e.window_text() for e in cab.descendants(class_name="TEdit") if e.window_text().startswith("FileCabinet")]
        if want not in path_txt:
            item.click_input(); time.sleep(0.5)
            path_txt = [e.window_text() for e in cab.descendants(class_name="TEdit") if e.window_text().startswith("FileCabinet")]
            if want not in path_txt:
                raise RuntimeError(f"카테고리 선택 실패: {path_txt}")
        return cab

    def click_add(self, cab):
        lv = cab.child_window(class_name="TListView").wrapper_object().rectangle()
        x, y = lv.right - 87, lv.top - 12      # '파일 추가' 버튼 위치(실측)
        import pywinauto.mouse as mouse, win32gui, win32con
        od = self.top("#32770", title_re=r"^열기$", timeout=0.3)
        if od:
            return od
        self.clear_popups()
        try:
            cab.set_focus(); time.sleep(0.5)
        except Exception:
            pass
        # 버튼 위치가 다른 창에 가려져 있으면 Cabinet을 맨 앞으로
        for _ in range(3):
            hit = win32gui.GetAncestor(win32gui.WindowFromPoint((x, y)), win32con.GA_ROOT)
            if hit == cab.handle:
                break
            log(f"   버튼 위치를 다른 창이 가림({win32gui.GetClassName(hit)}) -> Cabinet 앞으로")
            try:
                win32gui.SetWindowPos(cab.handle, win32con.HWND_TOPMOST, 0, 0, 0, 0, win32con.SWP_NOMOVE | win32con.SWP_NOSIZE)
                win32gui.SetWindowPos(cab.handle, win32con.HWND_NOTOPMOST, 0, 0, 0, 0, win32con.SWP_NOMOVE | win32con.SWP_NOSIZE)
                cab.set_focus()
            except Exception:
                pass
            time.sleep(0.5)
        pts = [(x + dx, y + dy) for dy in (0, -4, 4) for dx in (0, -4, 4, -8, 8)]
        for px, py in pts:
            mouse.move(coords=(px - 30, py + 40)); time.sleep(0.2)   # 힌트 초기화용으로 한 번 벗어났다가
            mouse.move(coords=(px, py)); time.sleep(0.9)
            hint = [t for h, c, t, vis in self.wins() if c == "THintWindow" and vis]
            if "파일 추가" in hint:
                mouse.click(coords=(px, py))
                # 열기 창은 마지막 폴더(네트워크 드라이브)가 꺼져 있으면 늦게 뜸 -> 넉넉히 기다리고 다시 누르지 않음
                dlg = self.top("#32770", title_re=r"^열기$", timeout=40)
                if dlg:
                    return dlg
                raise RuntimeError("파일 추가를 눌렀는데 열기 창이 40초 안에 안 뜸")
        self.dump("파일추가 버튼")
        raise RuntimeError("'파일 추가' 버튼을 확인하지 못함")

    def fill_open(self, dlg, path, real):
        # 파일 이름 칸 = ComboBoxEx32(컨트롤ID 1148). 주소창 등 다른 콤보와 구분
        combos = dlg.descendants(class_name="ComboBoxEx32")
        cb = [c for c in combos if c.control_id() == 1148] or sorted(combos, key=lambda c: c.rectangle().top)[-1:]
        if not cb:
            raise RuntimeError("열기 창의 파일 이름 칸을 못 찾음")
        edit = [c for c in cb[0].descendants() if c.class_name() == "Edit"][0]
        edit.set_edit_text(path)
        if edit.window_text() != path:
            raise RuntimeError("파일 경로 입력 실패")
        if real:
            dlg.child_window(title_re="열기.*", class_name="Button").click()
            for _ in range(50):          # 최대 약 15초
                if not dlg.exists(timeout=0.1):
                    return
                time.sleep(0.3)
            # 대안: 파일 이름 칸에서 Enter
            import win32api, win32con
            log("   열기 버튼으로 안 닫힘 -> 파일 이름 칸에서 Enter 시도")
            edit.set_edit_text(path); time.sleep(0.3)
            win32api.PostMessage(edit.handle, win32con.WM_KEYDOWN, win32con.VK_RETURN, 0)
            win32api.PostMessage(edit.handle, win32con.WM_KEYUP, win32con.VK_RETURN, 0)
            for _ in range(30):
                if not dlg.exists(timeout=0.1):
                    log("   Enter로 열림")
                    return
                time.sleep(0.3)
            self.dump("열기창 안 닫힘")
            try:
                log(f"   파일 이름 칸 현재 값: {edit.window_text()!r}")
            except Exception:
                pass
            # 왜 안 닫혔는지 기록: 떠 있는 메시지창 글자(표준 창이면 읽힘) + 화면 저장
            for h, c, t, vis in self.wins():
                if vis and c in ("#32770", "TMessageForm") and h != dlg.handle:
                    w = self.w32.window(handle=h)
                    try:
                        texts = [x.window_text() for x in w.descendants() if x.window_text()]
                    except Exception:
                        texts = []
                    log(f"   떠 있는 창: [{c}] {t!r} 내용: {' / '.join(texts)[:200]}")
                    self.snap(w, "팝업")
            self.snap(dlg, "열기창")
            raise RuntimeError("열기 창이 안 닫힘 (logs 폴더 snap 그림·위 '떠 있는 창' 내용 확인)")
        else:
            time.sleep(1.5)
            dlg.child_window(title_re="취소.*", class_name="Button").click()

def verify_uploaded(item):
    want = item["file"].replace(".", "")
    now = dt.date.today()
    p = os.path.join(CABINET_SHARE, f"{now.year}", f"{now.month:02d}")
    for _ in range(20):
        for f in os.listdir(p):
            mm = re.match(r"^CABINET_\d{12}_(\d+)_(.*)$", f)
            if mm and mm.group(2) == want:
                return mm.group(1)
        time.sleep(0.5)
    return None

# ===== 3. 실행 =====
def status(since, until):
    """월별: 전체 / 업로드됨 / 남음 / 보류  (기준: 서버 Cabinet 폴더 실제 파일)"""
    items, hold = build_queue(since, until)
    idx = cabinet_index()
    rows = defaultdict(lambda: [0, 0, 0, 0])
    for it in items:
        ym = it["date"][:6]; r = rows[ym]; r[0] += 1
        charts = idx.get((it["kind"], it["ts"]))
        if charts and it["id"] in charts: r[1] += 1
        elif charts: r[3] += 1
        else: r[2] += 1
    for h in hold:
        t = RE_TS.search(h[1])
        if t:
            charts = idx.get((h[0], t.group(1) + t.group(2)))
            r = rows[t.group(1)[:6]]; r[0] += 1
            if charts: r[1] += 1
            else: r[3] += 1
    fn = os.path.join(LOG_DIR, f"status_{RUN_ID}.csv")
    with open(fn, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["월", "전체", "업로드됨", "남음(올릴것)", "보류/확인"])
        print(f"{'월':<8}{'전체':>6}{'업로드됨':>8}{'남음':>6}{'보류':>6}")
        for ym in sorted(rows):
            r = rows[ym]; w.writerow([ym, *r])
            mark = "  <- 완료" if r[2] == 0 else ""
            print(f"{ym:<8}{r[0]:>6}{r[1]:>8}{r[2]:>6}{r[3]:>6}{mark}")
    print(f"\n저장: {fn}")

def renamed(kind, f, new_id=None, new_name=None):
    """파일명에서 ID/이름만 바꾼 새 이름"""
    m = (RE_BL if kind == "bladder" else RE_UF).match(f)
    if not m:
        return f
    parts = []
    for g, v in (("name", new_name), ("id", new_id)):
        if v and m.group(g) is not None and m.group(g) != v:
            parts.append((m.start(g), m.end(g), v))
    for a, b, v in sorted(parts, reverse=True):
        f = f[:a] + v + f[b:]
    return f

def resolve_holds(ysr, hold, idx, real, ask, cache):
    """보류 파일을 의사랑 기준으로 해결: 후보 차트번호들을 의사랑에서 조회해 이름이 맞는 차트가 딱 하나면 그걸로."""
    new_items, still, wrong = [], [], []
    for h in hold:
        kind, f, name, hid, why = h
        fi = FILEINFO.get(f)
        if not fi or not name:
            still.append(h); continue
        nums = set(re.findall(r"\d+", why)) | ({hid} if hid else set())
        nums |= NAME_IDS.get(name, set())
        for _, g in near_ids(BL_DAY, fi["date"], name) + near_ids(UF_DAY, fi["date"], name):
            nums |= g
        cands = sorted({str(int(c)) for c in nums if 1 <= int(c) <= MAX_CHART}, key=int)
        if not cands:
            still.append(h); continue
        log(f"[보류 해결 시도] {f} : {why} / 후보 {cands}")
        names = {c: ysr.chart_name(c, cache) for c in cands}
        ok_names = {name} | ({fi["alt"]} if fi.get("alt") else set())
        match = [c for c in cands if names[c] in ok_names]
        if not match and all(names[c] for c in cands):
            # 오타 흔한 형태(±1, 앞뒤 숫자 바뀜, 숫자 하나 더/덜 입력)도 의사랑에서 확인 - 이름이 정확히 같을 때만 인정
            var = set()
            for c in cands:
                n = int(c); var |= {str(n - 1), str(n + 1)}
                for k in range(len(c) - 1):
                    var.add(c[:k] + c[k + 1] + c[k] + c[k + 2:])
                for k in range(len(c)):
                    var.add(c[:k] + c[k + 1:])
            var = sorted({str(int(v)) for v in var if v and v.isdigit() and len(v) >= 4 and 10 <= int(v) <= MAX_CHART} - set(cands), key=int)
            if var:
                log(f"   후보 이름 불일치 - 오타 변형 {len(var)}개 추가 조회")
                for v in var:
                    names[v] = ysr.chart_name(v, cache)
                    if names[v] in ok_names:
                        break
                cands += [v for v in var if v in names]
                match = [c for c in cands if names[c] in ok_names]
        others = {str(int(c)) for c in ALREADY.get(f, set())}
        info = ", ".join(f"{c}={names[c] or '?'}" for c in cands)
        cid = None
        if others:
            om = [c for c in match if c in others]
            if len(om) == 1:                           # 이미 맞는 차트에 올라가 있음 -> 파일 ID만 정정
                if kind == "bladder" and real and hid != om[0]:
                    nf = renamed(kind, f, om[0])
                    os.rename(fi["path"], os.path.join(os.path.dirname(fi["path"]), nf))
                    log(f"   [해결] 이미 맞는 차트 {om[0]}({names[om[0]]})에 있음 - 파일 ID 정정 {f} -> {nf}")
                else:
                    log(f"   [해결] 이미 맞는 차트 {om[0]}({names[om[0]]})에 있음")
                continue
            rest = [c for c in match if c not in others]
            if len(rest) == 1:
                cid = rest[0]
                for o in sorted(others):
                    wrong.append((f, o, names.get(o) or ysr.chart_name(o, cache) or "?", cid, names[cid]))
        elif len(match) == 1:
            cid = match[0]
        elif not match:
            # 이름 한 글자 오타(3글자 이상 이름만): 번호가 맞거나 한 자리 오타인 차트의 이름이 한 글자 차이면 그 차트로
            sim = sorted({c for c in names if names.get(c) and len(name) >= 3
                          and similar_name(names[c], name)}, key=lambda c: c != hid)
            if len(sim) == 1 or (len(sim) > 1 and sim[0] == hid):
                cid = sim[0]
                log(f"   [이름 오타로 판단] 파일 '{name}' -> 의사랑 차트 {cid} '{names[cid]}'")
        if not cid:
            still.append((kind, f, name, hid, f"{why} / 의사랑 조회: {info}")); continue
        real_name = names[cid]
        charts = idx.get((kind, fi["ts"]), set())
        nf, path = f, fi["path"]
        if real:
            nf = renamed(kind, f, cid if kind == "bladder" else None, real_name)
            if nf != f:
                path = os.path.join(os.path.dirname(fi["path"]), nf)
                os.rename(fi["path"], path)
                log(f"   [파일명 정정] {f} -> {nf}")
        if cid in charts:
            log(f"   [해결] 이미 차트 {cid}({real_name})에 올라가 있음"); continue
        log(f"   [해결] -> 차트 {cid}({real_name}) 에 올림")
        new_items.append({"kind": kind, "file": nf, "path": path, "name": real_name, "id": cid,
                          "date": fi["date"], "ts": fi["ts"]})
    return new_items, still, wrong

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default=None, help="YYYYMMDD (기본: 오늘)")
    ap.add_argument("--days", type=int, default=None, help="최근 N일 (--since 대신)")
    ap.add_argument("--until", default=dt.date.today().strftime("%Y%m%d"))
    ap.add_argument("--real", action="store_true", help="실제 업로드")
    ap.add_argument("--list", action="store_true", help="목록만")
    ap.add_argument("--organize", action="store_true", help="끝나고 지난달 파일을 월 폴더로 정리")
    ap.add_argument("--stop-at", default=None, help="HH:MM 이 지나면 새 환자 시작 안 함")
    ap.add_argument("--status", action="store_true", help="월별 진행 현황만 출력")
    ap.add_argument("--ask", action="store_true", help="이름 한 글자 차이 등은 화면에서 물어봄(메뉴에서 실행할 때)")
    a = ap.parse_args()
    if a.days is not None:
        a.since = (dt.date.today() - dt.timedelta(days=a.days)).strftime("%Y%m%d")
    a.since = a.since or dt.date.today().strftime("%Y%m%d")

    sync_uroflow()
    apply_id_fixes()
    if not os.path.isdir(CABINET_SHARE):
        log(f"[중단] 서버 Cabinet 폴더({CABINET_SHARE})에 접근 불가. 서버(192.168.0.100)가 켜져 있는지 확인하고, "
            f"처음이거나 재부팅 후 계속 이러면 8_서버접속등록.bat 을 한 번 실행하세요.")
        return 2
    if a.status:
        status(a.since, a.until); return
    log(f"=== 시작 {'실제' if a.real else '시험'}모드 / 기간 {a.since}~{a.until} ===")
    items, hold = build_queue(a.since, a.until, fix_names=a.real)
    idx = cabinet_index()
    todo = []
    for it in items:
        charts = idx.get((it["kind"], it["ts"]))
        if charts:
            if it["id"] not in charts:
                ALREADY[it["file"]] = set(charts)
                hold.append((it["kind"], it["file"], it["name"], it["id"], f"이미 다른 차트({sorted(charts)})에 올라가 있음 - 확인 필요"))
            continue
        todo.append(it)

    # 이미 같은 차트에 올라간 파일은 보류 목록에서도 뺌
    def uploaded_ok(h):
        t = RE_TS.search(h[1])
        if not t or "이미 다른 차트" in h[4]:
            return False
        charts = idx.get((h[0], t.group(1) + t.group(2)))
        return bool(charts) and (not h[3] or h[3] in charts)
    hold = [h for h in hold if not uploaded_ok(h)]

    rep = os.path.join(LOG_DIR, f"report_{RUN_ID}.csv")
    with open(rep, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["상태", "종류", "파일", "이름", "ID", "사유"])
        for it in todo: w.writerow(["대기", it["kind"], it["file"], it["name"], it["id"], ""])
        for h in hold: w.writerow(["보류", *h])
    log(f"올릴 파일 {len(todo)}개, 보류 {len(hold)}개 -> {rep}")
    for h in hold:
        log(f"  [보류] {h[1]} : {h[4]}")

    def finish():
        if a.organize:
            organize(BLADDER_DIR, a.real); organize(UROFLOW_DIR, a.real)
    if a.list or (not todo and not hold):
        finish(); return

    try:
        ysr = Ysr()
    except Exception as e:
        log(f"[중단] 의사랑 진료실이 안 떠 있음: {e}"); finish(); return
    global MAX_CHART
    ids_sorted = sorted(int(i["id"]) for i in items if int(i["id"]) <= CHART_LIMIT)
    if ids_sorted:   # 오타 몇 개(예: 91618)에 끌려가지 않게 상위 1%는 무시
        MAX_CHART = max(MAX_CHART, ids_sorted[int(len(ids_sorted) * 0.99) - 1 if len(ids_sorted) > 100 else -1])
    cache = load_name_cache()
    wrong = []
    if hold:
        log(f"=== 보류 {len(hold)}개 의사랑 기준으로 해결 시도 ===")
        try:
            got, hold, wrong = resolve_holds(ysr, hold, idx, a.real, a.ask, cache)
        except Exception as e:
            log(f"[보류 해결 중 오류] {e}\n{traceback.format_exc()}"); ysr.cleanup(); got = []
        have = {(i["kind"], i["ts"]) for i in todo}
        todo += [i for i in got if (i["kind"], i["ts"]) not in have]
        log(f"보류 해결로 추가 {len(got)}개, 남은 보류 {len(hold)}개")
    st = {"ok": 0, "fail": 0, "stop": False}
    mism = []
    def run(todo):
        groups = defaultdict(list)
        for it in sorted(todo, key=lambda x: x["ts"]):          # 오래된 검사부터
            groups[(it["id"], it["name"])].append(it)
        streak = 0
        for (cid, name), its in groups.items():
            if streak >= 5:
                log("[중단] 5명 연속 실패 - 의사랑 화면이 꼬인 것 같습니다. 화면 정리 후 다시 실행하세요."); st["stop"] = True; break
            if a.stop_at and dt.datetime.now().strftime("%H:%M") >= a.stop_at:
                log(f"[시간 종료] {a.stop_at} 지남 - 남은 환자는 다음 실행 때"); st["stop"] = True; break
            log(f"-- {name} ({cid}) 파일 {len(its)}개")
            try:
                short = int(cid) * 10 <= MAX_CHART      # 이 번호로 시작하는 더 긴 차트번호가 존재할 수 있음
                first_opened = None
                try:
                    ysr.open_chart(cid, name, sort_by_chart=short)
                except RuntimeError as e:
                    if isinstance(e, NameMismatch) or "환자검색 창이 안 뜸" in str(e):
                        first_opened = getattr(e, "opened", None)
                        log("   다른 환자가 열림 - 한 번 더 시도" + (" (정렬 뒤집기)" if short else ""))
                        ysr.cleanup(); ysr.wait_responsive(); time.sleep(1.0)
                        try:
                            ysr.open_chart(cid, name, sort_by_chart=short)
                        except NameMismatch as e2:
                            # 두 번 다 같은 환자가 열리고 이름이 한 글자 차이면 = 파일명 오타일 가능성 -> 원장님께 물어봄
                            if e2.opened == first_opened and len(name) >= 3 and similar_name(e2.opened, name):
                                log(f"   [이름 오타로 판단] 차트 {cid} 의사랑 '{e2.opened}' / 파일 '{name}' -> 의사랑 이름으로 고쳐서 올림")
                                if True:
                                    for i in its:
                                        newf = i["file"].replace(name, e2.opened, 1)
                                        newp = os.path.join(os.path.dirname(i["path"]), newf)
                                        os.rename(i["path"], newp)
                                        log(f"   [이름 수정] {i['file']} -> {newf}")
                                        i["file"], i["path"], i["name"] = newf, newp, e2.opened
                                    name = e2.opened
                                else:
                                    raise
                            else:
                                raise
                    else:
                        raise
                for kind in ("bladder", "uroflow"):
                    ks = [i for i in its if i["kind"] == kind]
                    if not ks:
                        continue
                    cab = ysr.open_cabinet(name, CAT_PATH[kind])
                    for it in ks:
                        dlg = ysr.click_add(cab)
                        ysr.fill_open(dlg, it["path"], a.real)
                        if a.real:
                            got = verify_uploaded(it)
                            if got == cid:
                                log(f"   [완료] {it['file']} -> 차트 {got}"); st["ok"] += 1; streak = 0
                            elif got:
                                log(f"   [!!경고] {it['file']} 가 차트 {got} 에 올라감 (기대 {cid}) - 즉시 확인 필요")
                                st["fail"] += 1; raise RuntimeError("차트번호 불일치로 중단")
                            else:
                                log(f"   [?] {it['file']} 업로드 확인 안 됨"); st["fail"] += 1
                        else:
                            log(f"   [시험] {it['file']} 경로 입력까지 성공 (취소함)"); st["ok"] += 1
                    ysr.close_if("TfmCabinet")
            except Exception as e:
                st["fail"] += 1
                if not isinstance(e, NameMismatch):
                    streak += 1
                if isinstance(e, NameMismatch) and not int(cid) * 10 <= MAX_CHART:
                    mism.append((cid, e.opened, its, getattr(e, "changed", False)))
                log(f"   [실패] {e}")
                log(traceback.format_exc())
                if not ysr.cleanup():
                    log("   [중단] 의사랑에 창이 남아 정리하지 못했습니다. 화면을 확인하세요.")
                    st["stop"] = True; break
                if "차트번호 불일치" in str(e):
                    log("   [중단] 불일치 발생 - 안전을 위해 전체 중단")
                    st["stop"] = True; break
    run(todo)
    # 업로드 중 '차트 이름 다름'으로 실패한 파일도 의사랑 기준으로 다시 시도
    if mism and not st["stop"]:
        mh = []
        for cid, opened, its, changed in mism:
            if opened and changed and not int(cid) * 10 <= MAX_CHART:
                cache.setdefault(str(int(cid)), opened)
            for i in its:
                FILEINFO.setdefault(i["file"], {"kind": i["kind"], "path": i["path"], "date": i["date"], "ts": i["ts"], "alt": None})
                mh.append((i["kind"], i["file"], i["name"], cid, f"차트 {cid} 의사랑 이름 '{opened}' 과 다름"))
        log(f"=== 이름 다름 실패 {len(mh)}개 의사랑 기준으로 다시 시도 ===")
        got, still2, w2 = resolve_holds(ysr, mh, idx, a.real, a.ask, cache)
        hold += still2; wrong += w2
        mism.clear()
        if got:
            run(got)
    if wrong:
        wp = os.path.join(LOG_DIR, f"잘못올라간파일_{RUN_ID}.csv")
        with open(wp, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh); w.writerow(["파일", "잘못 올라간 차트", "그 차트 이름", "맞는 차트", "맞는 이름"]); w.writerows(wrong)
        log(f"[!! 직접 삭제 필요] 다른 환자 Cabinet에 잘못 올라가 있던 파일 {len(wrong)}개 (맞는 차트엔 이번에 올림) -> {wp}")
        for r in wrong:
            log(f"   {r[0]} : 차트 {r[1]}({r[2]}) Cabinet에서 삭제하세요")
    if hold:
        hp = os.path.join(LOG_DIR, f"남은보류_{RUN_ID}.csv")
        with open(hp, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh); w.writerow(["종류", "파일", "이름", "ID", "사유"]); w.writerows(hold)
        log(f"남은 보류 {len(hold)}개 -> {hp}")
        for h in hold:
            log(f"  [보류] {h[1]} : {h[4]}")
    ok, fail = st["ok"], st["fail"]
    finish()
    log(f"=== 끝: 성공 {ok}, 실패 {fail}, 보류 {len(hold)} / 로그 {LOG_PATH} ===")

if __name__ == "__main__":
    try:
        rc = main()
    except SystemExit:
        raise
    except Exception:
        log("[오류로 중단]\n" + traceback.format_exc())
        rc = 1
    sys.exit(rc or 0)
