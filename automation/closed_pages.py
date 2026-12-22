# -*- coding: utf-8 -*-
r"""**폐쇄된 챕터의 imweb 페이지**를 골라 준다 — 신규 챕터 페이지로 바꿔 쓰기 위해.

    python closed_pages.py            # 지금 쓸 수 있는 후보와, 빠진 페이지의 사유

왜 생겼나
    2026-12-22 대구2 라이온즈. imweb 이 페이지 복제 호출을 새것으로 바꾸면서
    「최상위 메뉴와 하위 메뉴는 최대 100개」 한도를 걸었다(하단 최상위가 이미 138개).
    새 페이지를 더 만들 수 없으니, 사용자 지시대로 **폐쇄된 챕터의 페이지를
    신생 챕터 페이지로 바꿔 쓴다.** 그날은 사람이 골랐고, 이 파일이 그 고르기를 한다.

무엇을 보고 고르나 (전부 만족해야 후보)
    1. imweb 하단 최상위의 번호 붙은 챕터 페이지 (`37 파라다이스(폐쇄)`)
    2. 최신 `Chapter Master Origin` 의 `ALL 챕터` 에서 한글명이 **정확히 1행**과 맞고
       그 행의 상태가 `폐쇄` (정지됨은 다시 열릴 수 있어 뺀다)
    3. 재런칭 흔적이 없다 (재런칭일 없음 · 이름/비고에 `재런칭` 없음)
    4. 모 시트 RPS 탭에 그 챕터 멤버가 없다 (마스터는 월 1회라 뒤처질 수 있다)
    5. 어느 지역 페이지의 카드도 이 페이지를 가리키지 않는다
    폐쇄일이 오래된 것부터 쓴다.

⚠ 애매하면 후보에서 뺀다. 살아 있는 챕터의 페이지를 덮으면 되돌리기가 번거롭다
  (바꾸기 전 원본은 pipeline 이 `snapshots\imweb_page_before_reuse_*.json` 로 남긴다).
"""
from __future__ import annotations

import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

#: 월간 트래픽 라이트 작업 폴더들이 있는 곳 (`<연도>\<YYYY_MM월 …>\…Chapter Master Origin….xlsx`)
MASTER_ROOT = Path(r"C:\BNI\connect_tl_report")

#: 마스터가 이보다 오래됐으면 믿지 않는다(월 1회 갱신 — 두 달 넘게 묵었으면 뭔가 멈춘 것).
MASTER_MAX_AGE_DAYS = 75

ST_CLOSED = "폐쇄"


def _norm(s) -> str:
    return re.sub(r"[\s\-_.]", "", str(s or "")).casefold()


def page_kor(name: str) -> str:
    """`37 파라다이스(폐쇄)` → `파라다이스`. 번호와 괄호 꼬리표를 뗀다."""
    s = re.sub(r"^\d+\s+", "", str(name or ""))
    return re.sub(r"\s*\(.*?\)\s*", "", s).strip()


def latest_master(root: Path = MASTER_ROOT) -> Path | None:
    """가장 최근 달의 `Chapter Master Origin` 파일. 백업·임시 파일은 건너뛴다."""
    best: tuple[tuple[int, int, float], Path] | None = None
    for f in root.glob("20*/*/*Chapter Master Origin*.xlsx"):
        if "백업" in f.name or f.name.startswith("~$"):
            continue
        m = re.match(r"(\d{4})_(\d{1,2})월", f.name)
        if not m:
            continue
        key = (int(m.group(1)), int(m.group(2)), f.stat().st_mtime)
        if best is None or key > best[0]:
            best = (key, f)
    return best[1] if best else None


def master_rows(path: Path) -> list[dict]:
    """`ALL 챕터` 시트 → 행 목록. 열은 머리글 이름으로 찾는다(순서가 바뀌어도 되게)."""
    import openpyxl
    ws = openpyxl.load_workbook(path, read_only=True, data_only=True)["ALL 챕터"]
    it = ws.iter_rows(values_only=True)
    head = [re.sub(r"\s+", " ", str(h or "")).strip() for h in next(it)]

    def col(*keys: str) -> int:
        for i, h in enumerate(head):
            if any(k in h for k in keys):
                return i
        raise RuntimeError(f"`ALL 챕터` 에 {keys} 열이 없다: {head}")

    c_eng, c_kor, c_st = col("챕터명(Eng)"), col("챕터명(Kor)"), col("상태")
    c_closed, c_re, c_note = col("Closed"), col("Re-Launched"), col("비고")
    out = []
    for r in it:
        if not r or not r[c_eng]:
            continue
        out.append({"eng": str(r[c_eng]).strip(), "kor": str(r[c_kor] or "").strip(),
                    "status": str(r[c_st] or "").strip(),
                    "closed": r[c_closed], "relaunched": r[c_re],
                    "note": str(r[c_note] or "").strip()})
    return out


