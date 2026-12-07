# -*- coding: utf-8 -*-
"""
의사랑 Cabinet 업로드 메뉴 - 방향키로 월 고르고 Enter
  ↑↓ 이동   Enter 선택   R 새로고침   Q 종료
"""
import os, sys, subprocess, msvcrt, datetime as dt
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)
os.system("")                       # 콘솔 색상(VT) 켜기
import cabinet_upload as cu

PY = sys.executable
SCRIPT = os.path.join(HERE, "cabinet_upload.py")
FIRST = "20240401"
INV, RST, DIM, GRN, YEL = "\x1b[7m", "\x1b[0m", "\x1b[2m", "\x1b[32m", "\x1b[33m"

def month_rows():
    today = dt.date.today().strftime("%Y%m%d")
    cu.sync_uroflow()
    items, hold = cu.build_queue(FIRST, today)
    idx = cu.cabinet_index()
    rows = defaultdict(lambda: [0, 0, 0, 0])   # 전체, 업로드됨, 남음, 보류
    for it in items:
        r = rows[it["date"][:6]]; r[0] += 1
        ch = idx.get((it["kind"], it["ts"]))
        if ch and it["id"] in ch: r[1] += 1
        elif ch: r[3] += 1
        else: r[2] += 1
    for h in hold:
        t = cu.RE_TS.search(h[1])
        if t:
            r = rows[t.group(1)[:6]]; r[0] += 1
            if idx.get((h[0], t.group(1) + t.group(2))): r[1] += 1
            else: r[3] += 1
    return [(ym, *rows[ym]) for ym in sorted(rows, reverse=True)]

def getkey():
    k = msvcrt.getwch()
    if k in ("\x00", "\xe0"):
        k2 = msvcrt.getwch()
        return {"H": "up", "P": "down", "I": "pgup", "Q": "pgdn"}.get(k2, "")
    if k == "\r": return "enter"
    return k.lower()

def run(args):
    print(f"\n{DIM}> {' '.join(args)}{RST}\n")
    subprocess.call([PY, SCRIPT] + args)

def ask(msg):
    print(msg, end="", flush=True)
    return input().strip().lower()

def month_action(ym, total, done, left, held):
    os.system("cls")
    print(f"=== {ym[:4]}년 {ym[4:]}월 : 전체 {total} / 업로드됨 {done} / 남음 {left} / 보류 {held} ===\n")
    s, e = ym + "01", ym + "31"
    run(["--list", "--since", s, "--until", e])
    if left == 0:
        input("\n이 달은 올릴 게 없습니다. Enter = 메뉴로"); return
    a = ask(f"\n{YEL}Y{RST}=실제 업로드   T=시험(올리지 않고 끝까지 연습)   그 외=취소 : ")
    if a in ("y", "t"):
        print("\n의사랑 진료실 화면만 띄워두고, 실행 중에는 마우스/키보드를 건드리지 마세요.")
        run((["--real"] if a == "y" else []) + ["--since", s, "--until", e, "--ask"])
        input("\n끝났습니다. Enter = 메뉴로 (현황 새로 계산)")

def extra_action(key):
    os.system("cls")
    if key == "all":
        if ask("남은 파일 전부 실제 업로드 + 월폴더 정리. 중간에 창 닫아도 다음에 이어서 함. Y=진행 : ") == "y":
            print("\n의사랑 진료실 화면만 띄워두세요. 5명 연속 실패하면 스스로 멈춥니다.\n이름 오타 질문은 90초 안에 답 없으면 건너뜁니다(퇴근 후에도 안전).")
            run(["--real", "--since", FIRST, "--organize", "--ask"])
    elif key == "recent":
        if ask("최근 14일 파일 실제 업로드 + 월폴더 정리. Y=진행 : ") == "y":
            run(["--real", "--days", "14", "--organize", "--ask"])
    elif key == "fix":
        subprocess.call([PY, os.path.join(HERE, "fix_names.py")])
        if ask("\n위 [수정] 목록대로 이름 바꿀까요? Y=진행 : ") == "y":
            subprocess.call([PY, os.path.join(HERE, "fix_names.py"), "--apply"])
    elif key == "logs":
        os.startfile(os.path.join(HERE, "logs"))
        return
    input("\nEnter = 메뉴로")

EXTRAS = [("all", "남은 것 전부 업로드 (2024-04~오늘, 오래된 것부터 / 퇴근할 때 켜두기)"),
          ("recent", "최근 14일 바로 업로드 (매일 자동실행과 같은 작업)"),
          ("fix", "과거 파일명 정리"),
          ("logs", "로그 폴더 열기")]

def main():
    if not cu_admin():
        print("[!] 관리자 권한이 아닙니다. 0_메뉴.bat 로 실행하세요."); input(); return
    if not os.path.isdir(cu.CABINET_SHARE):
        print(f"[!] 서버 Cabinet 폴더({cu.CABINET_SHARE})에 접근할 수 없습니다.")
        print("    1) 서버 PC(192.168.0.100)가 켜져 있는지 확인")
        print("    2) 켜져 있는데도 이러면 8_서버접속등록.bat 을 한 번 실행 (cabread 비밀번호 입력)")
        input("\nEnter = 닫기"); return
    rows, sel, top = None, 0, 0
    while True:
        if rows is None:
            os.system("cls"); print("현황 계산 중... (서버 Cabinet 대조)")
            rows = month_rows()
        entries = [("x", k, t) for k, t in EXTRAS] + [("m",) + r for r in rows]
        sel = max(0, min(sel, len(entries) - 1))
        h = max(5, os.get_terminal_size().lines - 8)
        top = min(max(top, sel - h + 1), sel)
        os.system("cls")
        print("의사랑 Cabinet 업로드   ↑↓ 이동  Enter 선택  R 새로고침  Q 종료\n")
        print(f"   {'월':<9}{'전체':>6}{'업로드됨':>9}{'남음':>6}{'보류':>6}")
        for i in range(top, min(len(entries), top + h)):
            e = entries[i]
            if e[0] == "x":
                line = f"  [{e[2]}]"
            else:
                ym, tot, dn, lf, hd = e[1:]
                mark = f"{GRN}완료{RST}" if lf == 0 else f"{YEL}{lf}개 남음{RST}"
                line = f"   {ym[:4]}-{ym[4:]}  {tot:>5}{dn:>9}{lf:>6}{hd:>6}   {mark}"
            print((INV + line + RST) if i == sel else line)
        k = getkey()
        if k == "up": sel -= 1
        elif k == "down": sel += 1
        elif k == "pgup": sel -= h
        elif k == "pgdn": sel += h
        elif k == "q": return
        elif k == "r": rows = None
        elif k == "enter":
            e = entries[sel]
            if e[0] == "x":
                extra_action(e[1])
            else:
                month_action(*e[1:])
            if e[0] == "m" or e[1] in ("all", "recent", "fix"):
                rows = None

def cu_admin():
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False

if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback; traceback.print_exc()
        input("\n오류가 났습니다. 이 화면을 캡처해서 Claude에게 보내주세요. Enter = 닫기")
