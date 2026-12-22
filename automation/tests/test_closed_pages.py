# -*- coding: utf-8 -*-
"""closed_pages.judge — 폐쇄 챕터 페이지 판정 (2026-12-22 실제 사례 기준)."""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from closed_pages import judge, page_kor  # noqa: E402


def row(eng, kor, status, closed=None, relaunched=None, note=""):
    return {"eng": eng, "kor": kor, "status": status, "closed": closed,
            "relaunched": relaunched, "note": note}


ROWS = [
    row("Paradise", "파라다이스", "폐쇄", datetime(2024, 10, 25)),
    row("Newtro", "뉴트로", "정지됨", datetime(2025, 7, 31)),
    row("Collabo(THE UNION 으로 재런칭 중)", "콜라보", "폐쇄", datetime(2025, 4, 3)),
    row("Hope", "호프", "폐쇄", datetime(2025, 1, 5)),
    row("Star", "스타", "폐쇄"),
    row("STAR", "스타", "활동중"),
    row("Flex", "플렉스", "폐쇄", datetime(2024, 7, 11)),
    row("Legend", "레전드", "활동중"),
    row("Expert", "엑스퍼트", "폐쇄", datetime(2023, 6, 13), datetime(2023, 9, 1)),
]


def test_page_kor_strips_number_and_tag():
    assert page_kor("37 파라다이스(폐쇄)") == "파라다이스"
    assert page_kor("50 뉴트로(삭제 260520)") == "뉴트로"
    assert page_kor("117 라이온즈") == "라이온즈"


def test_closed_page_is_candidate():
    r, why = judge("37 파라다이스(폐쇄)", ROWS, set(), False)
    assert r and r["eng"] == "Paradise" and why == ""


def test_suspended_is_not_candidate_even_if_page_says_deleted():
    r, why = judge("50 뉴트로(삭제 260520)", ROWS, set(), False)
    assert r is None and "정지됨" in why


def test_active_is_not_candidate():
    assert judge("1 레전드", ROWS, set(), False)[0] is None


def test_relaunch_trace_excluded():
    assert judge("21 콜라보", ROWS, set(), False)[0] is None
    assert judge("2 엑스퍼트", ROWS, set(), False)[0] is None


def test_same_name_twice_excluded():
    r, why = judge("109 스타", ROWS, set(), False)
    assert r is None and "2행" in why


def test_region_card_link_excluded():
    r, why = judge("34 호프", ROWS, set(), True)
    assert r is None and "카드" in why


def test_members_in_mother_sheet_excluded():
    r, why = judge("44 플렉스(정지)", ROWS, {"flex"}, False)
    assert r is None and "모 시트" in why
    assert judge("44 플렉스(정지)", ROWS, set(), False)[0]


def test_unknown_name_excluded():
    assert judge("117 라이온즈", ROWS, set(), False)[0] is None
