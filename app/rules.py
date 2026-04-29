from .schemas import ValidateInsuranceRequest, RiskFlagOut
from .rules_engine import get_rules_for_company

CRITICAL = "critical"
WARNING = "warning"
INFO = "info"

# MVP: insurance coverage matrix. Later this can move to DB or an admin screen.
COVERAGE_MATRIX = {
    "Allianz": {
        "MR": {"covered": True, "max_amount": 3500, "required_document": "doctor_report"},
        "BT": {"covered": True, "max_amount": 2500, "required_document": "doctor_report"},
        "FTR": {"covered": True, "max_amount": 1200, "required_document": "approval_form"},
        "EST": {"covered": False, "max_amount": None, "required_document": None},
    },
    "Acibadem": {
        "MR": {"covered": True, "max_amount": 3200, "required_document": "doctor_report"},
        "BT": {"covered": True, "max_amount": 2200, "required_document": "doctor_report"},
        "FTR": {"covered": True, "max_amount": 900, "required_document": "approval_form"},
        "EST": {"covered": False, "max_amount": None, "required_document": None},
    },
}

def validate_case(payload: ValidateInsuranceRequest) -> tuple[list[RiskFlagOut], float]:
    flags: list[RiskFlagOut] = []
    invoice_codes = {item.procedure_code for item in payload.invoice_items}
    invoice_total = sum(item.amount for item in payload.invoice_items)
    missing_revenue = 0.0
    uploaded_docs = {doc.document_type for doc in payload.documents}
    company_rules = get_rules_for_company(payload.insurance_company)

    # fallback (çok önemli)
    if not company_rules:
            company_rules = COVERAGE_MATRIX.get(payload.insurance_company, {})

    for proc in payload.procedures:
        rule = company_rules.get(proc.code)

        # Rule 1: performed procedure but not billed.
        if proc.code not in invoice_codes and not proc.is_package_included:
            missing_revenue += proc.amount
            flags.append(RiskFlagOut(
                severity=CRITICAL,
                flag_type="missing_invoice_item",
                message=f"{proc.code} - {proc.name} işlemi yapılmış ancak faturada yok.",
                suggested_action="Fatura kesilmeden önce ilgili işlem kalemini kontrol edin ve gerekiyorsa faturaya ekleyin.",
            ))

        # Rule 2: coverage check.
        if rule and rule.get("covered") is False:
            flags.append(RiskFlagOut(
                severity=WARNING,
                flag_type="not_covered_by_insurance",
                message=f"{proc.code} - {proc.name} ilgili sigorta kapsamında görünmüyor.",
                suggested_action="Hasta/hasta hizmetleri ile kapsam dışı işlem onayını ve ücretlendirme bilgisini doğrulayın.",
            ))

        # Rule 3: max amount check.
        max_amount = rule.get("max_amount") if rule else None
        if max_amount is not None and proc.amount > max_amount:
            flags.append(RiskFlagOut(
                severity=WARNING,
                flag_type="amount_exceeds_policy_limit",
                message=f"{proc.code} işlem tutarı poliçe/kurum limitini aşıyor. Tutar: {proc.amount}, Limit: {max_amount}",
                suggested_action="Anlaşma fiyatı, paket kapsamı ve hasta farkı gerekliliğini kontrol edin.",
            ))

        # Rule 4: document check from procedure or insurance rule.
        required_doc = proc.requires_document or (rule.get("required_document") if rule else None)
        if required_doc and required_doc not in uploaded_docs:
            flags.append(RiskFlagOut(
                severity=CRITICAL,
                flag_type="missing_required_document",
                message=f"{proc.code} işlemi için gerekli belge eksik: {required_doc}",
                suggested_action="Fatura gönderimi öncesi ilgili rapor/onam/approval dokümanını ekleyin.",
            ))

    # Rule 5: total insurance limit check.
    if payload.insurance_limit and invoice_total > payload.insurance_limit:
        flags.append(RiskFlagOut(
            severity=WARNING,
            flag_type="case_limit_exceeded",
            message=f"Toplam fatura tutarı sigorta limitini aşıyor. Fatura: {invoice_total}, Limit: {payload.insurance_limit}",
            suggested_action="Limit aşımı için hasta farkı, kurum onayı veya revizyon gerekliliğini kontrol edin.",
        ))

    if not flags:
        flags.append(RiskFlagOut(
            severity=INFO,
            flag_type="ready_for_invoice",
            message="Fatura öncesi temel kontrollerde risk bulunmadı.",
            suggested_action="Standart faturalandırma akışı ile devam edilebilir.",
        ))

    return flags, missing_revenue
