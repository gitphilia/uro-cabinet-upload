# -*- coding: utf-8 -*-
"""
방광스캔 / 우로플로우 과거 파일명 일괄 정리 (확실한 것만)
  python fix_names.py           -> 바꿀 목록만 만들기 (logs\fix_plan_*.csv)
  python fix_names.py --apply   -> 실제로 이름 바꾸기 (같은 이름 있으면 건너뜀)

자동으로 고치는 것 (뜻이 바뀌지 않는 것만)
  B1  ID_이름_일시            -> 이름_ID_일시            예) 1234_홍길동_20240415-113602
  B2  ID_post_이름_일시       -> 이름_post_ID_일시       예) 1234_post_홍길동_...
  B3  공백 제거               예) 홍길동_post_ 1234_... / 김철수_post _5678_...
  B4  psot -> post, Pre/PRE -> pre
  B5  ID 빠진 pre/post        같은 날 같은 이름의 다른 파일에 ID가 딱 1개일 때만 그 ID 삽입
  U1  우로플로우 이름 앞뒤 공백·점 제거  예) 20260814_163559_ 홍길동
고치지 않고 '확인 필요'로만 남기는 것
  이름 오타, 같은 날 같은 이름에 ID 여러개, 이름 없는 파일, 테스트 파일 등
"""
import csv, datetime as dt, os, re, sys
from collections import defaultdict

BLADDER_DIR = r"D:\환자차트\Bladder Scan"
UROFLOW_DIR = r"D:\환자차트\Ufoflowmetry"   # Z:에서 복사해 온 로컬 폴더 (Z:는 건드리지 않음)
HERE = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(HERE, "logs"); os.makedirs(LOG_DIR, exist_ok=True)
STAMP = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
APPLY = "--apply" in sys.argv

RE_OK_BL = re.compile(r"^(?P<name>[가-힣A-Za-z]+)_(?:(?P<pp>pre|post)\d?_)?(?P<id>\d{1,6})_(?P<d>\d{8})-(?P<t>\d{6})\.jpg$")
RE_OK_UF = re.compile(r"^\d{8}_\d{6}_[가-힣A-Za-z]+_?\d{0,6}\.jpg$")
H = r"[가-힣A-Za-z]+"

def jpgs(base):
    out = []
    def add(d):
        try:
            for f in os.listdir(d):
                if f.lower().endswith(".jpg") and os.path.isfile(os.path.join(d, f)):
                    out.append((d, f))
        except Exception:
            pass
    add(base)
    for y in os.listdir(base):
        yp = os.path.join(base, y)
        if re.fullmatch(r"20\d\d", y) and os.path.isdir(yp):
            for m in os.listdir(yp):
                if re.fullmatch(r"\d{6}", m):
                    add(os.path.join(yp, m))
    return out

def norm_bl(f):
    """확실한 규칙으로 고친 이름, 못 고치면 None"""
    g = f
    g = re.sub(r"\s*_\s*", "_", g)                     # B3 밑줄 주변 공백
    g = re.sub(r"\s+", "", g)                           # B3 이름 안 공백
    g = re.sub(r"_(psot|Psot|PSOT)(\d?)_", r"_post\2_", g)   # B4
    g = re.sub(r"_(Pre|PRE)(\d?)_", r"_pre\2_", g)
    g = re.sub(r"_(Post|POST)(\d?)_", r"_post\2_", g)
    m = re.match(rf"^(\d{{1,6}})_({H})_(\d{{8}}-\d{{6}})\.jpg$", g)          # B1
    if m:
        g = f"{m[2]}_{m[1]}_{m[3]}.jpg"
    m = re.match(rf"^(\d{{1,6}})_(pre|post)(\d?)_({H})_(\d{{8}}-\d{{6}})\.jpg$", g)   # B2
    if m:
        g = f"{m[4]}_{m[2]}{m[3]}_{m[1]}_{m[5]}.jpg"
    return g if RE_OK_BL.match(g) else None

