import json
import os
from datetime import datetime

# Import app and db from your main application file
from app import app, db
from models import Patient, Cost, Note
from utils import to_float, to_int, convert_shamsi_to_gregorian, extract_national_code

def migrate_data():
    if not os.path.exists(JSON_STORAGE_PATH):
        print(f"No JSON data file found at {JSON_STORAGE_PATH}. Skipping migration.")
        return

    with app.app_context():
        print("Starting data migration from JSON to SQLite...")
        try:
            with open(JSON_STORAGE_PATH, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except json.JSONDecodeError:
            print("Error: Could not decode JSON file. It might be empty or corrupted.")
            return

        patients_data = data.get('patients', [])
        costs_data = data.get('costs', [])
        notes_data = data.get('notes', [])

        # Clear existing data in tables to prevent duplicates on re-run (optional, but good for migration scripts)
        # db.session.query(Patient).delete()
        # db.session.query(Cost).delete()
        # db.session.query(Note).delete()
        # db.session.commit()
        # print("Cleared existing data from database tables.")

        print(f"Migrating {len(patients_data)} patients...")
        for p_data in patients_data:
            # Handle NaN values from JSON (which become None in Python after json.load)
            # and convert types where necessary
            patient = Patient(
                row=to_float(p_data.get('Row')),
                patient_name=str(p_data.get('Patient Name', '')) if p_data.get('Patient Name') is not None else None,
                patient_number=str(p_data.get('Patient Number', '')) if p_data.get('Patient Number') is not None else None,
                patient_national_code=str(p_data.get('Patient National Code', '')).replace('.0', '').replace('nan', '').replace('None', '').strip() if p_data.get('Patient National Code') is not None else None,
                center_name=str(p_data.get('Center Name', '')) if p_data.get('Center Name') is not None else None,
                physician_name=str(p_data.get('Physician Name', '')) if p_data.get('Physician Name') is not None else None,
                date=convert_shamsi_to_gregorian(str(p_data.get('Date', ''))) if p_data.get('Date') is not None else None,
                schedule_time=str(p_data.get('Schedule Time', '')) if p_data.get('Schedule Time') is not None else None,
                duration_minutes=to_int(p_data.get('Duration (minutes)')),
                method_of_introduction=str(p_data.get('Method of Introduction', '')) if p_data.get('Method of Introduction') is not None else None,
                referrer_name=str(p_data.get('Referrer Name (if any)', '')) if p_data.get('Referrer Name (if any)') is not None else None,
                status=str(p_data.get('Status', '')) if p_data.get('Status') is not None else None,
                description=str(p_data.get('Description', '')) if p_data.get('Description') is not None else None,
                visit_type=str(p_data.get('Visit Type', '')) if p_data.get('Visit Type') is not None else None,
                services=str(p_data.get('Services', '')) if p_data.get('Services') is not None else None,
                goods=str(p_data.get('Goods', '')) if p_data.get('Goods') is not None else None,
                insurance=str(p_data.get('Insurance', '')) if p_data.get('Insurance') is not None else None,
                insurance_deductions=to_float(p_data.get('Insurance Deductions')),
                contract=str(p_data.get('Contract', '')) if p_data.get('Contract') is not None else None,
                contract_percentage=to_float(p_data.get('Contract percentage')),
                contract_deductions=to_float(p_data.get('Contract deductions')),
                service_revenue=to_float(p_data.get('Service revenue')),
                goods_revenue=to_float(p_data.get('Goods revenue')),
                patient_share=to_float(p_data.get('Patient share')),
                daily_difference=to_float(p_data.get('Daily difference')),
                patient_debt=to_float(p_data.get('Patient debt')),
                payments=str(p_data.get('Payments', '')) if p_data.get('Payments') is not None else None,
                total_payments=to_float(p_data.get('Total payments')),
                total_discounts=to_float(p_data.get('Total discounts')),
                card_reader=to_float(p_data.get('Card reader')),
                transfer_to_account=to_float(p_data.get('Transfer to account')),
                salome_shamtoub=str(p_data.get('[Salome Shamtoub]', '')) if p_data.get('[Salome Shamtoub]') is not None else None,
                created_at=datetime.utcnow()
            )
            db.session.add(patient)
        db.session.commit()
        print("Patients migration complete.")

        print(f"Migrating {len(costs_data)} costs...")
        for c_data in costs_data:
            cost = Cost(
                category=str(c_data.get('category', '')) if c_data.get('category') is not None else None,
                cost_type=str(c_data.get('cost_type', '')) if c_data.get('cost_type') is not None else None,
                amount=to_float(c_data.get('amount')),
                created_at=datetime.utcnow()
            )
            db.session.add(cost)
        db.session.commit()
        print("Costs migration complete.")

        print(f"Migrating {len(notes_data)} notes...")
        for n_data in notes_data:
            note_text = n_data.get('text') if isinstance(n_data, dict) else n_data
            if note_text:
                note = Note(
                    text=str(note_text),
                    created_at=datetime.utcnow()
                )
                db.session.add(note)
        db.session.commit()
        print("Notes migration complete.")

        print("Data migration finished successfully.")

if __name__ == '__main__':
    migrate_data()
