import pytest

from app import scoring as s


@pytest.mark.parametrize("text,sec", [
    ("3'40\"", 220), ("3:40", 220), ("3分40秒", 220), ("340", 220), ("220秒", 220),
    ("３：４０", 220), (" 3 ' 40.5 \"", 220.5), ("3′40″", 220), ("4'05", 245),
])
def test_parse_time(text, sec):
    assert s.parse_time(text) == sec


@pytest.mark.parametrize("text", ["abc", "3:75", "12.5", ""])
def test_parse_time_rejects(text):
    with pytest.raises(s.ParseError):
        s.parse_time(text)


def test_parse_number():
    assert s.parse_number("235cm") == 235
    assert s.parse_number("２３５.５ 厘米") == 235.5


def test_fmt_time():
    assert s.fmt_time(220) == "3'40\""
    assert s.fmt_time(245.5) == "4'05.5\""


def test_doc_example_long_jump_bands():
    # 需求文档：男生立定跳远273厘米，大一大二100分，大三大四95分
    assert s.item_score("long_jump", "M", "12", 273)["score"] == 100
    assert s.item_score("long_jump", "M", "34", 273)["score"] == 95


def test_low_is_better_and_boundaries():
    r = s.item_score("run1000", "M", "12", 197)  # 3'17" 正好是100分档
    assert r["score"] == 100 and r["bonus"] == 0
    assert s.item_score("run1000", "M", "12", 197.1)["score"] == 95
    assert s.item_score("run1000", "M", "12", 372)["score"] == 10  # 6'12"
    r = s.item_score("run1000", "M", "12", 372.1)
    assert r["score"] == 0 and r["below_min"]  # 国标分不变
    assert s.course_score(r) == 9  # 计入课程的分平滑过渡


def test_endurance_smoothing_below_10():
    # 男1000米大一大二10分档6'12"：每慢5秒扣1分，压线算达到，6'57"还有1分，再慢就是0分
    cases = {372: 10, 372.1: 9, 377: 9, 377.1: 8, 392: 6, 412: 2, 417: 1, 417.1: 0, 422: 0, 600: 0}
    for v, want in cases.items():
        r = s.item_score("run1000", "M", "12", v)
        assert s.course_score(r) == want, v
        assert r["score"] == (10 if v <= 372 else 0), v  # 国标分不受影响
    assert s.course_score(s.item_score("run1000", "M", "34", 370 + 5 * 3)) == 7  # 大三大四10分档6'10"
    # 女800米大一大二10分档5'24"，大三大四5'22"
    assert s.course_score(s.item_score("run800", "F", "12", 325)) == 9
    assert s.course_score(s.item_score("run800", "F", "12", 369)) == 1
    assert s.course_score(s.item_score("run800", "F", "12", 369.1)) == 0
    assert s.course_score(s.item_score("run800", "F", "34", 322 + 5 * 9)) == 1
    # 10分档以上（含加分）计入课程的分就是国标分
    assert s.course_score(s.item_score("run1000", "M", "12", 170)) == 107


def test_smoothing_only_for_endurance_run():
    # 其他项目低于10分档仍记0分
    for args in [("run50", "M", "12", 10.2), ("long_jump", "M", "12", 182), ("pull_up", "M", "12", 4),
                 ("sit_up", "F", "12", 15)]:
        r = s.item_score(*args)
        assert r["score"] == 0 and s.course_score(r) == 0


def test_smoothing_flows_into_total():
    cfg = s.default_config("autumn")
    row = s.compute_row(gender="M", band="12", config=cfg,
                        values={"a_raw": 381, "b_raw": 248, "skill": 50, "regular": 9})  # 1000米6'21"→8分
    a = row["slots"]["a"]
    assert (a["score"], a["folded"], a["course_score"], a["course_folded"]) == (0, 0, 8, 1.6)
    assert row["subtotal"] == 8.0 and row["course_subtotal"] == 9.6 and row["total"] == 68.6
    # 课上未测仍记0分，两份小计一样
    row = s.compute_row(gender="M", band="12", config=cfg,
                        values={"a_raw": None, "a_status": "课上未测", "b_raw": 248, "skill": 50, "regular": 9})
    assert row["subtotal"] == row["course_subtotal"] == 8.0 and row["total"] == 67.0



