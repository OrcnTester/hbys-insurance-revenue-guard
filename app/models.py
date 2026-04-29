from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .database import Base

class InsuranceCompany(Base):
    __tablename__ = "insurance_companies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

class PatientCase(Base):
    __tablename__ = "patient_cases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    patient_no: Mapped[str] = mapped_column(String(50), index=True)
    patient_name: Mapped[str] = mapped_column(String(120))
    encounter_no: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    insurance_company_id: Mapped[int] = mapped_column(ForeignKey("insurance_companies.id"))
    package_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    insurance_limit: Mapped[float] = mapped_column(Float, default=0)
    status: Mapped[str] = mapped_column(String(30), default="open")
    created_at: Mapped[str] = mapped_column(DateTime(timezone=True), server_default=func.now())

    insurance_company: Mapped[InsuranceCompany] = relationship()
    procedures: Mapped[list["ProcedureDone"]] = relationship(back_populates="case", cascade="all, delete-orphan")
    invoice_items: Mapped[list["InvoiceItem"]] = relationship(back_populates="case", cascade="all, delete-orphan")
    documents: Mapped[list["Document"]] = relationship(back_populates="case", cascade="all, delete-orphan")

class ProcedureDone(Base):
    __tablename__ = "procedures_done"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("patient_cases.id"))
    code: Mapped[str] = mapped_column(String(40), index=True)
    name: Mapped[str] = mapped_column(String(160))
    amount: Mapped[float] = mapped_column(Float)
    is_package_included: Mapped[bool] = mapped_column(Boolean, default=False)
    requires_document: Mapped[str | None] = mapped_column(String(80), nullable=True)

    case: Mapped[PatientCase] = relationship(back_populates="procedures")

class InvoiceItem(Base):
    __tablename__ = "invoice_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("patient_cases.id"))
    procedure_code: Mapped[str] = mapped_column(String(40), index=True)
    description: Mapped[str] = mapped_column(String(160))
    amount: Mapped[float] = mapped_column(Float)

    case: Mapped[PatientCase] = relationship(back_populates="invoice_items")

class CoverageRule(Base):
    __tablename__ = "coverage_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    insurance_company_id: Mapped[int] = mapped_column(ForeignKey("insurance_companies.id"))
    procedure_code: Mapped[str] = mapped_column(String(40), index=True)
    covered: Mapped[bool] = mapped_column(Boolean, default=True)
    max_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    required_document: Mapped[str | None] = mapped_column(String(80), nullable=True)

class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("patient_cases.id"))
    document_type: Mapped[str] = mapped_column(String(80), index=True)
    file_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)

    case: Mapped[PatientCase] = relationship(back_populates="documents")

class RiskFlag(Base):
    __tablename__ = "risk_flags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("patient_cases.id"))
    severity: Mapped[str] = mapped_column(String(20))
    flag_type: Mapped[str] = mapped_column(String(80))
    message: Mapped[str] = mapped_column(Text)
    suggested_action: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(DateTime(timezone=True), server_default=func.now())
