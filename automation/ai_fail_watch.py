# -*- coding: utf-8 -*-
r"""rps-bnikorea.com **AI 파워팀 브리핑 실패**를 감지해 나에게 알린다.

    python ai_fail_watch.py             # dry-run — 무엇을 알릴지만 찍는다
    python ai_fail_watch.py --apply     # 실제 알림(이메일·문자) + 상태 저장

왜 필요한가 (2026-11-29, 볼트 `rps/RPS-11`·`RPS-21`)
    AI 브리핑이 2026-06-26 부터 다섯 달 동안 전부 실패했는데 아무도 몰랐다.
    서버가 **성공만** `ActivityLog` 에 적고 실패는 어디에도 남기지 않았기 때문이다.
    이제 서버가 실패할 때 `AI 분석 실패` 줄을 남기고(`api/_lib/routes.ts`),
    이 감시가 그 줄을 보고 알린다.

하는 일
    모 시트 `ActivityLog` 에서 **지난번에 본 줄 다음부터만** 읽는다.
    새 `AI 분석 실패` 가 있으면
      - 이메일(hq) — 실패 건수·시각·사유 전부
      - 문자(나)   — 6시간에 한 번만(같은 고장으로 문자가 쏟아지지 않게)

⚠ **최초 실행은 아무것도 보내지 않는다.** 지금까지의 줄 수만 적고 끝낸다.
⚠ 읽기는 한 회차에 한두 번뿐이다. 운영 웹앱과 Sheets 읽기 한도(프로젝트당 분당 300)를
   나눠 쓰므로 탭 전체를 매번 읽지 않는다.
⚠ 실패는 **누가 눌렀을 때만** 기록된다. 아무도 안 누르면 고장이어도 조용하다.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import paths                                                    # noqa: E402
import proclog                                                  # noqa: E402
from google_auth import user_credentials                        # noqa: E402
from googleapiclient.discovery import build                     # noqa: E402
from notify import send_email, send_sms_admin                   # noqa: E402

SID = proclog.SID
TAB = "ActivityLog"
FAIL_ACTION = "AI 분석 실패"
OK_ACTION = "AI 분석 사용"
SMS_GAP_HOURS = 6


def state_path() -> Path:
    d = paths.snap_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d / "ai_fail_watch_state.json"


def load_state() -> dict | None:
    p = state_path()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def save_state(st: dict) -> None:
    st = dict(st)
    st["checked_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    tmp = state_path().with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, state_path())


def kst(ts: str) -> str:
    """`2026-11-29,12-49-20`(UTC) → `11-29 21:49`(한국). 모양이 다르면 그대로 돌려준다."""
    try:
        t = datetime.datetime.strptime(ts.strip(), "%Y-%m-%d,%H-%M-%S")
        return (t + datetime.timedelta(hours=9)).strftime("%m-%d %H:%M")
    except ValueError:
        return ts


def last_row(svc) -> int:
    """탭의 마지막 줄 번호. 최초 실행과 줄 수가 줄었을 때만 부른다."""
    v = svc.spreadsheets().values().get(
        spreadsheetId=SID, range=f"'{TAB}'!A:A").execute().get("values", [])
    return len(v)


def read_from(svc, row: int) -> list[list[str]]:
    return svc.spreadsheets().values().get(
        spreadsheetId=SID, range=f"'{TAB}'!A{row}:D").execute().get("values", [])


def sms_due(st: dict, now: datetime.datetime) -> bool:
    last = st.get("last_sms_at")
    if not last:
        return True
    try:
        gap = now - datetime.datetime.fromisoformat(last)
    except ValueError:
        return True
    return gap >= datetime.timedelta(hours=SMS_GAP_HOURS)


def summarize(rows: list[list[str]]) -> tuple[list[tuple[str, str, str]], int]:
    """새 줄 묶음 → (실패 목록[(시각, 누구, 사유)], 성공 건수)."""
    fails, ok = [], 0
    for r in rows:
        r = (r + ["", "", "", ""])[:4]
        if r[2] == FAIL_ACTION:
            fails.append((kst(r[0]), r[1], r[3]))
        elif r[2] == OK_ACTION:
            ok += 1
    return fails, ok


def main() -> int:
    ap = argparse.ArgumentParser(description="AI 브리핑 실패 감지 → 이메일·문자")
    ap.add_argument("--apply", action="store_true", help="실제 알림·상태 저장")
    a = ap.parse_args()

    svc = build("sheets", "v4", credentials=user_credentials(), cache_discovery=False)
    st = load_state()

    if st is None:
        n = last_row(svc)
        print(f"최초 실행 — {TAB} {n}줄까지 본 것으로 적고 종료한다(옛 줄은 알리지 않는다).")
        if a.apply:
            save_state({"cursor": n, "note": "최초 실행"})
        return 0

    cursor = int(st.get("cursor", 0))
    rows = read_from(svc, cursor + 1)
    if not rows:
        n = last_row(svc)
        if n < cursor:                      # 탭이 비워졌거나 줄이 지워졌다
            print(f"{TAB} 줄 수가 줄었다({cursor} → {n}) — 커서를 다시 맞춘다.")
            if a.apply:
                save_state({**st, "cursor": n})
        else:
            print(f"{TAB} 새 줄 없음(커서 {cursor})")
        return 0

    fails, ok = summarize(rows)
    print(f"{TAB} 새 줄 {len(rows)} · AI 성공 {ok} · AI 실패 {len(fails)}")
    st["cursor"] = cursor + len(rows)

    if fails:
        now = datetime.datetime.now()
        lines = [f"- {t} · {who} · {why}" for t, who, why in fails]
        body = (f"rps-bnikorea.com AI 파워팀 브리핑이 실패했습니다.\n\n"
                f"새 실패 {len(fails)}건 (같은 기간 성공 {ok}건)\n\n" + "\n".join(lines) +
                "\n\n서버 기록: Vercel → rps-board → Logs\n작업노트: 볼트 rps/RPS-21")
        print("  이메일 → hq")
        for ln in lines[:10]:
            print("   ", ln[:160])
        if a.apply:
            send_email(f"[RPS] AI 브리핑 실패 {len(fails)}건", body)
        if sms_due(st, now):
            t, _, why = fails[-1]
            text = f"[RPS] AI 브리핑 실패 {len(fails)}건 (성공 {ok})\n최근 {t}\n{why[:60]}"
            print("  문자 → 나")
            if a.apply and send_sms_admin(text):
                st["last_sms_at"] = now.isoformat(timespec="seconds")
        else:
            print(f"  문자는 건너뜀 — 최근 {SMS_GAP_HOURS}시간 안에 이미 보냈다")

    if a.apply:
        save_state(st)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