def test_page_shows_course_score_and_keeps_national_for_reference():
    # 网页得分格、体测小计格显示计入课程的分；国标分留在计算过程和悬停提示里
    from pathlib import Path
    from app import services
    cfg = s.default_config("autumn")
    row = s.compute_row(gender="M", band="12", config=cfg,
                        values={"a_raw": 381, "b_raw": 248, "skill": 50, "regular": 9})
    a = row["slots"]["a"]
    steps = services.explain(a, a["result"], cfg, "a")
    assert "国标单项得分记0分" in steps[2]
    assert steps[-1].startswith("计入课程：") and "得8分" in steps[-1] and "用于上报" in steps[-1]
    js = Path(__file__).resolve().parent.parent.joinpath("app/static/app.js").read_text(encoding="utf-8")
    assert "course-sc" not in js  # 去掉了“课 X”小字
    assert "const cs = s.course_score ?? s.score;" in js
    assert "const cs = r.course_subtotal ?? r.subtotal;" in js
    assert "国标分 ${fmt(s.score, 0)}（上报用）" in js and "国标小计 ${fmt(r.subtotal, 2)}（上报用）" in js

def test_bonus_running():
    # 男生大一大二 100分档 3'17"（197秒），快 27 秒 → ≥26 秒对应加 7 分
    r = s.item_score("run1000", "M", "12", 170)
    assert (r["score"], r["bonus"], r["total"]) == (100, 7, 107)
    assert s.item_score("run1000", "M", "12", 100)["bonus"] == 10  # 上限10分
    assert s.item_score("run800", "F", "12", 198 - 50)["bonus"] == 10


def test_no_bonus_for_long_jump():
    assert s.item_score("long_jump", "M", "12", 320)["bonus"] == 0


def test_pull_up_bonus_and_missing_levels():
    r = s.item_score("pull_up", "M", "12", 22)  # 100分档19个，多3个 → +3
    assert (r["score"], r["bonus"]) == (100, 3)
    assert s.item_score("pull_up", "M", "12", 14)["score"] == 76  # 男生引体向上没有78分档
    assert s.item_score("pull_up", "M", "12", 11)["score"] == 64


def test_compute_row_totals_and_rounding():
    cfg = s.default_config("fall")
    out = s.compute_row(gender="M", band="12", config=cfg,
                        values={"a_raw": 170, "b_raw": 273, "skill": 55.5, "regular": 9})
    assert out["slots"]["a"]["folded"] == 21.4  # 107 × 20%
    assert out["slots"]["b"]["folded"] == 10.0
    assert out["subtotal"] == 31.4
    assert out["total"] == 95.9
    assert out["complete"]
    best = s.compute_row(gender="M", band="12", config=cfg, values={"a_raw": 100, "b_raw": 300, "skill": 60, "regular": 10})
    assert best["subtotal"] == 32.0


def test_statuses():
    cfg = s.default_config("fall")
    out = s.compute_row(gender="F", band="34", config=cfg,
                        values={"a_status": "课上未测", "b_status": "免测", "skill": 50, "regular": 8})
    assert out["slots"]["a"]["folded"] == 0
    assert out["slots"]["b"]["display"] == "免测" and out["slots"]["b"]["folded"] is None
    assert out["total"] == 58.0
    out = s.compute_row(gender="F", band="34", config=cfg, values={"a_status": "缓测", "b_raw": 200})
    assert out["slots"]["a"]["display"] == "缓测（缺项）" and not out["complete"]


def test_empty_is_not_zero():
    out = s.compute_row(gender="M", band="12", config=s.default_config("fall"), values={})
    assert out["subtotal"] is None and out["total"] is None and not out["complete"]


def test_partial_subtotal_is_not_summed():
    """参与体测小计的项目还有一格空着时，小计与总成绩都不出数，不按已填的部分先加。"""
    cfg = s.default_config("fall")
    out = s.compute_row(gender="M", band="12", config=cfg,
                        values={"a_raw": 170, "skill": 55.5, "regular": 9})
    assert out["subtotal"] is None and out["total"] is None and not out["complete"]
    out = s.compute_row(gender="M", band="12", config=cfg,
                        values={"a_raw": 170, "b_raw": 273, "skill": 55.5, "regular": 9})
    assert out["subtotal"] == 31.4 and out["total"] == 95.9


