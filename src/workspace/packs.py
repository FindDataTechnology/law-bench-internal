"""法律领域扩展包：Skills 模板库、垂直行业包、企业合规自查清单。

纯静态数据 + 安装函数（写 ws_skills / ws_matters）。所有清单依据均为通用法律
要点（标注法律名称与若干常用条文），用于给审查运行提供结构化检查项，不构成
正式法律意见；具体条文引用以引证核验（authority_verify）与现行法为准。
"""

from __future__ import annotations

from typing import Any

from . import store


# ── Skills 模板库（Skills Builder 一键启用，可再编辑）────────────────────────

SKILL_TEMPLATES: list[dict[str, str]] = [
    {
        "key": "contract_risk",
        "name": "合同风险审查",
        "kind": "review_table",
        "description": "逐条检查合同主体、标的、价款、违约与争议解决，输出风险等级与修改建议。",
        "prompt": (
            "逐条检查：①主体资格与签约授权；②标的、价款、履行期限是否明确；"
            "③违约责任是否对等；④争议解决与管辖；⑤格式条款/免责条款是否尽到提示说明义务。"
            "每条给出风险等级（高/中/低）与具体修改建议。"
        ),
    },
    {
        "key": "liquidated_damages",
        "name": "违约金条款审查",
        "kind": "review_table",
        "description": "对照《民法典》第五百八十五条审查违约金比例、计算方式与上限。",
        "prompt": (
            "重点审查违约金比例、计算方式与上限是否合理；对照《中华人民共和国民法典》"
            "第五百八十五条判断是否过分高于损失；同时检查定金、赔偿损失条款是否重复。"
        ),
    },
    {
        "key": "labor_contract",
        "name": "劳动合同审查",
        "kind": "review_table",
        "description": "对照《劳动合同法》审查书面合同、试用期、解除补偿与竞业限制条款。",
        "prompt": (
            "对照《中华人民共和国劳动合同法》审查：①是否自用工之日起一个月内订立书面劳动合同"
            "（第十条）；②试用期期限与工资（第十九条、第二十条）；③解除与经济补偿（第四十七条）；"
            "④竞业限制补偿（第二十三条、第二十四条）；⑤社保与工伤条款。"
        ),
    },
    {
        "key": "privacy_compliance",
        "name": "个人信息合规审查",
        "kind": "review_table",
        "description": "对照《个人信息保护法》审查告知同意、最小必要、敏感信息与跨境提供。",
        "prompt": (
            "对照《中华人民共和国个人信息保护法》审查：告知同意（第十三条、第十四条）、"
            "最小必要（第六条）、敏感个人信息单独同意（第二十九条）、"
            "跨境提供（第三十八条、第三十九条）、个人权利响应机制。"
        ),
    },
    {
        "key": "loan_review",
        "name": "借贷合同审查",
        "kind": "review_table",
        "description": "审查借款用途、利率与综合费用上限、担保与违约条款。",
        "prompt": (
            "审查借款用途、利率与综合费用是否超过司法保护上限、担保方式与担保期间、"
            "还款与违约条款、格式条款效力。"
        ),
    },
    {
        "key": "evidence_check",
        "name": "证据与引证核查",
        "kind": "review_table",
        "description": "列出材料中的事实主张与法律引证，标注有依据/缺依据并给出补证清单。",
        "prompt": (
            "列出材料中所有事实主张与法律引证，标注哪些有材料支持、哪些缺乏依据"
            "（写「材料未见依据」），并给出应补充的证据清单。"
        ),
    },
]

# ── 垂直行业包（安装即建 Skills；也可一键按行业新建事项）─────────────────────

