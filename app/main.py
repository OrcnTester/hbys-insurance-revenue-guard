from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session
from .database import Base, engine, get_db
from .models import InsuranceCompany, PatientCase, ProcedureDone, InvoiceItem, Document, RiskFlag
from .rules import validate_case
from .schemas import DailySummary, ValidateInsuranceRequest, ValidateInsuranceResponse
from datetime import datetime

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="HBYS Insurance Revenue Guard",
    description="Private insurance invoice validation and revenue leakage detection MVP.",
    version="0.1.0",
)

def format_tl(amount: float) -> str:
    return f"{amount:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

@app.get("/health")
def health():
    return {"status": "ok", "service": "hbys-insurance-revenue-guard"}

@app.post("/validate/insurance", response_model=ValidateInsuranceResponse)
def validate_insurance(payload: ValidateInsuranceRequest, db: Session = Depends(get_db)):
    company = db.query(InsuranceCompany).filter(InsuranceCompany.name == payload.insurance_company).first()
    if not company:
        company = InsuranceCompany(name=payload.insurance_company)
        db.add(company)
        db.flush()

    case = PatientCase(
        patient_no=payload.patient_no,
        patient_name=payload.patient_name,
        encounter_no=payload.encounter_no,
        insurance_company_id=company.id,
        package_name=payload.package_name,
        insurance_limit=payload.insurance_limit,
    )
    db.add(case)
    db.flush()

    for proc in payload.procedures:
        db.add(ProcedureDone(case_id=case.id, **proc.model_dump()))
    for item in payload.invoice_items:
        db.add(InvoiceItem(case_id=case.id, **item.model_dump()))
    for doc in payload.documents:
        db.add(Document(case_id=case.id, **doc.model_dump()))

    flags, missing_revenue = validate_case(payload)
    for flag in flags:
        db.add(RiskFlag(case_id=case.id, **flag.model_dump()))

    db.commit()

    total_procedure_amount = sum(p.amount for p in payload.procedures)
    total_invoice_amount = sum(i.amount for i in payload.invoice_items)
    status = "ready" if all(f.severity == "info" for f in flags) else "review_required"

    return ValidateInsuranceResponse(
        status=status,
        encounter_no=payload.encounter_no,
        total_procedure_amount=total_procedure_amount,
        total_invoice_amount=total_invoice_amount,
        potential_missing_revenue=missing_revenue,
        flags=flags,
    )

@app.get("/reconciliation/daily", response_model=DailySummary)
def daily_summary(db: Session = Depends(get_db)):
    total_cases = db.query(PatientCase).count()
    total_flags = db.query(RiskFlag).filter(RiskFlag.severity != "info").count()
    flagged_case_ids = {row[0] for row in db.query(RiskFlag.case_id).filter(RiskFlag.severity != "info").all()}

    # MVP calculation: sum missing_invoice_item messages cannot be reliably parsed from DB,
    # so we estimate from procedures not present in invoice items.
    missing_revenue = 0.0
    for case in db.query(PatientCase).all():
        invoice_codes = {item.procedure_code for item in case.invoice_items}
        for proc in case.procedures:
            if proc.code not in invoice_codes and not proc.is_package_included:
                missing_revenue += proc.amount

    return DailySummary(
        total_cases=total_cases,
        flagged_cases=len(flagged_case_ids),
        total_flags=total_flags,
        potential_missing_revenue=missing_revenue,
    )

@app.get("/flags")
def list_flags(db: Session = Depends(get_db)):
    rows = db.query(RiskFlag).order_by(RiskFlag.created_at.desc()).limit(100).all()
    return [
        {
            "case_id": row.case_id,
            "severity": row.severity,
            "flag_type": row.flag_type,
            "message": row.message,
            "suggested_action": row.suggested_action,
            "created_at": str(row.created_at),
        }
        for row in rows
    ]@app.get("/cases/{case_id}/action-summary")
