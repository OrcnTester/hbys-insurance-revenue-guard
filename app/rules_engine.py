import json
from pathlib import Path

RULES_PATH = Path(__file__).parent / "config" / "insurance_rules.json"

def load_rules():
    with open(RULES_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

def get_rules_for_company(company_name: str):
    rules = load_rules()
    return rules.get(company_name, {})