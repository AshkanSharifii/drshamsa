"""
Migration script to convert all Gregorian dates to Persian dates in the database
"""
from app import app, db, Patient, Cost
from utils import convert_gregorian_to_shamsi

def migrate_dates_to_persian():
    with app.app_context():
        print("Starting migration: Converting Gregorian dates to Persian...")
        
        # Migrate Patient dates
        patients = Patient.query.all()
        updated_patients = 0
        for patient in patients:
            if patient.date:
                # Check if date is already in Persian format (starts with 13xx or 14xx)
                if patient.date.startswith('13') or patient.date.startswith('14'):
                    continue  # Already Persian
                
                # Convert Gregorian to Persian
                persian_date = convert_gregorian_to_shamsi(patient.date)
                if persian_date:
                    patient.date = persian_date
                    updated_patients += 1
        
        # Migrate Cost dates (created_at is datetime, we'll keep it as is but note it)
        # Costs use created_at which is a DateTime field, we'll leave that as is
        
        db.session.commit()
        print(f"Migration complete! Updated {updated_patients} patient dates to Persian format.")

if __name__ == '__main__':
    migrate_dates_to_persian()