def get_case_action_summary(case_id: int, db: Session = Depends(get_db)):
    """
    DB'den gerçek risk flag'leri alıp aksiyon özeti üretir
    """

    flags = db.query(RiskFlag).filter(RiskFlag.case_id == case_id).all()

    if not flags:
        return {
            "case_id": case_id,
            "status": "clear",
            "critical_count": 0,
            "warning_count": 0,
            "recommended_actions": []
        }

    critical_count = sum(1 for f in flags if f.severity == "critical")
    warning_count = sum(1 for f in flags if f.severity == "warning")

    if critical_count > 0:
        status = "needs_review"
    elif warning_count > 0:
        status = "warning"
    else:
        status = "clear"

    recommended_actions = []

    for f in flags:
        recommended_actions.append({
            "severity": f.severity,
            "type": f.flag_type,
            "message": f.message,
            "action": f.suggested_action,
        })

    return {
        "case_id": case_id,
        "status": status,
        "critical_count": critical_count,
        "warning_count": warning_count,
        "recommended_actions": recommended_actions,
    }
@app.get("/dashboard")
def get_dashboard():
    """
    Hasta Hizmetleri / Yönetim için genel risk dashboard özeti.
    MVP aşamasında örnek flag verisi üzerinden hesaplama yapılır.
    """

    flags = [
        {
            "case_id": 1,
            "severity": "warning",
            "flag_type": "amount_exceeds_policy_limit",
        },
        {
            "case_id": 1,
            "severity": "critical",
            "flag_type": "missing_invoice_item",
        },
        {
            "case_id": 1,
            "severity": "critical",
            "flag_type": "missing_required_document",
        },
        {
            "case_id": 1,
            "severity": "critical",
            "flag_type": "missing_invoice_item",
        },
        {
            "case_id": 1,
            "severity": "warning",
            "flag_type": "not_covered_by_insurance",
        },
    ]

    case_ids = set(flag["case_id"] for flag in flags)

    critical_flags = sum(1 for flag in flags if flag["severity"] == "critical")
    warning_flags = sum(1 for flag in flags if flag["severity"] == "warning")

    cases_with_critical = set(
        flag["case_id"] for flag in flags if flag["severity"] == "critical"
    )

    risk_counts = {}

    for flag in flags:
        flag_type = flag["flag_type"]

        if flag_type not in risk_counts:
            risk_counts[flag_type] = 0

        risk_counts[flag_type] += 1

    top_risks = sorted(
        risk_counts.items(),
        key=lambda item: item[1],
        reverse=True,
    )

    return {
        "total_cases": len(case_ids),
        "needs_review": len(cases_with_critical),
        "critical_flags": critical_flags,
        "warning_flags": warning_flags,
        "top_risks": [
            {
                "type": risk_type,
                "count": count,
            }
            for risk_type, count in top_risks
        ],
    }
@app.get("/cases")
def list_cases(db: Session = Depends(get_db)):
    """
    DB'deki gerçek hasta dosyalarını listeler.
    Hasta Hizmetleri için mini SaaS case ekranı.
    """

    cases = db.query(PatientCase).order_by(PatientCase.id.desc()).all()

    result = []

    for case in cases:
        flags = db.query(RiskFlag).filter(RiskFlag.case_id == case.id).all()
        case_insurance = case.insurance_company.name if case.insurance_company else "-"

        if insurance_filter and case_insurance != insurance_filter:
            continue

        critical_count = sum(1 for flag in flags if flag.severity == "critical")
        warning_count = sum(1 for flag in flags if flag.severity == "warning")
        score = critical_count * 3 + warning_count

        if critical_count > 0:
            status = "needs_review"
        elif warning_count > 0:
            status = "warning"
        else:
            status = "clear"

        result.append({
            "case_id": case.id,
            "patient_no": case.patient_no,
            "patient_name": case.patient_name,
            "encounter_no": case.encounter_no,
            "insurance": case.insurance_company.name if case.insurance_company else None,
            "package_name": case.package_name,
            "insurance_limit": case.insurance_limit,
            "critical_count": critical_count,
            "warning_count": warning_count,
            "status": status,
        })

    return result