INDUSTRY_PACKS: list[dict[str, Any]] = [
    {
        "key": "construction",
        "name": "建筑工程施工",
        "description": "施工合同、分包、价款结算与工期索赔的审查模板与事项入口。",
        "causes": ["建设工程施工合同纠纷", "建设工程分包合同纠纷", "建设工程价款优先受偿权纠纷"],
        "questions": ["合同效力与资质", "工期与顺延", "工程价款与结算", "质量与保修", "违约责任"],
        "skills": [
            {
                "name": "施工合同审查",
                "kind": "review_table",
                "description": "对照民法典建设工程合同章审查资质、工期、价款、质量与违约条款。",
                "prompt": (
                    "对照《中华人民共和国民法典》建设工程合同章审查：①承包人资质与招投标程序"
                    "（《中华人民共和国招标投标法》第三条）；②工程范围、工期、价款与结算方式；"
                    "③工程质量与保修责任；④工期顺延与停窝工费用；⑤违约责任与解除条件。"
                ),
            },
            {
                "name": "工程价款结算审查",
                "kind": "review_table",
                "description": "审查计价方式、工程量确认、签证变更、已付款与质保金。",
                "prompt": (
                    "审查工程价款结算依据：合同约定计价方式、工程量确认、签证与变更、已付款项、"
                    "质保金；指出结算争议风险与应补证据。"
                ),
            },
            {
                "name": "工期索赔研究",
                "kind": "research",
                "description": "梳理工期顺延事由、索赔程序与证据清单。",
                "prompt": (
                    "研究工期顺延与索赔：梳理合同工期条款、开工/竣工日期、顺延事由"
                    "（不可抗力、发包人原因、设计变更）、索赔程序与期限，给出证据清单。"
                ),
            },
        ],
    },
    {
        "key": "ecommerce",
        "name": "电商零售",
        "description": "网络购物、产品质量、平台责任与广告宣传合规模板。",
        "causes": ["网络购物合同纠纷", "产品质量责任纠纷", "侵害消费者权益纠纷"],
        "questions": ["主体与信息披露", "商品质量与退换货", "价格与格式条款", "平台责任", "广告宣传合规"],
        "skills": [
            {
                "name": "电商合同审查",
                "kind": "review_table",
                "description": "审查平台/商家合同的主体、商品信息、退换货、责任限制与管辖。",
                "prompt": (
                    "审查电商合同：①经营者主体与信息披露（《中华人民共和国电子商务法》第十五条）；"
                    "②商品/服务质量与退换货；③价格与促销规则；④平台责任与责任限制条款；"
                    "⑤格式条款提示说明义务（《中华人民共和国民法典》第四百九十六条）。"
                ),
            },
            {
                "name": "广告用语审查",
                "kind": "review_table",
                "description": "对照《广告法》审查绝对化用语、虚假宣传与特殊品类限制。",
                "prompt": (
                    "对照《中华人民共和国广告法》审查宣传文案：①第九条禁止的绝对化用语；"
                    "②第二十八条虚假广告情形；③第十七条非医疗广告不得涉及疾病治疗功能；"
                    "④特殊品类（食品、化妆品、教育培训）的特别限制。"
                ),
            },
            {
                "name": "七日无理由退货合规",
                "kind": "review_table",
                "description": "对照《消费者权益保护法》第二十五条审查退换货规则。",
                "prompt": (
                    "对照《中华人民共和国消费者权益保护法》第二十五条审查退换货条款："
                    "不适用无理由退货的法定情形是否被不当扩大、退货时限与运费承担是否清晰、"
                    "告知是否显著。"
                ),
            },
        ],
    },
    {
        "key": "education",
        "name": "教育培训",
        "description": "培训合同、预付费退费、格式条款与未成年人保护的审查模板。",
        "causes": ["教育培训合同纠纷", "预付式消费纠纷"],
        "questions": ["办学与培训资质", "收费与退费", "格式条款效力", "广告宣传承诺", "未成年人保护"],
        "skills": [
            {
                "name": "培训合同审查",
                "kind": "review_table",
                "description": "审查培训资质、收费退费、课时安排与违约责任。",
                "prompt": (
                    "审查培训合同：①培训资质与师资披露；②收费、退费与转课规则是否公平；"
                    "③课时与服务标准是否明确；④违约责任是否对等；⑤格式条款提示说明义务。"
                ),
            },
            {
                "name": "预付费退费研究",
                "kind": "research",
                "description": "研究预付费退费规则与证据清单。",
                "prompt": (
                    "研究预付费培训退费：梳理收费凭证、合同退费条款、已上课时、"
                    "经营者违约或学员解约情形下的退费规则（《中华人民共和国消费者权益保护法》"
                    "第五十三条），列出应补证据。"
                ),
            },
        ],
    },
    {
        "key": "medical",
        "name": "医疗健康",
        "description": "知情同意、诊疗义务、病历管理与患者隐私的审查模板。",
        "causes": ["医疗损害责任纠纷", "医疗服务合同纠纷"],
        "questions": ["知情同意", "诊疗义务与过错", "病历管理", "药品器械合规", "患者隐私保护"],
        "skills": [
            {
                "name": "医疗服务合规审查",
                "kind": "review_table",
                "description": "对照《民法典》侵权责任编医疗损害责任章审查知情同意、病历与隐私。",
                "prompt": (
                    "对照《中华人民共和国民法典》侵权责任编医疗损害责任章审查："
                    "①知情同意与书面同意；②诊疗义务与过错；③病历填写与保管；"
                    "④药品/器械合规；⑤患者隐私与个人信息保护。"
                ),
            },
            {
                "name": "医疗损害责任研究",
                "kind": "research",
                "description": "研究医疗损害责任构成、举证与赔偿项目。",
                "prompt": (
                    "研究医疗损害责任：梳理诊疗经过、损害后果、过错与因果关系证据，"
                    "列出可主张的赔偿项目及对应依据，并检索相关裁判规则。"
                ),
            },
        ],
    },
    {
        "key": "hr",
        "name": "人力资源服务",
        "description": "劳动合同、员工手册、解除补偿与竞业限制的审查模板。",
        "causes": ["劳动争议", "劳务派遣纠纷", "竞业限制纠纷"],
        "questions": ["书面劳动合同", "薪酬与社保", "解除与补偿", "竞业限制", "工伤处理"],
        "skills": [
            {
                "name": "员工手册合规审查",
                "kind": "review_table",
                "description": "审查规章制度的合法性与民主程序、公示告知。",
                "prompt": (
                    "审查员工手册/规章制度：①内容是否违反法律（《中华人民共和国劳动合同法》"
                    "第四条）；②是否经民主程序制定；③是否公示或告知劳动者；"
                    "④考勤、奖惩、解除条款是否合理可执行。"
                ),
            },
            {
                "name": "劳动仲裁研究",
                "kind": "research",
                "description": "梳理劳动仲裁请求、时效、证据与程序要点。",
                "prompt": (
                    "研究劳动争议：梳理用工事实、争议焦点、仲裁请求与金额计算、"
                    "仲裁时效及证据清单（劳动合同、工资流水、考勤、社保记录）。"
                ),
            },
        ],
    },
    {
        "key": "finance",
        "name": "金融借贷",
        "description": "借贷合同、担保条款、利率上限与催收合规的审查模板。",
        "causes": ["民间借贷纠纷", "金融借款合同纠纷"],
        "questions": ["利率与费用上限", "担保效力", "格式条款", "催收合规", "合同效力"],
        "skills": [
            {
                "name": "担保条款审查",
                "kind": "review_table",
                "description": "审查保证/抵押/质押条款、担保范围与期间。",
                "prompt": (
                    "审查担保条款：①担保方式（保证/抵押/质押）与担保人资格；②担保范围与期间"
                    "（《中华人民共和国民法典》第六百九十二条、第六百九十三条）；③物权担保登记情况；"
                    "④公司对外担保的决议程序。"
                ),
            },
            {
                "name": "利率上限研究",
                "kind": "research",
                "description": "研究民间借贷/金融借款利率与综合费用上限及裁判规则。",
                "prompt": (
                    "研究借贷利率与综合费用上限：梳理合同利率、罚息、违约金及其他费用，"
                    "对照现行司法解释关于利率保护上限的规定，指出超出部分风险。"
                ),
            },
        ],
    },
]