def test_special_status_counts_as_decided():
    """免测、课上未测等特殊情况算“已定”，不挡小计；缓测按缺项处理，挡小计。"""
    cfg = s.default_config("fall")
    out = s.compute_row(gender="F", band="34", config=cfg,
                        values={"a_status": "课上未测", "b_status": "免测", "skill": 50, "regular": 8})
    assert out["subtotal"] == 0.0 and out["total"] == 58.0
    out = s.compute_row(gender="F", band="34", config=cfg,
                        values={"a_status": "缓测", "b_status": "免测", "skill": 50, "regular": 8})
    assert out["subtotal"] is None and out["total"] is None


def test_total_needs_skill_and_regular():
    """体测小计有了，但运动技能或平时成绩缺一项，总成绩仍不出数。"""
    cfg = s.default_config("fall")
    out = s.compute_row(gender="M", band="12", config=cfg, values={"a_raw": 170, "b_raw": 273, "skill": 55.5})
    assert out["subtotal"] == 31.4 and out["total"] is None and not out["complete"]
    out = s.compute_row(gender="M", band="12", config=cfg, values={"a_raw": 170, "b_raw": 273, "regular": 9})
    assert out["subtotal"] == 31.4 and out["total"] is None


def test_no_gender_no_conversion():
    out = s.compute_row(gender=None, band="12", config=s.default_config("fall"), values={"a_raw": 200})
    assert out["slots"]["a"]["score"] is None


def test_spring_config():
    cfg = s.default_config("spring")
    out = s.compute_row(gender="F", band="12", config=cfg, values={"a_raw": 7.5, "b_raw": 56})
    assert out["slots"]["a"]["item"] == "run50" and out["slots"]["b"]["item"] == "sit_up"
    assert out["slots"]["b"]["score"] == 100


def test_score_inputs():
    assert s.score_parse_simple("55.5", 0, 60, "x") == 55.5
    for bad in ("61", "55.3", "-1", "abc"):
        with pytest.raises(s.ParseError):
            s.score_parse_simple(bad, 0, 60, "x")


def test_status_list_and_legacy_names():
    """体测特殊情况：去掉作弊，缺考改为课上未测；课上未测、违纪记 0 分。旧写法读入时换成新写法。"""
    assert s.STATUSES == ["正常", "免测", "缓测", "课上未测", "违纪"]
    assert s.ZERO_STATUSES == {"课上未测", "违纪"}
    assert s.normalize_status("缺考") == "课上未测" and s.normalize_status("作弊") == "违纪"
    assert s.normalize_status("免测") == "免测"
    out = s.compute_row(gender="M", band="12", config=s.default_config("fall"),
                        values={"a_status": "课上未测", "b_raw": 273, "skill": 50, "regular": 8})
    assert out["slots"]["a"]["score"] == 0 and out["slots"]["a"]["display"] == "课上未测"
    assert out["subtotal"] == 10.0 and out["total"] == 68.0


@pytest.mark.parametrize("text,val", [("55.25", 55.25), ("55.2", 55.2), ("48", 48), ("０.０５", 0.05), ("60分", 60)])
def test_skill_two_decimals(text, val):
    assert s.score_parse_simple(text, 0, 60, "运动技能评定", decimals=2) == val


@pytest.mark.parametrize("text", ["55.255", "60.01", "abc"])
def test_skill_two_decimals_rejects(text):
    with pytest.raises(s.ParseError):
        s.score_parse_simple(text, 0, 60, "运动技能评定", decimals=2)


@pytest.mark.parametrize("text,val", [("8.25", 8.25), ("8.5", 8.5), ("9", 9), ("0.05", 0.05), ("10", 10)])
def test_regular_two_decimals(text, val):
    assert s.score_parse_simple(text, 0, 10, "平时成绩", decimals=2) == val


@pytest.mark.parametrize("text", ["8.255", "10.01", "-1"])
def test_regular_two_decimals_rejects(text):
    with pytest.raises(s.ParseError):
        s.score_parse_simple(text, 0, 10, "平时成绩", decimals=2)


def test_total_with_two_decimal_regular():
    cfg = s.default_config("fall")
    out = s.compute_row(gender="M", band="12", config=cfg,
                        values={"a_raw": 170, "b_raw": 273, "skill": 55.25, "regular": 8.35})
    assert out["total"] == 95.0  # 31.4＋55.25＋8.35＝95.00
