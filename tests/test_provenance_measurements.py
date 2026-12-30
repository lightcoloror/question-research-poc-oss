"""Exercise the shared offline fingerprint through the real review, audit and export path."""
import json

import pytest

pytest.importorskip("research_workflow.source_independence")

from question_research_poc.ai_research_bridge import import_ai_research_result
from question_research_poc.completeness_audit import audit_research_completeness
from question_research_poc.final_answer import export_final_answer
from question_research_poc.orchestrator import init_project, review_evidence
from question_research_poc.source_independence import GATE


@pytest.mark.parametrize("claim,left,right,expected", [
    pytest.param(
        "Solar array output fell",
        "Output dropped from 40 percent to 18 percent after dust coated 220 panels for 3 days.",
        "Dust covering 220 modules over 72 hours cut generation down from 40% to 18%.",
        1, id="en_para_single_clause",
    ),
    pytest.param(
        "Regional rail halted freight",
        "Train 884 stalled on Grade Four after losing traction. Nine coal cars uncoupled and rolled 400 meters before stopping near the creek. Our desk examined company records.",
        "After losing traction on Grade Four, Train 884 stopped. Nine coal wagons broke away and slid 400 meters to the creek. Reporters checked agency manifests.",
        1, id="en_para_both_generic_obs",
    ),
    pytest.param(
        "城区供水降压",
        "城区东片供水压力下降百分之三十五，停水持续三小时二十分钟，影响一千二百户。",
        "东区自来水水压跌去三成五，断水共两百分钟，波及1200家住户。",
        1, id="zh_para_han_pct_cheng",
    ),
    pytest.param(
        "新区图书馆延长晚间开放",
        "新区图书馆将闭馆时间往后延了九十分钟，阅览座位新增一百二十个，首周借阅量比上月提高两成五。",
        "该区公共图书中心每晚多开一个半小时。场内添了120张自习席位，开周图书外借人次较前月涨了25%。",
        1, id="zh_para_ratio_scale",
    ),
    pytest.param(
        "滨海冷链仓发生停电事故",
        "凌晨三点半，滨海冷链仓三条主线跳闸。库内温度升至14摄氏度，面积约1800平方米的冻品区受影响，备用机组耗油约450升，修复耗费六十五万元。",
        "清晨停电波及该海边冷冻库的三条供电干线。制冷室气温爬到14℃，涉及一千八百平米的存储区；应急发电烧掉450L柴油，抢修支出650000元。",
        1, id="zh_para_unlisted_units",
    ),
    pytest.param(
        "南环快速路早高峰拥堵",
        "据市政公告，南环快速路全长十二公里，设八个出入口，限速每小时八十公里。上午七点四十，记者在第三出口看到两辆货车追尾占用中间车道，排队车辆超过两百米。",
        "市政公告称，南环快速路总长12千米、共8处闸道、最高车速80公里。下午五点十分，我们调阅养护台账发现雨后井盖松动，封闭最外侧车道四十分钟。",
        2, id="zh_indep_bg_1",
    ),
    pytest.param(
        "Westbridge closed during storm",
        "Westbridge spans 2.4 kilometers with 4 lanes and a 60 km/h limit. Standing near the north toll booth, I counted 18 freight rigs parked along the shoulder awaiting clearance.",
        "Westbridge spans 2.4 km with 4 traffic lanes and a 60 km/h limit. A night dispatcher phoned us to explain that ice sensors tripped twice before salt trucks reached the ramp.",
        2, id="en_indep_bg_1",
    ),
    pytest.param(
        "南环快速路早高峰拥堵",
        "南环快速路全长十二公里，设八个出入口，限速每小时八十公里。早七点五十，本报同事站在立交桥旁数到连续十二分钟只有九辆公交通过。",
        "南环快速路总长12千米、共8处闸道、最高车速80公里。我们电话联系了一位开早班的出租车师傅，他说自己绕行辅路多花了二十五分钟。",
        2, id="zh_indep_bg_2",
    ),
    pytest.param(
        "Depot delayed morning departures",
        "The depot dispatches 14 routes across 30 stops with a 15-minute headway. We timed 6 consecutive departures leaving 9 minutes late between 7:10 and 8:05.",
        "The depot dispatches 14 routes across 30 stops with a 15-minute headway. A driver we spoke to on break showed a printed roster lacking two relief operators.",
        2, id="en_indep_bg_2",
    ),
    pytest.param(
        "Regional water main ruptured",
        "A burst pipe spilled 2.5 million liters across four city blocks, cutting pressure for twelve thousand households while crews spent thirty-six hours welding the cracked steel seam at 4 degrees Celsius.",
        "Flooding from the broken trunk line released 2,500,000 L through 4 downtown blocks. Over 12,000 homes lost tap pressure; repair teams worked 1.5 days fixing the steel joint in 4°C weather.",
        1, id="en_para_units_scale",
    ),
    pytest.param(
        "社区食堂改造完成",
        "社区食堂改造耗时四十五天，总预算六十五万元，面积三百平方米。",
        "该长者饭堂翻新共花1.5个月，投入650000元，覆盖300㎡。",
        1, id="zh_para_money_units",
    ),
    pytest.param(
        "Clinic vaccine fridge failed",
        "Inspectors examined maintenance sheets showing the cooling cabinet warmed to 11 degrees overnight, spoiling four hundred vials before dawn.",
        "Reporters audited service logs indicating the storage unit climbed to 11°C after midnight, ruining 400 doses prior to sunrise.",
        1, id="en_para_fake_obs_bypass",
    ),
    pytest.param(
        "老街排水泵站故障",
        "运维人员巡检时发现两号水泵轴承卡死，值班班长告诉同事抢修队直到上午九点才接到通知，低洼路段积水持续四小时。",
        "抢修工到场排查后得知二号抽水机转轴抱死，现场负责人向媒体透露维修组拖到早九点方才收到指令，街口滞水达二百四十分钟。",
        1, id="zh_para_copied_obs_bypass",
    ),
    pytest.param(
        "Harbor ferry suspended operations",
        "The municipal ferry halted crossings after smoke filled the engine room. Commuters waited on the concrete pier while harbor tugboats guided the vessel back to berth.",
        "City boat service paused following vapor inside the propulsion bay. Passengers lingered along the quay as local tow vessels steered the craft home to dock.",
        1, id="en_para_nonum_synonym",
    ),
    pytest.param(
        "Port delays",
        "The service paused for an outage. Commuters waited on the upper platform.",
        "Passengers lingered under umbrellas. The bus was halted outside the market.",
        2, id="common_transport_verbs_only",
    ),
    pytest.param(
        "A cargo inspection",
        "A radar sweep covered 11 degrees over the bay. The map included 400 grid squares.",
        "The warehouse stayed at 11°C overnight. Drivers unloaded 400 pallets of flour.",
        2, id="angle_is_not_temperature",
    ),
    pytest.param(
        "A delivery",
        "The room warmed to 11°F overnight, ruining 400 bottles.",
        "Water reached 11°C yesterday, spoiling 400 samples.",
        2, id="distinct_explicit_scales",
    ),
    pytest.param(
        "码头临时检查",
        "抽检船只的航速为六十公里/小时，油箱余量四百升，甲板面积三百平方米，外温十四摄氏度。",
        "A deck of 300 m² at 14°C carried 400 L aboard a vessel doing 60 km/h.",
        1, id="mixed_units",
    ),
    pytest.param(
        "码头临时检查",
        "抽检船只的航速为六十公里/小时，油箱余量四百升，甲板面积三百平方米，外温十四摄氏度。",
        "Beyond the 60 km marker staff recovered 400 kg of cargo worth 300 yuan over 14 hours.",
        2, id="incompatible_units",
    ),
])
def test_reviewed_claim_counts_independent_reports_not_rewrites(tmp_path, claim, left, right, expected):
    init_project(tmp_path, claim)
    sources, evidence = [], []
    for sid, body in zip(("east", "west"), (left, right)):
        sources.append({"id": sid, "title": sid, "url": f"https://{sid}.example/report", "quality": "good"})
        evidence.append({"source_id": sid, "id": "e-" + sid, "quote_or_paraphrase": body,
                         "support_direction": "supported"})
    imported = import_ai_research_result(tmp_path, {
        "sources": sources,
        "claims": [{"id": "c", "text": claim, "risk_level": "high", "evidence_ids": ["e-east", "e-west"]}],
        "evidence": evidence,
    })
    assert imported["counts"] == {"claims": 1, "sources": 2, "evidence": 2}
    cid = imported["imported_claims"][0]["id"]
    for item in imported["imported_evidence"]:
        assert GATE in audit_research_completeness(tmp_path)["blocking_gates"]
        assert item["status"] == "candidate"
        review_evidence(tmp_path, evidence_id=item["id"], status="verified", reviewer="synthetic-fixture")
    audit = audit_research_completeness(tmp_path)
    result = audit["source_independence"][cid]
    assert result["source_count"] == 2 and not result["excluded_evidence_ids"]
    assert result["support_count"] == result["family_count"] == expected
    assert sum(len(f["evidence_ids"]) for f in result["families"]) == 2
    assert left not in json.dumps(result, ensure_ascii=False)
    assert (GATE in audit["blocking_gates"]) == (expected == 1)
    assert export_final_answer(tmp_path)["exported"] is (expected == 2)
    assert (tmp_path / "exports/final-answer/final-answer.md").is_file() is (expected == 2)
