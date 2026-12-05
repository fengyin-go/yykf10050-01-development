# -*- coding: utf-8 -*-
"""命中证据单 / 原文证据视图 / 签字闭环的验收场景测试。

按任务叙述逐步落地：
1. 用含「无条件赔偿」的原文登记条款 -> 自动生成命中证据单；
2. 展开「无条件」「赔偿」两条证据，字符区间可切回原文；
3. 新增覆盖整句的候选证据，重叠区域仍能分别查到三个规则来源；
4. 并发更正「另一处免责修饰范围」（未选位置）后，对选中的赔偿信号签字；
5. 按签字编号查到原句与该信号采用的分类规则；重复有效签字只生效一次；
6. 退回的签字可就同一处重新核验；
7. 风险评估接收结论时定位原文与来源、判断解释是否仍可采用；
8. 签字后修改条款草稿，签字证据仍冻结当时片段；
9. 任何签字依据都只能来自被选中的那一条命中，不得借用其他出处。
"""
from __future__ import annotations

import pytest

from app.services import SERVICES
from app.services.clause import ClauseService
from app.services.review import ReviewService
from app.services.evidence import evidence_domain
from app.store import store


CLAUSE_TEXT = "除不可抗力外，乙方应无条件赔偿甲方因此遭受的全部损失。"
CLAUSE_NO = "CLAU-EVID-001"
REVIEW_NO = "REVI-EVID-001"


@pytest.fixture(scope="module")
def scenario():
    clause_svc: ClauseService = SERVICES["clause"]
    review_svc: ReviewService = SERVICES["review"]

    clause, missing = clause_svc.create_entry(
        {
            "条款编号": CLAUSE_NO,
            "条款内容": CLAUSE_TEXT,
            "条款分类": "赔偿条款",
            "关联合同": "CONT-EVID",
            "负责人": "经办人甲",
            "附注": "证据场景",
        }
    )
    assert clause is not None and not missing

    sheet = evidence_domain.get_sheet(clause_no=CLAUSE_NO)
    assert sheet is not None
    return {"clause": clause, "sheet": sheet}


def _hit(sheet, rule_code=None, signal=None):
    for hit in sheet["hits"]:
        if rule_code and hit["rule_code"] == rule_code:
            return hit
        if signal and hit["signal_type"] == signal:
            return hit
    raise AssertionError(f"未找到命中 rule={rule_code} signal={signal}; hits={[h['证据编号'] for h in sheet['hits']]}")


