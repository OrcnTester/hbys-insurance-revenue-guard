import csv
import requests
from collections import defaultdict

API_URL = "http://127.0.0.1:8000/validate/insurance"
CSV_PATH = "data/import_cases.csv"


def to_bool(value: str) -> bool:
    return str(value).strip().lower() in ["true", "1", "yes", "evet"]


def to_float(value: str) -> float:
    if value is None or str(value).strip() == "":
        return 0.0
    return float(str(value).replace(",", "."))


def main():
    grouped = defaultdict(list)

    with open(CSV_PATH, newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)

        for row in reader:
            grouped[row["encounter_no"]].append(row)

    for encounter_no, rows in grouped.items():
        first = rows[0]

        payload = {
            "patient_no": first["patient_no"],
            "patient_name": first["patient_name"],
            "encounter_no": encounter_no,
            "insurance_company": first["insurance_company"],
            "package_name": first.get("package_name") or None,
            "insurance_limit": to_float(first.get("insurance_limit")),
            "procedures": [],
            "invoice_items": [],
            "documents": []
        }

        added_documents = set()

        for row in rows:
            procedure_code = row["procedure_code"]

            payload["procedures"].append({
                "code": procedure_code,
                "name": row["procedure_name"],
                "amount": to_float(row["procedure_amount"]),
                "is_package_included": to_bool(row.get("is_package_included")),
                "requires_document": row.get("document_types") or None
            })

            if to_bool(row.get("invoice_exists")):
                payload["invoice_items"].append({
                    "procedure_code": procedure_code,
                    "description": row["procedure_name"],
                    "amount": to_float(row.get("invoice_amount"))
                })

            document_types = row.get("document_types", "").strip()

            if document_types:
                for doc_type in document_types.split("|"):
                    doc_type = doc_type.strip()

                    if doc_type and doc_type not in added_documents:
                        payload["documents"].append({
                            "document_type": doc_type
                        })
                        added_documents.add(doc_type)

        response = requests.post(API_URL, json=payload)

        print("=" * 60)
        print(f"Encounter: {encounter_no}")
        print(f"Patient: {payload['patient_name']}")
        print(f"Status Code: {response.status_code}")

        try:
            print(response.json())
        except Exception:
            print(response.text)


if __name__ == "__main__":
    main()