# ── 企业合规自查清单（按模块生成事项 + 自带清单的审查 Skill）─────────────────

COMPLIANCE_MODULES: list[dict[str, Any]] = [
    {
        "key": "labor",
        "name": "劳动用工",
        "description": "书面合同、试用期、社保、解除补偿、工时加班与竞业限制。",
        "items": [
            {"title": "书面劳动合同", "requirement": "自用工之日起一个月内订立书面劳动合同，并交付劳动者一份。",
             "basis": "《中华人民共和国劳动合同法》第十条、第八十二条"},
            {"title": "试用期", "requirement": "试用期期限与工资符合法定上限，同一用人单位与同一劳动者只约定一次试用期。",
             "basis": "《中华人民共和国劳动合同法》第十九条、第二十条"},
            {"title": "社会保险", "requirement": "自用工之日起三十日内为劳动者办理社会保险登记并依法缴费。",
             "basis": "《中华人民共和国社会保险法》第五十八条"},
            {"title": "解除与补偿", "requirement": "解除劳动合同须有法定或约定依据，依法支付经济补偿或赔偿金。",
             "basis": "《中华人民共和国劳动合同法》第四十七条、第八十七条"},
            {"title": "工时与加班", "requirement": "遵守法定工时与加班时长限制，依法支付加班费。",
             "basis": "《中华人民共和国劳动法》第四十一条、第四十四条"},
            {"title": "竞业限制", "requirement": "竞业限制人员范围适当、期限不超过二年，并按月支付经济补偿。",
             "basis": "《中华人民共和国劳动合同法》第二十三条、第二十四条"},
        ],
    },
    {
        "key": "data",
        "name": "个人信息与数据合规",
        "description": "告知同意、最小必要、敏感信息、跨境提供与安全保护义务。",
        "items": [
            {"title": "告知同意", "requirement": "处理个人信息前以显著方式、清晰易懂的语言真实、准确、完整告知，并取得同意。",
             "basis": "《中华人民共和国个人信息保护法》第十三条、第十四条、第十七条"},
            {"title": "最小必要", "requirement": "处理个人信息限于实现处理目的的最小范围，不得过度收集。",
             "basis": "《中华人民共和国个人信息保护法》第六条"},
            {"title": "敏感个人信息", "requirement": "处理敏感个人信息取得单独同意，并具备特定目的和充分必要性。",
             "basis": "《中华人民共和国个人信息保护法》第二十八条、第二十九条"},
            {"title": "跨境提供", "requirement": "向境外提供个人信息须满足法定条件并履行告知、单独同意等义务。",
             "basis": "《中华人民共和国个人信息保护法》第三十八条、第三十九条"},
            {"title": "个人信息保护负责人", "requirement": "处理个人信息达到规定数量的处理者应指定个人信息保护负责人并公开联系方式。",
             "basis": "《中华人民共和国个人信息保护法》第五十二条"},
            {"title": "数据安全保护义务", "requirement": "建立数据安全管理制度，采取加密、备份、权限控制等安全措施。",
             "basis": "《中华人民共和国数据安全法》第二十七条；《中华人民共和国网络安全法》第二十一条"},
        ],
    },
    {
        "key": "contract",
        "name": "合同管理",
        "description": "主体资格、必备条款、格式条款提示说明、违约责任与争议解决。",
        "items": [
            {"title": "主体资格与授权", "requirement": "核实对方主体资格、履约能力及签约人授权，留存营业执照与授权文件。",
             "basis": "《中华人民共和国民法典》第一百四十三条"},
            {"title": "合同必备条款", "requirement": "合同载明当事人、标的、数量、质量、价款、履行期限地点方式、违约责任与争议解决。",
             "basis": "《中华人民共和国民法典》第四百七十条"},
            {"title": "格式条款提示说明", "requirement": "免除或减轻己方责任等与对方有重大利害关系的格式条款须提示并说明。",
             "basis": "《中华人民共和国民法典》第四百九十六条"},
            {"title": "违约责任", "requirement": "明确违约情形与责任承担方式（继续履行、补救、赔偿损失、违约金）。",
             "basis": "《中华人民共和国民法典》第五百七十七条、第五百八十五条"},
            {"title": "争议解决与档案", "requirement": "约定明确的争议解决方式与管辖，合同原件与履行凭证归档留存。",
             "basis": "《中华人民共和国民事诉讼法》第三十五条"},
        ],
    },
    {
        "key": "anticorruption",
        "name": "反商业贿赂与廉洁",
        "description": "禁止商业贿赂、礼品招待合规、招投标合规与举报机制。",
        "items": [
            {"title": "禁止商业贿赂", "requirement": "不得采用财物或其他手段贿赂交易相对方工作人员、受委托单位或个人以谋取交易机会或竞争优势。",
             "basis": "《中华人民共和国反不正当竞争法》第七条"},
            {"title": "刑事红线", "requirement": "员工不得利用职务便利索取或收受他人财物为他人谋取利益，防范非国家工作人员受贿风险。",
             "basis": "《中华人民共和国刑法》第一百六十三条、第一百六十四条"},
            {"title": "招投标合规", "requirement": "不得相互串通投标报价，不得排挤其他投标人的公平竞争。",
             "basis": "《中华人民共和国招标投标法》第三十二条"},
            {"title": "礼品招待制度", "requirement": "建立礼品、招待、折扣佣金的审批与登记制度，留存书面记录。",
             "basis": "《中华人民共和国反不正当竞争法》第七条（明示并如实入账）"},
            {"title": "举报与问责", "requirement": "建立畅通的举报渠道、调查流程与责任追究机制。",
             "basis": "内部合规制度要求"},
        ],
    },
    {
        "key": "ip",
        "name": "知识产权",
        "description": "商标注册、专利权属、著作权与商业秘密保护。",
        "items": [
            {"title": "商标注册与使用", "requirement": "使用的商标经核准注册或取得授权，避免与他人注册商标相同或近似。",
             "basis": "《中华人民共和国商标法》第三条、第五十七条"},
            {"title": "专利权保护", "requirement": "发明创造及时申请专利或评估保护方式，未经许可不得实施他人专利。",
             "basis": "《中华人民共和国专利法》第十一条"},
            {"title": "职务作品与职务发明", "requirement": "明确职务作品、职务发明的权属与奖励报酬安排。",
             "basis": "《中华人民共和国专利法》第六条；《中华人民共和国著作权法》第十八条"},
            {"title": "商业秘密保护", "requirement": "对技术信息与经营信息采取保密措施，与涉密人员签订保密协议。",
             "basis": "《中华人民共和国反不正当竞争法》第九条"},
        ],
    },
    {
        "key": "advertising",
        "name": "广告与消费者权益",
        "description": "广告用语、虚假宣传、知情权与七日无理由退货。",
        "items": [
            {"title": "广告禁用情形", "requirement": "广告不得使用「国家级」「最高级」「最佳」等绝对化用语。",
             "basis": "《中华人民共和国广告法》第九条"},
            {"title": "虚假广告", "requirement": "不得对商品性能、功能、质量、销售状况等作虚假或引人误解的宣传。",
             "basis": "《中华人民共和国广告法》第二十八条"},
            {"title": "消费者知情权", "requirement": "向消费者提供商品/服务的真实、全面信息，不得作虚假或引人误解的宣传。",
             "basis": "《中华人民共和国消费者权益保护法》第八条、第二十条"},
            {"title": "七日无理由退货", "requirement": "网络等方式销售的商品原则上适用七日无理由退货，不得不当扩大除外情形。",
             "basis": "《中华人民共和国消费者权益保护法》第二十五条"},
        ],
    },
]