@app.get("/cases/{case_id}")
def get_case_detail(case_id: int, db: Session = Depends(get_db)):
    """
    Hasta Hizmetleri için full case detail ekranı.
    Hasta, sigorta, işlem, fatura, belge ve risk bilgilerini tek yerde döndürür.
    """

    case = db.query(PatientCase).filter(PatientCase.id == case_id).first()

    if not case:
        return {
            "error": "case_not_found",
            "message": f"{case_id} numaralı case bulunamadı."
        }

    procedures = db.query(ProcedureDone).filter(ProcedureDone.case_id == case_id).all()
    invoice_items = db.query(InvoiceItem).filter(InvoiceItem.case_id == case_id).all()
    documents = db.query(Document).filter(Document.case_id == case_id).all()
    flags = db.query(RiskFlag).filter(RiskFlag.case_id == case_id).all()

    critical_count = sum(1 for flag in flags if flag.severity == "critical")
    warning_count = sum(1 for flag in flags if flag.severity == "warning")

    if critical_count > 0:
        status = "needs_review"
    elif warning_count > 0:
        status = "warning"
    else:
        status = "clear"

    return {
        "case": {
            "case_id": case.id,
            "patient_no": case.patient_no,
            "patient_name": case.patient_name,
            "encounter_no": case.encounter_no,
            "insurance": case.insurance_company.name if case.insurance_company else None,
            "package_name": case.package_name,
            "insurance_limit": case.insurance_limit,
            "status": status,
        },
        "summary": {
            "critical_count": critical_count,
            "warning_count": warning_count,
            "total_procedure_amount": sum(p.amount for p in procedures),
            "total_invoice_amount": sum(i.amount for i in invoice_items),
            "potential_missing_revenue": sum(
                p.amount
                for p in procedures
                if p.code not in {i.procedure_code for i in invoice_items}
                and not p.is_package_included
            ),
        },
        "procedures": [
            {
                "code": p.code,
                "name": p.name,
                "amount": p.amount,
                "is_package_included": p.is_package_included,
                "requires_document": p.requires_document,
            }
            for p in procedures
        ],
        "invoice_items": [
            {
                "procedure_code": i.procedure_code,
                "amount": i.amount,
            }
            for i in invoice_items
        ],
        "documents": [
            {
                "document_type": d.document_type,
            }
            for d in documents
        ],
        "flags": [
            {
                "severity": f.severity,
                "type": f.flag_type,
                "message": f.message,
                "suggested_action": f.suggested_action,
                "created_at": str(f.created_at),
            }
            for f in flags
        ],
    }
    
