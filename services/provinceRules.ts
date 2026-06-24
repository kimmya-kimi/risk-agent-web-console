import type { Province, RuleVersion } from "@/types";

export interface ProvinceRuleOption {
  rule_id: string;
  label: RuleVersion;
}

const AUTO_RULE: ProvinceRuleOption = {
  rule_id: "auto",
  label: "自动择优"
};

const PROVINCE_RULES: Record<Province, ProvinceRuleOption[]> = {
  宁夏: [
    AUTO_RULE,
    { rule_id: "A", label: "A 同月+节假日分开+竞价空间优先" },
    { rule_id: "B", label: "B 同季+竞价空间优先" },
    { rule_id: "C", label: "C 近90天+竞价空间" },
    { rule_id: "D", label: "D 同月+新能源优先" },
    { rule_id: "E", label: "E 近90天+ENS气象相似" },
    { rule_id: "E1", label: "E1 近90天+ENS气象相似-严格" },
    { rule_id: "E2", label: "E2 近90天+ENS气象相似-中等" },
    { rule_id: "E3", label: "E3 近90天+ENS气象相似-宽松" }
  ],
  山东: [
    AUTO_RULE,
    { rule_id: "A", label: "A 山东：同月+节假日分开+竞价空间优先" },
    { rule_id: "B", label: "B 山东：同季+竞价空间优先" },
    { rule_id: "C", label: "C 山东：近90天+竞价空间" },
    { rule_id: "D", label: "D 山东：同月+新能源优先" },
    { rule_id: "E", label: "E 山东：近90天+ENS气象相似" },
    { rule_id: "E1", label: "E1 山东：近90天+ENS气象相似-严格" },
    { rule_id: "E2", label: "E2 山东：近90天+ENS气象相似-中等" },
    { rule_id: "E3", label: "E3 山东：近90天+ENS气象相似-宽松" },
    { rule_id: "F", label: "F 山东：同年+直调公用火电出清+竞价空间" }
  ],
  甘肃: [
    AUTO_RULE,
    { rule_id: "A", label: "A 甘肃：同季+竞价空间优先" },
    { rule_id: "B", label: "B 甘肃：同月+竞价空间优先" },
    { rule_id: "C", label: "C 甘肃：近90天+竞价空间" },
    { rule_id: "D", label: "D 甘肃：同季+新能源优先" },
    { rule_id: "E", label: "E 甘肃：近90天+ENS气象相似" },
    { rule_id: "E1", label: "E1 甘肃：近90天+ENS气象相似-严格" },
    { rule_id: "E2", label: "E2 甘肃：近90天+ENS气象相似-中等" },
    { rule_id: "E3", label: "E3 甘肃：近90天+ENS气象相似-宽松" }
  ],
  河北南网: [
    AUTO_RULE,
    { rule_id: "A", label: "A 河北南网：同月+节假日分开+竞价空间优先" },
    { rule_id: "B", label: "B 河北南网：同季+竞价空间优先" },
    { rule_id: "C", label: "C 河北南网：近90天+竞价空间" },
    { rule_id: "D", label: "D 河北南网：同月+新能源优先" },
    { rule_id: "E", label: "E 河北南网：近90天+ENS气象相似" },
    { rule_id: "E1", label: "E1 河北南网：近90天+ENS气象相似-严格" },
    { rule_id: "E2", label: "E2 河北南网：近90天+ENS气象相似-中等" },
    { rule_id: "E3", label: "E3 河北南网：近90天+ENS气象相似-宽松" }
  ],
  新疆: [
    AUTO_RULE,
    { rule_id: "A", label: "A 新疆：同月+竞价空间优先" },
    { rule_id: "B", label: "B 新疆：同季+竞价空间优先" },
    { rule_id: "C", label: "C 新疆：近90天+竞价空间" },
    { rule_id: "D", label: "D 新疆：同月+新能源优先" },
    { rule_id: "E", label: "E 新疆：近90天+ENS气象相似" },
    { rule_id: "E1", label: "E1 新疆：近90天+ENS气象相似-严格" },
    { rule_id: "E2", label: "E2 新疆：近90天+ENS气象相似-中等" },
    { rule_id: "E3", label: "E3 新疆：近90天+ENS气象相似-宽松" }
  ]
};

export function getRuleOptionsForProvince(province: Province) {
  return PROVINCE_RULES[province] ?? PROVINCE_RULES["宁夏"];
}

export function getDefaultRuleForProvince(province: Province): RuleVersion {
  return getRuleOptionsForProvince(province)[0].label;
}

export function isRuleAllowedForProvince(province: Province, ruleVersion: RuleVersion) {
  return getRuleOptionsForProvince(province).some((rule) => rule.label === ruleVersion);
}

export function toApiRuleVersion(ruleVersion: string) {
  return ruleVersion === AUTO_RULE.label ? "auto" : ruleVersion;
}

export function getCandidateRuleIds(province: Province) {
  return getRuleOptionsForProvince(province)
    .map((rule) => rule.rule_id)
    .filter((ruleId) => ruleId !== "auto");
}