def get_pack(key: str) -> dict[str, Any] | None:
    return next((p for p in INDUSTRY_PACKS if p["key"] == key), None)


def get_compliance_module(key: str) -> dict[str, Any] | None:
    return next((m for m in COMPLIANCE_MODULES if m["key"] == key), None)


def get_skill_template(key: str) -> dict[str, str] | None:
    return next((t for t in SKILL_TEMPLATES if t["key"] == key), None)


def _install_skills(db: Any, owner: str, skills: list[dict[str, Any]]) -> dict[str, Any]:
    existing = {s["name"] for s in store.list_skills(db, owner) if s["owner"] == owner}
    installed: list[dict[str, Any]] = []
    skipped: list[str] = []
    for item in skills:
        if item["name"] in existing:
            skipped.append(item["name"])
            continue
        installed.append(
            store.create_skill(
                db,
                owner,
                name=item["name"],
                description=item.get("description"),
                kind=item.get("kind") or "review_table",
                prompt=item["prompt"],
                shared=False,
            )
        )
    return {"installed": installed, "skipped": skipped}


def install_skill_template(db: Any, owner: str, template_key: str) -> dict[str, Any] | None:
    tpl = get_skill_template(template_key)
    if tpl is None:
        return None
    res = _install_skills(db, owner, [tpl])
    return {"template": tpl, **res}