class TestEvidenceScenario:
    def test_01_clause_provisions_risk_and_hits(self, scenario):
        clause = scenario["clause"]
        risks = store.rows("risk_result")
        risk = next((r for r in risks if r.get("关联条款id") == clause["id"]), None)
        assert risk is not None, "登记条款应在同一事务内生成风险评估"
        assert risk["评估编号"].startswith("RISK-")
        scenario["risk"] = risk

        sheet = evidence_domain.get_sheet(clause_id=clause["id"])
        assert sheet["original_text"] == CLAUSE_TEXT
        codes = {h["rule_code"] for h in sheet["hits"]}
        assert "RULE-UNC-01" in codes
        assert "RULE-COMP-01" in codes
        assert "RULE-DISC-01" in codes

    def test_02_two_evidences_ranges_slice_back_to_original(self, scenario):
        sheet = evidence_domain.get_sheet(clause_no=CLAUSE_NO)
        unc = _hit(sheet, rule_code="RULE-UNC-01")
        comp = _hit(sheet, rule_code="RULE-COMP-01")

        assert unc["matched_text"] == "无条件"
        assert comp["matched_text"] == "赔偿"
        # 字符区间必须能精确切回原文（Python 字符下标，半开区间）
        assert CLAUSE_TEXT[unc["start"]:unc["end"]] == "无条件"
        assert CLAUSE_TEXT[comp["start"]:comp["end"]] == "赔偿"
        assert unc["char_range"] == f"[{unc['start']},{unc['end']})"
        assert comp["char_range"] == f"[{comp['start']},{comp['end']})"
        assert unc["range_valid"] and comp["range_valid"]
        # 两条命中各自有独立规则来源与适用条文
        assert unc["rule_source"] != comp["rule_source"]
        assert unc["rule_code"] == "RULE-UNC-01"
        assert comp["rule_code"] == "RULE-COMP-01"
        assert comp["statutes"], "赔偿命中必须列出适用条文"
        assert any("第五百八十四条" in s["条文编号"] for s in comp["statutes"])
        # 赔偿原句呈现包含「无条件赔偿」的整句
        assert "无条件赔偿" in comp["compensation_sentence"]
        assert comp["compensation_sentence"].strip() == CLAUSE_TEXT.strip()
        # 同句组合 -> 该赔偿信号采用「无条件赔偿」分类规则
        assert comp["classification"]["编码"] == "CLS-UNCOND-COMP-01"
        assert comp["classification"]["分类结论"] == "无条件赔偿"

    def test_03_add_whole_sentence_candidate_keeps_three_sources(self, scenario):
        hit, message = evidence_domain.add_hit(
            {
                "clause_no": CLAUSE_NO,
                "signal_type": "候选证据",
                "whole_sentence": True,
            }
        )
        assert hit is not None, message
        assert hit["start"] == 0 and hit["end"] == len(CLAUSE_TEXT)
        assert hit["matched_text"] == CLAUSE_TEXT
        assert hit["rule_code"] == "RULE-CAND-WHOLE-01"
        scenario["candidate"] = hit

        sheet = evidence_domain.get_sheet(clause_no=CLAUSE_NO)
        scenario["sheet"] = sheet
        unc = _hit(sheet, rule_code="RULE-UNC-01")
        comp = _hit(sheet, rule_code="RULE-COMP-01")
        cand = _hit(sheet, rule_code="RULE-CAND-WHOLE-01")

        # 三个来源互不相同
        assert len({unc["rule_code"], comp["rule_code"], cand["rule_code"]}) == 3
        # 整句候选与两个子区间重叠；重叠信息里仍能分别查到各自来源
        overlap_nos = {o["证据编号"] for o in cand["overlaps"]}
        assert unc["证据编号"] in overlap_nos
        assert comp["证据编号"] in overlap_nos
        for overlap in cand["overlaps"]:
            assert overlap["规则来源"]
        # 反查：无条件/赔偿卡片也能看到候选重叠
        assert cand["证据编号"] in {o["证据编号"] for o in comp["overlaps"]}

    def test_04_correct_unselected_disclaimer_span_does_not_touch_selected(self, scenario):
        sheet = scenario["sheet"]
        disc = _hit(sheet, rule_code="RULE-DISC-01")
        comp_before = _hit(sheet, rule_code="RULE-COMP-01")
        assert disc["matched_text"] == "除不可抗力外"
        scenario["selected_comp"] = comp_before

        new_end = disc["start"] + 4  # 把范围从「除不可抗力外」细化为「除不可抗」
        corrected, message = evidence_domain.correct_hit(
            disc["证据编号"],
            {"start": disc["start"], "end": new_end, "reason": "并发更正免责修饰范围", "actor": "另一经办人"},
        )
        assert corrected is not None, message
        assert corrected["matched_text"] == CLAUSE_TEXT[disc["start"]:new_end] == "除不可抗"
        assert corrected["corrected"] is True
        assert len(corrected["更正记录"]) == 1
        assert corrected["更正记录"][0]["更正前"]["结束位置"] == disc["end"]
        assert corrected["更正记录"][0]["更正后"]["结束位置"] == new_end

        sheet2 = evidence_domain.get_sheet(clause_no=CLAUSE_NO)
        disc_after = _hit(sheet2, rule_code="RULE-DISC-01")
        comp_after = _hit(sheet2, rule_code="RULE-COMP-01")
        assert disc_after["end"] == new_end
        # 未选的赔偿信号区间/来源原样保留
        assert (comp_after["id"], comp_after["start"], comp_after["end"], comp_after["rule_code"]) == (
            comp_before["id"], comp_before["start"], comp_before["end"], comp_before["rule_code"]
        )
        scenario["sheet"] = sheet2

    def test_05_create_review_and_sign_selected_compensation_signal(self, scenario):
        review_svc: ReviewService = SERVICES["review"]
        risk = scenario["risk"]
        review, missing = review_svc.create_entry(
            {
                "复核编号": REVIEW_NO,
                "原评估结果": risk["评估编号"],
                "复核意见": "已圈选赔偿信号，意见针对原赔偿命中",
                "最终结论": "",
                "负责人": "复核人乙",
            }
        )
        assert review is not None and not missing
        scenario["review"] = review

        comp = scenario["selected_comp"]
        signature, message, replayed = evidence_domain.sign(
            {
                "evidence_no": comp["证据编号"],
                "review_no": REVIEW_NO,
                "signer": "复核人乙",
                "opinion": "采用无条件赔偿分类规则，签字确认",
            }
        )
        assert signature is not None, message
        assert replayed is False
        sign_no = signature["sign_no"]
        assert sign_no.startswith("SIGN-")
        scenario["sign_no"] = sign_no
        scenario["signature"] = signature

        # 签字依据只能是选中的赔偿命中，不能写成候选/免责/无条件出处
        assert signature["evidence_no"] == comp["证据编号"]
        assert signature["rule_code"] == "RULE-COMP-01"
        assert signature["basis"]["依据命中编号"] == comp["证据编号"]
        assert signature["classification"]["编码"] == "CLS-UNCOND-COMP-01"
        # 冻结的原句与字符区间
        assert "无条件赔偿" in signature["sentence"]
        assert signature["start"] == comp["start"] and signature["end"] == comp["end"]
        assert signature["original_text"] == CLAUSE_TEXT

        # 复核记录回写了签字编号与结论
        review_row = store.find("review", review["id"])
        assert review_row["签字编号"] == sign_no
        assert review_row["选中证据编号"] == comp["证据编号"]
        assert "无条件赔偿" in review_row["最终结论"]

    def test_06_duplicate_valid_signature_is_idempotent(self, scenario):
        comp = scenario["selected_comp"]
        first_no = scenario["sign_no"]
        sig2, message, replayed = evidence_domain.sign(
            {"evidence_id": comp["id"], "review_id": scenario["review"]["id"], "signer": "复核人乙"}
        )
        assert sig2 is not None
        assert replayed is True
        assert sig2["sign_no"] == first_no
        assert "只生效一次" in message
        valid = [
            s for s in store.rows("signature")
            if s.get("证据id") == comp["id"] and s.get("状态") == "有效"
        ]
        assert len(valid) == 1

        # 通用复核确认重复提交同样幂等
        review_svc: ReviewService = SERVICES["review"]
        entry1, msg1 = review_svc.run_action(scenario["review"]["id"], "复核确认")
        assert entry1["status"] == "已确认"
        entry2, msg2 = review_svc.run_action(scenario["review"]["id"], "复核确认")
        assert entry2 is entry1 or entry2["id"] == entry1["id"]
        assert "只生效一次" in msg2

    def test_07_lookup_signature_by_number_returns_sentence_and_rule(self, scenario):
        found = evidence_domain.get_signature(scenario["sign_no"])
        assert found is not None
        assert found["sign_no"] == scenario["sign_no"]
        assert found["sentence"].strip() == CLAUSE_TEXT.strip()
        assert found["classification"]["名称"] == "「无条件赔偿」组合信号分类规则"
        assert found["statutes"] and any("第五百八十四条" in s["条文编号"] for s in found["statutes"])
        # 列表过滤也能按签字编号查到
        items = evidence_domain.list_signatures({"签字编号": scenario["sign_no"]})
        assert len(items) == 1

    def test_08_returned_signature_can_reverify_same_spot(self, scenario):
        sign_no = scenario["sign_no"]
        updated, message = evidence_domain.signature_action(sign_no, "退回", reason="需要补充核验")
        assert updated is not None, message
        assert updated["status"] == "已退回"
        assert updated["退回记录"] and updated["退回记录"][-1]["原因"] == "需要补充核验"
        scenario["returned_no"] = sign_no

        # 就同一处（同一证据区间）再次签字 -> 新签字编号，依据区间完全一致
        comp = scenario["selected_comp"]
        new_sig, message2, replayed = evidence_domain.sign(
            {"证据编号": comp["证据编号"], "复核编号": REVIEW_NO, "签字人": "复核人乙"}
        )
        assert new_sig is not None, message2
        assert replayed is False
        assert new_sig["sign_no"] != sign_no
        assert new_sig["status"] == "有效"
        assert (new_sig["start"], new_sig["end"]) == (comp["start"], comp["end"])
        assert new_sig["evidence_no"] == comp["证据编号"]
        scenario["valid_sign_no"] = new_sig["sign_no"]

        # 旧签字仍是退回状态且可按编号查到当时片段
        old = evidence_domain.get_signature(sign_no)
        assert old["status"] == "已退回"
        assert old["sentence"].strip() == CLAUSE_TEXT.strip()

        # 对退回签字执行重新核验动作，同一编号恢复有效
        recheck, msg3 = evidence_domain.signature_action(sign_no, "重新核验")
        assert recheck is not None and recheck["status"] == "有效"
        assert recheck["核验记录"]

    def test_09_risk_receives_conclusion_and_checks_adoption(self, scenario):
        risk = scenario["risk"]
        # 接收当前有效签字（退回后重新签出的那条）
        result, message = evidence_domain.receive_conclusion(
            risk["评估编号"], {"sign_no": scenario["valid_sign_no"]}
        )
        assert result is not None, message
        assert result["ok"] is True
        assert result["assessment"]["applicable"] is True, result["assessment"]["reasons"]
        locate = result["receipt"]["定位"]
        assert locate["命中来源"] == "关键词规则·RULE-COMP-01·「赔偿」责任关键词命中规则"
        assert locate["字符区间"] == f"[{scenario['selected_comp']['start']},{scenario['selected_comp']['end']})"
        assert "无条件赔偿" in locate["分类规则"]["分类结论"]
        # 更正过的是另一处免责修饰，核验原因里应说明其独立
        assert any("免责修饰" in r for r in result["assessment"]["reasons"])

        # 重复接收同一签字 -> 重放，不追加接收记录
        result2, _ = evidence_domain.receive_conclusion(
            risk["评估编号"], {"签字编号": scenario["valid_sign_no"]}
        )
        assert result2["replayed"] is True
        risk_rows = store.rows("risk_result")
        risk_row = next(r for r in risk_rows if r["id"] == risk["id"])
        assert sum(1 for r in risk_row.get("接收记录", []) if r["签字编号"] == scenario["valid_sign_no"]) == 1

        conclusion = evidence_domain.risk_conclusion(risk["评估编号"])
        assert conclusion["received"] is True
        assert conclusion["assessment"]["applicable"] is True

    def test_10_edit_clause_draft_after_signing_keeps_frozen_fragment(self, scenario):
        clause_svc: ClauseService = SERVICES["clause"]
        short_text = "乙方应无条件赔偿甲方的损失。"
        updated, message = clause_svc.update_entry(scenario["clause"]["id"], {"条款内容": short_text})
        assert updated is not None, message

        # 历史签字（无论有效/退回）仍能查到签字当时的原句与原文片段
        for no in (scenario["sign_no"], scenario["valid_sign_no"]):
            sig = evidence_domain.get_signature(no)
            assert sig is not None
            assert sig["original_text"] == CLAUSE_TEXT
            assert sig["sentence"].strip() == CLAUSE_TEXT.strip()
            assert sig["classification"]["编码"] == "CLS-UNCOND-COMP-01"

        # 风险再次接收核验：草稿已改，所选解释不再可直接采用，但快照仍在
        result, _ = evidence_domain.receive_conclusion(
            scenario["risk"]["评估编号"], {"sign_no": scenario["valid_sign_no"]}
        )
        assert result is not None
        assert result["assessment"]["applicable"] is False
        joined = " ".join(result["assessment"]["reasons"])
        assert "原文" in joined or "原句" in joined or "区间" in joined

    def test_11_other_source_never_becomes_signature_basis(self, scenario):
        sheet = evidence_domain.get_sheet(clause_no=CLAUSE_NO)
        candidate = _hit(sheet, rule_code="RULE-CAND-WHOLE-01")
        # 对整句候选单独签字：依据必须是候选来源，而不是赔偿规则
        cand_sig, message, _ = evidence_domain.sign(
            {"evidence_no": candidate["证据编号"], "signer": "复核人乙"}
        )
        assert cand_sig is not None, message
        assert cand_sig["evidence_no"] == candidate["证据编号"]
        assert cand_sig["rule_code"] == "RULE-CAND-WHOLE-01"
        assert cand_sig["classification"]["编码"] == "CLS-CAND-WHOLE-01"

        # 赔偿信号的所有签字依据始终是 RULE-COMP-01
        comp_sigs = evidence_domain.list_signatures({"证据编号": scenario["selected_comp"]["证据编号"]})
        assert comp_sigs
        for sig in comp_sigs:
            assert sig["rule_code"] == "RULE-COMP-01"
            assert sig["evidence_no"] == scenario["selected_comp"]["证据编号"]

    def test_12_span_validation_rejects_out_of_range(self, scenario):
        hit, message = evidence_domain.add_hit(
            {"clause_no": CLAUSE_NO, "signal_type": "候选证据", "start": 0, "end": 9999}
        )
        assert hit is None
        assert "超出原文长度" in message

        bad, message2 = evidence_domain.correct_hit(
            scenario["selected_comp"]["证据编号"], {"start": 9, "end": 3}
        )
        assert bad is None
        assert "起始位置 < 结束位置" in message2


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