def main():
    plan, review = [], []
    files = jpgs(BLADDER_DIR)
    fixed = {}
    for d, f in files:
        if RE_OK_BL.match(f):
            continue
        g = norm_bl(f)
        if g:
            fixed[(d, f)] = g
    # 같은 날 이름->ID 표 (정상 + 1차 수정 반영)
    ids = defaultdict(set)
    for d, f in files:
        n = fixed.get((d, f), f)
        m = RE_OK_BL.match(n)
        if m:
            ids[(m["d"], m["name"])].add(m["id"])
    for d, f in files:
        if RE_OK_BL.match(f):
            continue
        if (d, f) in fixed:
            plan.append(("방광스캔", d, f, fixed[(d, f)], "형식 정리")); continue
        g = re.sub(r"\s+", "", f)
        g = re.sub(r"_(psot|Psot|Post|POST)(\d?)_", r"_post\2_", g)
        g = re.sub(r"_(Pre|PRE)(\d?)_", r"_pre\2_", g)
        m = re.match(rf"^({H})_(pre|post)(\d?)_(\d{{8}})-(\d{{6}})\.jpg$", g)   # B5
        if m and len(ids.get((m[4], m[1]), ())) == 1:
            cid = next(iter(ids[(m[4], m[1])]))
            plan.append(("방광스캔", d, f, f"{m[1]}_{m[2]}{m[3]}_{cid}_{m[4]}-{m[5]}.jpg", f"ID 누락 -> 같은 날 {m[1]} 파일의 ID {cid}"))
            continue
        review.append(("방광스캔", d, f, "", "자동 수정 불가 - 직접 확인"))

    for d, f in jpgs(UROFLOW_DIR):
        if RE_OK_UF.match(f):
            continue
        m = re.match(r"^(\d{8}_\d{6})_[\s.]*([가-힣A-Za-z]+)[\s.]*\.jpg$", f)   # U1
        if m:
            g = f"{m[1]}_{m[2]}.jpg"
            if f.lower() != g.lower() and os.path.exists(os.path.join(d, g)):
                review.append(("우로플로우", d, f, g, "같은 일시·이름 파일이 이미 있음(중복으로 보임)"))
            else:
                plan.append(("우로플로우", d, f, g, "이름 앞뒤 공백/점 제거"))
            continue
        review.append(("우로플로우", d, f, "", "이름 없음/형식 이상 - 직접 확인"))

    # 같은 폴더에 같은 새 이름 2개 이상이면 둘 다 보류
    cnt = defaultdict(int)
    for k, d, f, g, why in plan:
        cnt[(d, g)] += 1
    final = []
    for p in plan:
        same_file = p[2].lower() == p[3].lower()      # 대소문자만 다름 (Pre->pre) - Windows에선 같은 파일로 보임
        if cnt[(p[1], p[3])] > 1 or (not same_file and os.path.exists(os.path.join(p[1], p[3]))):
            review.append((p[0], p[1], p[2], p[3], "바꿀 이름이 이미 있거나 겹침"))
        else:
            final.append(p)

    fn = os.path.join(LOG_DIR, f"fix_plan_{STAMP}.csv")
    with open(fn, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh); w.writerow(["구분", "종류", "폴더", "현재 이름", "새 이름", "사유"])
        for p in final: w.writerow(["수정", *p])
        for r in review: w.writerow(["확인필요", *r])
    print(f"자동 수정 {len(final)}개, 직접 확인 {len(review)}개 -> {fn}")
    for k, d, f, g, why in final:
        print(f"  [수정] {os.path.basename(d)}\\{f}  ->  {g}   ({why})")
    print()
    for k, d, f, g, why in review:
        print(f"  [확인] {os.path.basename(d)}\\{f}   ({why})")
    if APPLY:
        n = 0
        for k, d, f, g, why in final:
            try:
                os.rename(os.path.join(d, f), os.path.join(d, g)); n += 1
            except Exception as e:
                print(f"  [실패] {f}: {e}")
        print(f"\n이름 변경 완료 {n}개")

if __name__ == "__main__":
    main()