@app.get("/ui", response_class=HTMLResponse)
def insurance_revenue_guard_ui(request: Request, db: Session = Depends(get_db)):
    cases = db.query(PatientCase).order_by(PatientCase.id.desc()).all()

    today = datetime.utcnow().date()
    today_missing = 0

    only_risky = request.query_params.get("only_risky") == "true"
    insurance_filter = request.query_params.get("insurance")
    risk_filter = request.query_params.get("risk")

    total_cases = len(cases)
    total_critical = 0
    total_warning = 0
    total_missing_revenue = 0

    risk_counts = {}

    for case in cases:
        flags = db.query(RiskFlag).filter(RiskFlag.case_id == case.id).all()
        for f in flags:
            risk_counts[f.flag_type] = risk_counts.get(f.flag_type, 0) + 1

    top_risks = sorted(risk_counts.items(), key=lambda x: x[1], reverse=True)[:3]
    top_risks_html = "".join(
        [
            f'<div>• <a href="/ui?risk={risk_type}">{risk_type} ({count})</a></div>'
        for risk_type, count in top_risks
        ]
    )

    rows = ""
    case_rows = []
    
    for case in cases:
            flags = db.query(RiskFlag).filter(RiskFlag.case_id == case.id).all()
            case_insurance = case.insurance_company.name if case.insurance_company else "-"
            
            if risk_filter and not any(f.flag_type == risk_filter for f in flags):
                continue

            procedures = db.query(ProcedureDone).filter(ProcedureDone.case_id == case.id).all()
            invoice_items = db.query(InvoiceItem).filter(InvoiceItem.case_id == case.id).all()

            invoice_codes = {i.procedure_code for i in invoice_items}

            case_missing_revenue = sum(
                p.amount
                for p in procedures
                if p.code not in invoice_codes
                and not p.is_package_included
            )

            if case.created_at and case.created_at.date() == today:
                today_missing += case_missing_revenue

            if insurance_filter and case_insurance != insurance_filter:
                continue

            critical_count = sum(1 for flag in flags if flag.severity == "critical")
            warning_count = sum(1 for flag in flags if flag.severity == "warning")
            score = critical_count * 3 + warning_count

            if only_risky and critical_count == 0 and warning_count == 0:
                continue

            total_missing_revenue += case_missing_revenue
            total_critical += critical_count
            total_warning += warning_count

            revenue_class = "revenue" if case_missing_revenue > 0 else "clear"

            if critical_count > 0:
                status = "needs_review"
            elif warning_count > 0:
                status = "warning"
            else:
                status = "clear"

            status_text = (
                "İncelenmeli"
                if status == "needs_review"
                else "Uyarı"
                if status == "warning"
                else "Temiz"
            )

            case_rows.append({
                "score": score,
                "row": f"""
            
                <tr>
                    <td>{case.id}</td>
                    <td>{case.patient_name}</td>
                    <td>{case.encounter_no}</td>
                    <td>{case_insurance}</td>
                    <td>{critical_count}</td>
                    <td>{warning_count}</td>
                    <td>{score}</td>
                    <td class="{revenue_class}">{format_tl(case_missing_revenue)} TL</td>
                    <td><span class="badge {status}">{status_text}</span></td>
                    <td><a href="/cases/{case.id}/view" target="_blank">🔍 İncele</a></td>
                </tr>
                """
            })

    case_rows = sorted(case_rows, key=lambda x: x["score"], reverse=True)
    rows = "".join([item["row"] for item in case_rows])

    html = f"""
    <!DOCTYPE html>
    <html lang="tr">
    <head>
        <meta charset="UTF-8">
        <title>HBYS Insurance Revenue Guard</title>
        <style>
            body {{
                font-family: Arial, sans-serif;
                background: #f4f6f8;
                margin: 0;
                padding: 24px;
                color: #1f2937;
            }}
            .container {{
                max-width: 1200px;
                margin: auto;
            }}
            h1 {{
                margin-bottom: 4px;
            }}
            .subtitle {{
                color: #6b7280;
                margin-bottom: 24px;
            }}
            .cards {{
                display: grid;
                grid-template-columns: repeat(4, 1fr);
                gap: 16px;
                margin-bottom: 24px;
            }}
            .card {{
                background: white;
                padding: 20px;
                border-radius: 12px;
                box-shadow: 0 4px 12px rgba(0,0,0,0.06);
            }}
            .card-title {{
                color: #6b7280;
                font-size: 14px;
            }}
            .card-value {{
                font-size: 32px;
                font-weight: bold;
                margin-top: 8px;
            }}
            table {{
                width: 100%;
                border-collapse: collapse;
                background: white;
                border-radius: 12px;
                overflow: hidden;
                box-shadow: 0 4px 12px rgba(0,0,0,0.06);
            }}
            th, td {{
                padding: 14px;
                border-bottom: 1px solid #e5e7eb;
                text-align: left;
            }}
            th {{
                background: #111827;
                color: white;
            }}
            .badge {{
                padding: 6px 10px;
                border-radius: 999px;
                font-size: 12px;
                font-weight: bold;
            }}
            .needs_review {{
                background: #fee2e2;
                color: #991b1b;
            }}
            .warning {{
                background: #fef3c7;
                color: #92400e;
            }}
            .clear {{
                background: #dcfce7;
                color: #166534;
                font-weight: bold;
            }}
            .revenue {{
                color: #b91c1c;
                font-weight: bold;
            }}
            .revenue::after {{
                content: " 💸";
            }}
            a {{
                color: #2563eb;
                text-decoration: none;
                font-weight: bold;
            }}
        </style>
    </head>
    <body>
        <div class="container">
            <h1>💰 Revenue Risk Panel</h1>
            <div class="subtitle">Özel sigorta gelir doğrulama ve risk izleme paneli</div>

            <div style="margin-bottom:20px">
                <a href="/ui?only_risky=true">⚠️ Sadece Riskli Dosyalar</a>
                &nbsp; | &nbsp;
                <a href="/ui?insurance=Allianz">🏢 Allianz</a>
                &nbsp; | &nbsp;
                <a href="/ui?insurance=Axa">🏢 Axa</a>
                &nbsp; | &nbsp;
                <a href="/ui">🔄 Tümünü Göster</a>
            </div>

            <div class="cards">
                <div class="card">
                    <div class="card-title">Toplam Dosya</div>
                    <div class="card-value">{total_cases}</div>
                </div>
                <div class="card">
                    <div class="card-title">Kritik Risk</div>
                    <div class="card-value">{total_critical}</div>
                </div>
                <div class="card">
                    <div class="card-title">Uyarı</div>
                    <div class="card-value">{total_warning}</div>
                </div>
                <div class="card" style="border-left:6px solid #dc2626">
                    <div class="card-title">Potansiyel Kaçan Gelir</div>
                    <div class="card-value" style="color:#dc2626">
                        {format_tl(total_missing_revenue)} TL
                    </div>
                </div>
                <div class="card" style="margin-bottom:20px">
                    <div class="card-title">En Sık Riskler</div>
                    <div style="margin-top:8px">
                        {top_risks_html}
                    </div>
                </div>
                <div class="card">
                    <div class="card-title">Bugün Kaçan Gelir</div>
                    <div class="card-value" style="color:#dc2626">
                        {format_tl(today_missing)} TL
                    </div>
                </div>
            </div>

            <table>
                <thead>
                    <tr>
                        <th>Case ID</th>
                        <th>Hasta</th>
                        <th>Protokol</th>
                        <th>Sigorta</th>
                        <th>Kritik</th>
                        <th>Uyarı</th>
                        <th>Risk Skor</th>
                        <th>Kaçan Gelir</th>
                        <th>Durum</th>
                        <th>Detay</th>
                    </tr>
                </thead>
                <tbody>
                    {rows}
                </tbody>
            </table>
        </div>
    </body>
    </html>
    """

    return html