def install_pack(db: Any, owner: str, pack_key: str) -> dict[str, Any] | None:
    pack = get_pack(pack_key)
    if pack is None:
        return None
    res = _install_skills(db, owner, pack["skills"])
    return {"pack": pack, **res}


def create_pack_matter(db: Any, owner: str, pack_key: str, title: str | None = None) -> dict[str, Any] | None:
    pack = get_pack(pack_key)
    if pack is None:
        return None
    name = (title or "").strip() or f"{pack['name']}·新事项"
    return store.create_matter(db, owner, name, cause=pack["causes"][0])


def create_compliance_matter(
    db: Any, owner: str, module_key: str, title: str | None = None
) -> dict[str, Any] | None:
    mod = get_compliance_module(module_key)
    if mod is None:
        return None
    matter = store.create_matter(
        db, owner, (title or "").strip() or f"合规自查·{mod['name']}", cause=f"合规自查·{mod['name']}"
    )
    lines = [
        f"按以下合规清单逐项审查材料，逐项给出「符合 / 不符合 / 材料不足」与依据，并给整改建议："
    ]
    for i, it in enumerate(mod["items"], 1):
        lines.append(f"{i}. {it['title']}：{it['requirement']}（依据：{it['basis']}）")
    skill = store.create_skill(
        db,
        owner,
        name=f"合规自查·{mod['name']}",
        description=f"{mod['name']} 合规自查清单（{len(mod['items'])} 项）",
        kind="review_table",
        prompt="\n".join(lines),
        shared=False,
    )
    return {"matter": matter, "skill": skill}