def judge(page_name: str, rows: list[dict], live_chapters: set[str],
          linked: bool) -> tuple[dict | None, str]:
    """페이지 하나를 판정한다 → (마스터 행 | None, 빠진 사유).  순수 함수(시험용)."""
    kor = page_kor(page_name)
    hits = [r for r in rows if _norm(r["kor"]) == _norm(kor)]
    if not hits:
        return None, "마스터에 같은 한글명이 없다"
    if len(hits) > 1:
        return None, f"마스터에 같은 이름이 {len(hits)}행 — 어느 챕터인지 확정 못 함"
    r = hits[0]
    if r["status"] != ST_CLOSED:
        return None, f"상태 {r['status'] or '(빈값)'}"
    if r["relaunched"] or "재런칭" in r["eng"] or "재런칭" in r["note"]:
        return None, "재런칭 흔적이 있다"
    if _norm(r["eng"]) in live_chapters:
        return None, "모 시트에 이 챕터 멤버가 있다"
    if linked:
        return None, "지역 페이지 카드가 이 페이지를 가리킨다"
    return r, ""


def _mother_chapters() -> set[str]:
    """모 시트 RPS 탭에 실제로 멤버가 있는 챕터(영문) 전부."""
    from google_auth import sa_services
    from pipeline import MASTER_ID
    _, sheets = sa_services()
    v = sheets.spreadsheets().values().get(
        spreadsheetId=MASTER_ID, range="RPS!C2:C").execute().get("values", [])
    return {_norm(r[0]) for r in v if r and str(r[0]).strip()}


def _linked_codes(im) -> set[str]:
    """지역 페이지 갤러리 카드가 가리키는 페이지 code 전부."""
    out: set[str] = set()
    for reg in im.regions():
        try:
            for it in im.gallery_items(im.gallery_board(reg["code"])):
                if it.get("link_code"):
                    out.add(str(it["link_code"]))
        except Exception as e:                               # noqa: BLE001
            # 한 지역을 못 읽으면 '연결 없음'이라고 단정할 수 없다 → 전체를 멈춘다.
            raise RuntimeError(f"지역 `{reg.get('name')}` 카드 목록을 못 읽었다: {e}")
    return out


def scan(im, exclude_codes: set[str] | None = None) -> tuple[list[dict], list[tuple[str, str]], Path]:
    """(후보 목록[오래된 폐쇄 순], [(페이지 이름, 빠진 사유)], 마스터 파일)."""
    master = latest_master()
    if not master:
        raise RuntimeError(f"Chapter Master Origin 파일을 못 찾았다: {MASTER_ROOT}")
    age = (datetime.now() - datetime.fromtimestamp(master.stat().st_mtime)).days
    if age > MASTER_MAX_AGE_DAYS:
        raise RuntimeError(f"Chapter Master 가 {age}일 묵었다({master.name}) — 폐쇄 여부를 믿을 수 없다")
    rows = master_rows(master)
    live = _mother_chapters()
    linked = _linked_codes(im)
    exclude = set(exclude_codes or ())

    cands, skipped = [], []
    for m in im.menu_list().values():
        name = str(m.get("name") or "")
        if not re.match(r"^\d+\s", name):
            continue
        if not (m.get("pos") == "foot" and str(m.get("depth")) == "0" and not m.get("parent_code")):
            continue
        if m["code"] in exclude:
            continue
        r, why = judge(name, rows, live, str(m["code"]) in linked)
        if r:
            cands.append({"name": name, "code": m["code"], "url": m.get("url"), **r})
        elif "상태 활동중" not in why:
            skipped.append((name, why))
    far = datetime(9999, 1, 1)
    cands.sort(key=lambda c: (c["closed"] if isinstance(c["closed"], datetime) else far,
                              int(c["name"].split()[0])))
    return cands, skipped, master


def pick(im, exclude_codes: set[str] | None = None) -> dict:
    """바꿔 쓸 페이지 하나. 없으면 RuntimeError (사람이 정해야 한다)."""
    cands, _, master = scan(im, exclude_codes)
    if not cands:
        raise RuntimeError(f"바꿔 쓸 폐쇄 챕터 페이지가 없다 (기준 {master.name})")
    c = cands[0]
    c["master_file"] = master.name
    c["remaining"] = len(cands) - 1
    return c


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    from imweb_client import ImwebClient, ensure_login
    with ImwebClient() as im:
        if not ensure_login(im):
            print("imweb 로그인 필요 →  python imweb_client.py --login")
            return 1
        cands, skipped, master = scan(im)
    print(f"기준: {master.name}\n")
    print(f"바꿔 쓸 수 있는 폐쇄 챕터 페이지 {len(cands)}개 (위에서부터 쓴다)")
    for c in cands:
        d = c["closed"].strftime("%Y-%m-%d") if isinstance(c["closed"], datetime) else "-"
        print(f"  ▶ {c['name']:22} /{c['url']}  {c['eng']} · 폐쇄 {d}")
    print(f"\n대상에서 뺀 페이지 {len(skipped)}개")
    for name, why in skipped:
        print(f"  · {name:22} — {why}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