@app.get("/cases/{case_id}/view", response_class=HTMLResponse)
def case_detail_view(case_id: int, db: Session = Depends(get_db)):

    case = db.query(PatientCase).filter(PatientCase.id == case_id).first()
    if not case:
        return "<h1>Case not found</h1>"

    procedures = db.query(ProcedureDone).filter(ProcedureDone.case_id == case_id).all()
    invoice_items = db.query(InvoiceItem).filter(InvoiceItem.case_id == case_id).all()
    flags = db.query(RiskFlag).filter(RiskFlag.case_id == case_id).all()

    critical_count = sum(1 for f in flags if f.severity == "critical")
    warning_count = sum(1 for f in flags if f.severity == "warning")

    invoice_codes = {i.procedure_code for i in invoice_items}

    missing_revenue = sum(
        p.amount
        for p in procedures
        if p.code not in invoice_codes
        and not p.is_package_included
    )

    # Procedures HTML
    proc_rows = ""
    for p in procedures:
        proc_rows += f"""
        <tr>
            <td>{p.code}</td>
            <td>{p.name}</td>
            <td>{p.amount}</td>
        </tr>
        """

    # Invoice HTML
    inv_rows = ""
    for i in invoice_items:
        inv_rows += f"""
        <tr>
            <td>{i.procedure_code}</td>
            <td>{i.amount}</td>
        </tr>
        """

    # Flags HTML
    flag_rows = ""
    for f in flags:
        icon = "🔴" if f.severity == "critical" else "🟠"
        risk_class = "risk-critical" if f.severity == "critical" else "risk-warning"
        priority = "🔥 ACİL" if f.severity == "critical" else "⚠️ Kontrol"

        flag_rows += f"""
        <div class="risk-card {risk_class}">
            <div class="risk-title">{priority} — {icon} {f.flag_type}</div>
            <div>{f.message}</div>
            <div class="risk-action">{f.suggested_action}</div>
        </div>
        """

    return f"""
    <html>
    <head>
        <title>Case Detail</title>
        <style>
            body {{
                font-family: Arial, sans-serif;
                background:#f4f6f8;
                padding:24px;
                color:#1f2937;
            }}
            .container {{
                max-width: 1100px;
                margin: auto;
            }}
            .topbar {{
                display:flex;
                justify-content:space-between;
                align-items:center;
                margin-bottom:20px;
            }}
            .back-btn {{
                background:#111827;
                color:white;
                padding:10px 14px;
                border-radius:10px;
                text-decoration:none;
                font-weight:bold;
            }}
            .card {{
                background:white;
                padding:20px;
                border-radius:14px;
                margin-bottom:20px;
                box-shadow:0 4px 12px rgba(0,0,0,0.06);
            }}
            .summary-grid {{
                display:grid;
                grid-template-columns: repeat(3, 1fr);
                gap:16px;
                margin-bottom:20px;
            }}
            .metric-title {{
                color:#6b7280;
                font-size:14px;
            }}
            .metric-value {{
                font-size:28px;
                font-weight:bold;
                margin-top:8px;
            }}
            .money-card {{
                border-left:6px solid #dc2626;
            }}
            .money {{
                font-size:34px;
                color:#dc2626;
                font-weight:bold;
                margin-top:8px;
            }}
            table {{
                width:100%;
                border-collapse:collapse;
            }}
            th,td {{
                padding:12px;
                border-bottom:1px solid #e5e7eb;
                text-align:left;
            }}
            th {{
                background:#111827;
                color:white;
            }}
            .risk-card {{
                margin-bottom:12px;
                padding:14px;
                border-radius:12px;
                background:#f9fafb;
            }}
            .risk-critical {{
                border-left:5px solid #dc2626;
            }}
            .risk-warning {{
                border-left:5px solid #f59e0b;
            }}
            .risk-title {{
                font-weight:bold;
                margin-bottom:6px;
            }}
            .risk-action {{
                margin-top:6px;
                color:#374151;
                font-style:italic;
            }}
        </style>
    </head>
    <body>
        <div class="container">

            <div class="topbar">
                <h1>Case #{case.id} - {case.patient_name}</h1>
                <a class="back-btn" href="/ui">← Panele Dön</a>
            </div>

            <div class="summary-grid">
                <div class="card">
                    <div class="metric-title">Sigorta</div>
                    <div class="metric-value">{case.insurance_company.name if case.insurance_company else "-"}</div>
                </div>

                <div class="card">
                    <div class="metric-title">Kritik Risk</div>
                    <div class="metric-value">{critical_count}</div>
                </div>

                <div class="card">
                    <div class="metric-title">Uyarı</div>
                    <div class="metric-value">{warning_count}</div>
                </div>
            </div>

            <div class="card money-card">
                <div class="metric-title">Potansiyel Kaçan Gelir</div>
                <div class="money">💸 {format_tl(missing_revenue)} TL</div>
            </div>

            <div class="card">
                <h3>Yapılan İşlemler</h3>
                <table>
                    <tr><th>Kod</th><th>Ad</th><th>Tutar</th></tr>
                    {proc_rows}
                </table>
            </div>

            <div class="card">
                <h3>Fatura Kalemleri</h3>
                <table>
                    <tr><th>Kod</th><th>Tutar</th></tr>
                    {inv_rows}
                </table>
            </div>

            <div class="card">
                <h3>Riskler ve Önerilen Aksiyonlar</h3>
                {flag_rows}
            </div>

        </div>
    </body>
    </html>
    """