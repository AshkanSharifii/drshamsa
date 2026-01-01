from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
from flask_login import UserMixin

db = SQLAlchemy()

class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)

    def __repr__(self):
        return f'<User {self.username}>'

class AcquisitionChannel(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<AcquisitionChannel {self.name}>'

class Patient(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    row = db.Column(db.Float) # Original 'Row' from Excel
    patient_name = db.Column(db.String(255))
    patient_number = db.Column(db.String(255)) # Storing as string due to potential float representation in JSON
    patient_national_code = db.Column(db.String(255))
    center_name = db.Column(db.String(255))
    physician_name = db.Column(db.String(255))
    date = db.Column(db.String(255)) # Storing as string (YYYY/MM/DD)
    schedule_time = db.Column(db.String(255))
    duration_minutes = db.Column(db.Integer)
    # Removed method_of_introduction string field
    channel_id = db.Column(db.Integer, db.ForeignKey('acquisition_channel.id', ondelete='SET NULL'), nullable=True)
    channel = db.relationship('AcquisitionChannel', backref='patients')
    referrer_name = db.Column(db.String(255))
    status = db.Column(db.String(255))
    description = db.Column(db.String(1024))
    visit_type = db.Column(db.String(255))
    services = db.Column(db.String(2048)) # Can be long string
    goods = db.Column(db.String(2048))
    insurance = db.Column(db.String(255))
    insurance_deductions = db.Column(db.Float)
    contract = db.Column(db.String(255))
    contract_percentage = db.Column(db.Float)
    contract_deductions = db.Column(db.Float)
    service_revenue = db.Column(db.Float)
    goods_revenue = db.Column(db.Float)
    patient_share = db.Column(db.Float)
    daily_difference = db.Column(db.Float)
    patient_debt = db.Column(db.Float)
    payments = db.Column(db.String(2048)) # Can be long string
    total_payments = db.Column(db.Float)
    total_discounts = db.Column(db.Float)
    card_reader = db.Column(db.Float)
    transfer_to_account = db.Column(db.Float)
    salome_shamtoub = db.Column(db.String(255)) # For the '[Salome Shamtoub]' column
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<Patient {self.patient_name}>'

class Cost(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    category = db.Column(db.String(255))
    cost_type = db.Column(db.String(255))
    amount = db.Column(db.Float)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    channel_id = db.Column(db.Integer, db.ForeignKey('acquisition_channel.id'), nullable=True)
    channel = db.relationship('AcquisitionChannel', backref='costs')

    def __repr__(self):
        return f'<Cost {self.category}: {self.amount}>'

class Note(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    text = db.Column(db.String(2048)) # Notes can be long
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<Note {self.text[:50]}...>'
