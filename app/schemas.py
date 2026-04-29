from pydantic import BaseModel, Field

class ProcedureIn(BaseModel):
    code: str
    name: str
    amount: float = Field(ge=0)
    is_package_included: bool = False
    requires_document: str | None = None

class InvoiceItemIn(BaseModel):
    procedure_code: str
    description: str
    amount: float = Field(ge=0)

class DocumentIn(BaseModel):
    document_type: str
    file_ref: str | None = None

class ValidateInsuranceRequest(BaseModel):
    patient_no: str
    patient_name: str
    encounter_no: str
    insurance_company: str
    package_name: str | None = None
    insurance_limit: float = Field(default=0, ge=0)
    procedures: list[ProcedureIn]
    invoice_items: list[InvoiceItemIn]
    documents: list[DocumentIn] = []

class RiskFlagOut(BaseModel):
    severity: str
    flag_type: str
    message: str
    suggested_action: str

class ValidateInsuranceResponse(BaseModel):
    status: str
    encounter_no: str
    total_procedure_amount: float
    total_invoice_amount: float
    potential_missing_revenue: float
    flags: list[RiskFlagOut]

class DailySummary(BaseModel):
    total_cases: int
    flagged_cases: int
    total_flags: int
    potential_missing_revenue: float
