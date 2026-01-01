import pandas as pd
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
import os
import uuid
import plotly
import plotly.express as px
from datetime import datetime, timedelta
import traceback
import re
import numpy as np
import jdatetime
from persiantools.jdatetime import JalaliDate
from datetime import datetime
import time
import sys
import requests
import io

# Flask-Login and Werkzeug for authentication
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash

# Flask-SocketIO for real-time updates
from flask_socketio import SocketIO, emit

from models import db, Patient, Cost, Note, User, AcquisitionChannel # Import User and AcquisitionChannel models
from utils import to_float, to_int, format_kpi, extract_national_code, parse_services_from_string, convert_shamsi_to_gregorian, convert_gregorian_to_shamsi, compare_persian_dates, sanitize_for_json
from kpi_calculations import (
    calculate_total_revenue, calculate_total_costs, calculate_net_profit,
    calculate_roi, calculate_roas, calculate_cac, calculate_new_customers,
    calculate_aov, calculate_customer_retention_rate, calculate_conversion_rate,
    calculate_clv, calculate_purchase_frequency, calculate_clv_to_cac_ratio,
    calculate_days_between_first_two_visits
)

# --- App Configuration ---
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'temp_uploads')
DATABASE_PATH = os.path.join(BASE_DIR, 'clinic.db')

for folder in [UPLOAD_FOLDER]:
    if not os.path.exists(folder):
        os.makedirs(folder)

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'a_default_dev_secret_key')
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{DATABASE_PATH}'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)

# --- Custom Jinja2 Filter for Jalali Dates ---
def gregorian_to_jalali(date_val):
    """Converts a Gregorian date string or object to a Jalali date string, or returns Persian date as-is."""
    if not date_val:
        return ''
    try:
        if isinstance(date_val, str):
            # Check if already in Persian format (starts with 13xx or 14xx)
            if date_val.startswith('13') or date_val.startswith('14'):
                return date_val  # Already Persian, return as-is
            # Otherwise, assume it's Gregorian and convert
            gregorian_dt = datetime.strptime(date_val, '%Y/%m/%d')
        else: # Assumes datetime object
            gregorian_dt = date_val
        jalali_date = JalaliDate(gregorian_dt)
        return jalali_date.strftime('%Y/%m/%d')
    except (ValueError, TypeError):
        return date_val if isinstance(date_val, str) else '' # Return original value if conversion fails

app.jinja_env.filters['jalali'] = gregorian_to_jalali

# Make format_kpi available in Jinja2 templates
app.jinja_env.globals.update(format_kpi=format_kpi)

# --- Flask-Login Configuration ---
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login' # Redirect to login page if not authenticated
login_manager.login_message = "لطفاً برای دسترسی به این صفحه وارد شوید."
login_manager.login_message_category = "warning"

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

with app.app_context():
    db.create_all()

# --- Flask-SocketIO Configuration ---
socketio = SocketIO(app)

# --- Automated Textual Analysis ---
def generate_executive_summary(kpi_raw):
    if not kpi_raw:
        return "داده کافی برای تولید خلاصه مدیریتی وجود ندارد."
    summary_parts = []
    roi = kpi_raw.get('roi')
    if roi is not None:
        roi_text = f"نرخ بازگشت سرمایه (ROI) معادل {roi:.1f}% بوده است"
        if roi > 100:
            roi_text += " که نشان‌دهنده عملکردی عالی در تبدیل هزینه به درآمد است."
        elif roi > 0:
            roi_text += " که عملکردی مثبت و سودآور را نشان می‌دهد."
        else:
            roi_text += " که به معنای بازگشت سرمایه کمتر از هزینه اولیه و نیاز به بازنگری در استراتژی‌ها است."
        summary_parts.append(roi_text)
    clv = kpi_raw.get('clv')
    cac = kpi_raw.get('cac')
    if clv is not None and cac is not None and cac > 0:
        clv_cac_ratio = clv / cac
        clv_text = f"ارزش طول عمر هر مشتری (CLV) حدودا {clv_cac_ratio:.1f} برابر هزینه جذب او (CAC) است."
        if clv_cac_ratio >= 3:
            clv_text += " این یک نسبت بسیار سالم و پایدار برای کسب‌وکار است."
        else:
            clv_text += " برای پایداری بیشتر، بهتر است این نسبت به عدد ۳ نزدیک شود."
        summary_parts.append(clv_text)
    retention = kpi_raw.get('retention_rate')
    if retention is not None:
        retention_text = f"نرخ بازگشت مشتریان {retention:.1f}% است؛"
        if retention > 30:
            retention_text += " که نشان از رضایت و وفاداری بالای مشتریان دارد."
        else:
            retention_text += " که فضایی برای بهبود و تمرکز بر برنامه‌های وفادارسازی را نشان می‌دهد."
        summary_parts.append(retention_text)
    return " ".join(summary_parts) if summary_parts else "تحلیل خودکار به دلیل کمبود داده ممکن نیست."

def calculate_and_emit_kpis(sort_param='date_desc', from_date_str=None, to_date_str=None):
    kpi_data = calculate_all_kpis(sort_param=sort_param, from_date_str=from_date_str, to_date_str=to_date_str)
    sanitized_data = sanitize_for_json(kpi_data)
    socketio.emit('kpi_update', sanitized_data)
    return sanitized_data



# --- Data Processing & Loading (Updated for SQLAlchemy) ---
def parse_services_from_string(services_str):
    if not isinstance(services_str, str): return []
    pattern = re.compile(r"([^\(]+)\s*\((\d+)\s*⨯\s*([\d,]+)\)")
    matches = pattern.findall(services_str)
    parsed_services = []
    for match in matches:
        service_name = match[0].strip()
        quantity = int(match[1])
        price_per_unit = to_float(match[2].replace(',', ''))
        total_revenue = quantity * price_per_unit
        parsed_services.append({'service': service_name, 'revenue': total_revenue})
    return parsed_services

def convert_shamsi_to_gregorian(shamsi_date_str):
    """
    این تابع یک تاریخ شمسی به فرمت رشته‌ای ('YYYY/MM/DD' or 'YYYY-MM-DD') می‌گیرد 
    و آن را به تاریخ میلادی با فرمت 'YYYY/MM/DD' تبدیل می‌کند.
    """
    if not isinstance(shamsi_date_str, str): return None
    for fmt in ('%Y/%m/%d', '%Y-%m-%d'):
        try:
            jalali_date = jdatetime.datetime.strptime(shamsi_date_str, fmt).date()
            gregorian_date = jalali_date.togregorian()
            return gregorian_date.strftime('%Y/%m/%d')
        except (ValueError, TypeError):
            continue
    return None
def process_excel_data(filepath):
    try:
        import datetime

        df = None
        df_costs = None
        df_detailed = None
        df_sell_in = None
        df_sell_out = None

        with pd.ExcelFile(filepath) as xls:
            # --- Sheet1: Patients ---
            if 'Sheet1' in xls.sheet_names:
                df = pd.read_excel(xls, sheet_name='Sheet1').dropna(subset=['نام بیمار'])
                df.columns = [col.strip() for col in df.columns]
                
                column_mapping = {
                    "ردیف": "Row", "نام بیمار": "Patient Name", "شماره بیمار": "Patient Number",
                    "کد ملی بیمار": "Patient National Code", "نام مرکز": "Center Name", "نام پزشک": "Physician Name",
                    "تاریخ": "Date", "ساعت نوبت": "Schedule Time", "مدت زمان (دقیقه)": "Duration (minutes)",
                    "روش آشنایی": "Method of Introduction", "نام معرف (درصورت وجود معرف)": "Referrer Name (if any)",
                    "وضعیت": "Status", "توضیحات": "Description", "نوع ویزیت": "Visit Type",
                    "خدمات": "Services", "کالاها": "Goods", "بیمه": "Insurance",
                    "کسورات بیمه": "Insurance Deductions", "قرارداد": "Contract",
                    "درصد قرارداد": "Contract percentage", "کسورات قرارداد": "Contract deductions",
                    "درآمد خدمات": "Service revenue", "درآمد کالاها": "Goods revenue", "سهم بیمار": "Patient share",
                    "اختلاف روزانه": "Daily difference", "بدهی بیمار": "Patient debt", "پرداختی ها": "Payments",
                    "مجموع پرداختی ها": "Total payments", "مجموع تخفیف ها": "Total discounts",
                    "کارتخوان": "Card reader", "انتقال به حساب": "Transfer to account",
                    "[سالومه شمتوب]": "[Salome Shamtoub]", "کد ملی": "Patient National Code"
                }
                df.rename(columns=column_mapping, inplace=True)

                # --- Validate required columns ---
                if not any(col in df.columns for col in ["Patient Name", "Patient National Code"]):
                    return False, "فایل اکسل بارگذاری شده فاقد ستون‌های ضروری 'Patient Name' یا 'کد ملی بیمار' است."

                # --- Convert numeric fields safely ---
                for col in ['Service revenue', 'Goods revenue', 'Patient debt', 'Total payments', 'Total discounts', 'Card reader']:
                    if col in df.columns:
                        df[col] = df[col].apply(to_float)
                if 'Duration (minutes)' in df.columns:
                    df['Duration (minutes)'] = df['Duration (minutes)'].apply(to_int)

                # --- Keep dates in Persian format (no conversion needed) ---
                # Dates from Excel are already in Persian format, we'll store them as-is
                if 'Date' in df.columns:
                    # Just ensure format is consistent (YYYY/MM/DD)
                    df['Date'] = df['Date'].apply(lambda x: str(x).replace('-', '/') if pd.notna(x) else None)

                # --- Fill NA values ---
                for col in df.select_dtypes(include='object').columns:
                    if col != 'Patient National Code':
                        df[col] = df[col].fillna('')

                if 'Patient National Code' in df.columns:
                    df['Patient National Code'] = (
                        df['Patient National Code']
                        .astype(str)
                        .str.replace('.0', '', regex=False)
                        .replace('nan', '')
                        .replace('None', '')
                        .str.strip()
                    )

                if 'Description' in df.columns:
                    extracted_codes = df['Description'].apply(extract_national_code)
                    df['Patient National Code'] = df['Patient National Code'].fillna('')
                    df['Patient National Code'] = df.apply(
                        lambda row: extracted_codes[row.name]
                        if row['Patient National Code'] == '' and extracted_codes[row.name] != ''
                        else row['Patient National Code'],
                        axis=1
                    )

            # --- Sheet2: Costs Summary ---
            if 'جمع هزینه تبلیغات' in xls.sheet_names:
                df_costs = pd.read_excel(xls, sheet_name='جمع هزینه تبلیغات', header=1)

            # --- Sheet3: Detailed Costs ---
            if 'هزینه‌های تفکیکی' in xls.sheet_names:
                df_detailed = pd.read_excel(xls, sheet_name='هزینه‌های تفکیکی', header=1)
            
            # --- Sell-in and Sell-out Sheets ---
            if 'Sell-in' in xls.sheet_names:
                df_sell_in = pd.read_excel(xls, sheet_name='Sell-in')
            if 'Sell-out' in xls.sheet_names:
                df_sell_out = pd.read_excel(xls, sheet_name='Sell-out')

        # --- Save Patients to DB (with de-duplication) ---
        if df is not None:
            channels = {channel.name: channel.id for channel in AcquisitionChannel.query.all()}
            for _, row in df.iterrows():
                persian_date_str = row.get('Date')
                national_code = row.get('Patient National Code')

                if national_code and persian_date_str:
                    # Normalize date format
                    persian_date_str = str(persian_date_str).replace('-', '/')
                    existing_patient = Patient.query.filter_by(
                        patient_national_code=national_code,
                        date=persian_date_str
                    ).first()
                    if existing_patient:
                        continue

                channel_name = row.get('Method of Introduction')
                channel_id = None
                if channel_name is not None:
                    channel_name = str(channel_name).strip()
                    if channel_name in channels:
                        channel_id = channels[channel_name]
                    elif channel_name:
                        new_channel = AcquisitionChannel(name=channel_name)
                        db.session.add(new_channel)
                        db.session.flush() # Use flush to get the ID before commit
                        channel_id = new_channel.id
                        channels[channel_name] = channel_id

                schedule_val = row.get('Schedule Time')
                if isinstance(schedule_val, datetime.time):
                    schedule_val = schedule_val.strftime("%H:%M:%S")
                elif pd.isna(schedule_val) or schedule_val is None:
                    schedule_val = None
                else:
                    schedule_val = str(schedule_val).strip()

                patient = Patient(
                    row=to_float(row.get('Row')),
                    patient_name=row.get('Patient Name'),
                    patient_number=str(row.get('Patient Number')) if pd.notna(row.get('Patient Number')) else None,
                    patient_national_code=national_code,
                    center_name=row.get('Center Name'),
                    physician_name=row.get('Physician Name'),
                    date=persian_date_str,
                    schedule_time=schedule_val,
                    duration_minutes=to_int(row.get('Duration (minutes)')),
                    channel_id=channel_id,
                    referrer_name=row.get('Referrer Name (if any)'),
                    status=row.get('Status'),
                    description=row.get('Description'),
                    visit_type=row.get('Visit Type'),
                    services=row.get('Services'),
                    goods=row.get('Goods'),
                    insurance=row.get('Insurance'),
                    insurance_deductions=to_float(row.get('Insurance Deductions')),
                    contract=row.get('Contract'),
                    contract_percentage=to_float(row.get('Contract percentage')),
                    contract_deductions=to_float(row.get('Contract deductions')),
                    service_revenue=to_float(row.get('Service revenue')),
                    goods_revenue=to_float(row.get('Goods revenue')),
                    patient_share=to_float(row.get('Patient share')),
                    daily_difference=to_float(row.get('Daily difference')),
                    patient_debt=to_float(row.get('Patient debt')),
                    payments=row.get('Payments'),
                    total_payments=to_float(row.get('Total payments')),
                    total_discounts=to_float(row.get('Total discounts')),
                    card_reader=to_float(row.get('Card reader')),
                    transfer_to_account=to_float(row.get('Transfer to account')),
                    salome_shamtoub=row.get('[Salome Shamtoub]'),
                    created_at=datetime.datetime.utcnow()
                )
                db.session.add(patient)

        # --- Save Cost Sheets ---
        if df_costs is not None:
            channels = {channel.name: channel.id for channel in AcquisitionChannel.query.all()}
            for _, row in df_costs.iterrows():
                cost_type = row.get('Unnamed: 0')
                if cost_type in ['Sell-out', 'Sell-in']:
                    for cat_col in df_costs.columns[2:]:
                        if pd.notna(row.get(cat_col)):
                            channel_id = channels.get(cat_col, None) # Try to match category to channel
                            cost = Cost(
                                category=cat_col,
                                cost_type=cost_type,
                                amount=to_float(row.get(cat_col)),
                                created_at=datetime.datetime.utcnow(),
                                channel_id=channel_id
                            )
                            db.session.add(cost)

        if df_detailed is not None:
            channels = {channel.name: channel.id for channel in AcquisitionChannel.query.all()}
            for _, row in df_detailed.iterrows():
                if pd.notna(row.get('موضوع')) and pd.notna(row.get('جمع')):
                    category_name = row.get('موضوع')
                    channel_id = channels.get(category_name, None) # Try to match category to channel
                    cost = Cost(
                        category=category_name,
                        cost_type='Detailed',
                        amount=to_float(row.get('جمع')),
                        created_at=datetime.datetime.utcnow(),
                        channel_id=channel_id
                    )
                    db.session.add(cost)
        
        if df_sell_in is not None:
            channels = {channel.name: channel.id for channel in AcquisitionChannel.query.all()}
            for _, row in df_sell_in.iterrows():
                category = row.iloc[0]
                for col in df_sell_in.columns[1:]:
                    amount = to_float(row[col])
                    if amount > 0:
                        try:
                            month, year = map(int, str(col).split('-'))
                            gregorian_date = jdatetime.date(year, month, 1).togregorian()
                            channel_id = channels.get(category, None) # Try to match category to channel
                            cost = Cost(
                                category=category,
                                cost_type='Sell-in',
                                amount=amount,
                                created_at=datetime.datetime(gregorian_date.year, gregorian_date.month, gregorian_date.day),
                                channel_id=channel_id
                            )
                            db.session.add(cost)
                        except (ValueError, TypeError) as e:
                            print(f"Could not parse date from column '{col}': {e}")

        if df_sell_out is not None:
            channels = {channel.name: channel.id for channel in AcquisitionChannel.query.all()}
            for _, row in df_sell_out.iterrows():
                category = row.iloc[0]
                for col in df_sell_out.columns[1:]:
                    amount = to_float(row[col])
                    if amount > 0:
                        try:
                            month, year = map(int, str(col).split('-'))
                            gregorian_date = jdatetime.date(year, month, 1).togregorian()
                            channel_id = channels.get(category, None) # Try to match category to channel
                            cost = Cost(
                                category=category,
                                cost_type='Sell-out',
                                amount=amount,
                                created_at=datetime.datetime(gregorian_date.year, gregorian_date.month, gregorian_date.day),
                                channel_id=channel_id
                            )
                            db.session.add(cost)
                        except (ValueError, TypeError) as e:
                            print(f"Could not parse date from column '{col}': {e}")

        db.session.commit()
        return True, None

    except Exception as e:
        print("--- DATA PROCESSING ERROR ---")
        traceback.print_exc()
        db.session.rollback()
        return False, f"خطا در پردازش فایل اکسل: {e}"


def process_google_sheet_url(sheet_url):
    try:
        match = re.search(r'/spreadsheets/d/([a-zA-Z0-9-_]+)', sheet_url)
        if not match:
            return False, "لینک گوگل شیت نامعتبر است. لطفاً از لینک‌های معتبر گوگل شیت استفاده کنید."

        doc_id = match.group(1)
        xlsx_url = f"https://docs.google.com/spreadsheets/d/{doc_id}/export?format=xlsx"

        response = requests.get(xlsx_url)
        response.raise_for_status()

        filename = str(uuid.uuid4()) + ".xlsx"
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)

        with open(filepath, 'wb') as f:
            f.write(response.content)

        # Process the downloaded file using the main excel processing function
        success, error = process_excel_data(filepath)

        if os.path.exists(filepath):
            os.remove(filepath)

        return success, error

    except requests.exceptions.RequestException as e:
        print("--- GOOGLE SHEETS FETCH ERROR ---")
        traceback.print_exc()
        db.session.rollback()
        return False, f"خطا در دریافت اطلاعات از گوگل شیت: {e}"
    except Exception as e:
        print("--- GOOGLE SHEETS PROCESSING ERROR ---")
        traceback.print_exc()
        db.session.rollback()
        return False, f"خطا در پردازش داده‌های گوگل شیت: {e}"

# --- Corrected KPI Functions ---

def get_cost_breakdown_by_type():
    """
    KPI 1: Correctly calculates the cost breakdown by type using a direct database query.
    """
    from sqlalchemy import func
    cost_breakdown_query = db.session.query(
        Cost.cost_type,
        func.sum(Cost.amount)
    ).group_by(Cost.cost_type).all()
    
    cost_breakdown_result = {cost_type: total_amount for cost_type, total_amount in cost_breakdown_query if cost_type}
    
    return cost_breakdown_result

def get_revenue_by_acquisition_channel():
    """
    KPI 3: Correctly calculates revenue by acquisition channel using a direct database query.
    Now joins with AcquisitionChannel model.
    """
    from sqlalchemy import func

    print("--- Debug: Starting get_revenue_by_acquisition_channel ---")
    revenue_by_channel_query = (db.session.query(
        AcquisitionChannel.name,
        func.sum(Patient.total_payments)
    ).join(Patient, Patient.channel_id == AcquisitionChannel.id)
    .filter(
        Patient.total_payments.isnot(None),
        Patient.total_payments > 0
    ).group_by(
        AcquisitionChannel.name
    ).all())

    revenue_by_channel_result = {channel_name: revenue for channel_name, revenue in revenue_by_channel_query}
    print(f"--- Debug: Revenue by channel query result: {revenue_by_channel_query} ---")
    print(f"--- Debug: Revenue by channel result dict: {revenue_by_channel_result} ---")
    return revenue_by_channel_result

def calculate_channel_profitability(from_date=None, to_date=None):
    """
    Calculates profitability (Profit and ROI) for each acquisition channel.
    """
    from sqlalchemy import func

    # 1. Calculate Total Revenue for each channel
    channel_revenues_query = (db.session.query(
        AcquisitionChannel.name,
        func.sum(Patient.total_payments)
    ).join(Patient, Patient.channel_id == AcquisitionChannel.id)
    .filter(
        Patient.total_payments.isnot(None),
        Patient.total_payments > 0
    ))
    if from_date:
        channel_revenues_query = channel_revenues_query.filter(Patient.date >= from_date)
    if to_date:
        channel_revenues_query = channel_revenues_query.filter(Patient.date <= to_date)
    channel_revenues_query = channel_revenues_query.group_by(
        AcquisitionChannel.name
    ).all()
    channel_revenues = {name: revenue for name, revenue in channel_revenues_query}

    # 2. Calculate Total Cost for each channel
    channel_costs_query = (db.session.query(
        AcquisitionChannel.name,
        func.sum(Cost.amount)
    ).join(Cost, Cost.channel_id == AcquisitionChannel.id)
    .filter(
        Cost.amount.isnot(None),
        Cost.amount > 0
    ))
    if from_date:
        channel_costs_query = channel_costs_query.filter(Cost.created_at >= from_date)
    if to_date:
        channel_costs_query = channel_costs_query.filter(Cost.created_at <= to_date)
    channel_costs_query = channel_costs_query.group_by(
        AcquisitionChannel.name
    ).all()
    channel_costs = {name: cost for name, cost in channel_costs_query}

    # 3. Merge results and calculate profitability
    channel_profitability = []
    all_channel_names = set(channel_revenues.keys()).union(set(channel_costs.keys()))

    for channel_name in all_channel_names:
        revenue = channel_revenues.get(channel_name, 0)
        cost = channel_costs.get(channel_name, 0)
        
        profit = revenue - cost
        roi = ((profit / cost) * 100) if cost > 0 else float('inf') # Handle division by zero

        channel_profitability.append({
            'channel_name': channel_name,
            'total_revenue': revenue,
            'total_cost': cost,
            'profit': profit,
            'roi': roi
        })
    
    # Sort by profit descending
    channel_profitability.sort(key=lambda x: x['profit'], reverse=True)

    return channel_profitability

def get_service_analytics():
    """
    KPI 2 & 4: Calculates most popular and highest-revenue services.
    This function processes the denormalized 'services' string from patient records.
    - Most Popular Services: Counts occurrences of each service.
    - Most Profitable Services: Calculates total revenue per service. True profitability
      (Revenue - Cost) is not possible as costs are not linked to services in the data model.
      This function correctly calculates the highest revenue services as a proxy.
    """
    from collections import Counter
    
    all_patients_services = db.session.query(Patient.services).filter(Patient.services.isnot(None), Patient.services != '').all()
    
    service_counts = Counter()
    service_revenues = {}

    

    for services_tuple in all_patients_services:
        services_str = services_tuple[0]
        parsed_services = parse_services_from_string(services_str)
        # print(f"--- Debug: Parsed services for '{services_str[:50]}...': {parsed_services} ---") # Log parsed services
        for service_info in parsed_services:
            service_name = service_info['service']
            revenue = service_info['revenue']
            
            service_counts[service_name] += 1
            service_revenues[service_name] = service_revenues.get(service_name, 0) + revenue

    most_popular = dict(service_counts.most_common(5))
    highest_revenue = dict(sorted(service_revenues.items(), key=lambda item: item[1], reverse=True)[:5])

    
    

    return {
        'most_popular': most_popular,
        'highest_revenue': highest_revenue
    }

def get_channel_marketing_kpis(from_date=None, to_date=None):
    from sqlalchemy import func, distinct

    channel_kpis = {}
    channels = AcquisitionChannel.query.all()
    
    for channel in channels:
        # Base query for patients in this channel
        patient_query = Patient.query.filter_by(channel_id=channel.id)
        cost_query = Cost.query.filter_by(channel_id=channel.id)

        # Apply date filters
        if from_date:
            patient_query = patient_query.filter(Patient.date >= from_date)
            cost_query = cost_query.filter(Cost.created_at >= from_date)
        if to_date:
            patient_query = patient_query.filter(Patient.date <= to_date)
            cost_query = cost_query.filter(Cost.created_at <= to_date)

        patients_in_channel = patient_query.all()
        costs_in_channel = cost_query.all()
    
    for channel in channels:
        # Base query for patients in this channel
        patient_query = Patient.query.filter_by(channel_id=channel.id)
        cost_query = Cost.query.filter_by(channel_id=channel.id)

        # Apply date filters
        if from_date:
            patient_query = patient_query.filter(Patient.date >= from_date)
            cost_query = cost_query.filter(Cost.created_at >= from_date)
        if to_date:
            patient_query = patient_query.filter(Patient.date <= to_date)
            cost_query = cost_query.filter(Cost.created_at <= to_date)

        patients_in_channel = patient_query.all()
        costs_in_channel = cost_query.all()

        # Convert to DataFrames for easier processing
        df_patients = pd.DataFrame([p.__dict__ for p in patients_in_channel]).drop(columns=['_sa_instance_state'], errors='ignore')
        df_costs = pd.DataFrame([c.__dict__ for c in costs_in_channel]).drop(columns=['_sa_instance_state'], errors='ignore')

        # Ensure numeric columns are indeed numeric
        for col in ['total_payments', 'service_revenue', 'goods_revenue']:
            if col in df_patients.columns:
                df_patients[col] = pd.to_numeric(df_patients[col], errors='coerce').fillna(0)
        if 'amount' in df_costs.columns:
            df_costs['amount'] = pd.to_numeric(df_costs['amount'], errors='coerce').fillna(0)

        # Initialize KPIs for the current channel
        total_patients = 0
        total_revenue = 0
        total_cost = 0
        new_patients = 0
        total_services_count = 0 # For CPO and AOV
        patients_with_services = 0 # For CR
        
        if not df_patients.empty:
            total_patients = df_patients['patient_national_code'].nunique()
            total_revenue = df_patients['total_payments'].sum()

            # Calculate new patients for CAC
            # This assumes 'date' is in YYYY/MM/DD format and can be converted to datetime
            df_patients['date_dt'] = pd.to_datetime(df_patients['date'], format='%Y/%m/%d', errors='coerce')
            df_patients_valid_dates = df_patients.dropna(subset=['date_dt'])
            
            if not df_patients_valid_dates.empty:
                # Simplified: assuming all patients in this channel are "new" to it for CAC calculation.
                # A more accurate CAC would require a global first-visit tracking across all channels.
                new_patients = df_patients_valid_dates['patient_national_code'].nunique() # Count unique patients with valid dates

            # Count services for CPO and AOV
            for _, row in df_patients.iterrows():
                parsed_services = parse_services_from_string(row.get('services', ''))
                total_services_count += len(parsed_services)
                if parsed_services:
                    patients_with_services += 1 # Count patients who received at least one service

        if not df_costs.empty:
            total_cost = df_costs['amount'].sum()

        # Calculate KPIs
        cac = total_cost / new_patients if new_patients > 0 else 0
        cpo = total_cost / total_services_count if total_services_count > 0 else 0
        channel_revenue = total_revenue # Renamed for clarity
        
        profit = total_revenue - total_cost
        roas = (total_revenue / total_cost * 100) if total_cost > 0 else 0
        roi = (profit / total_cost * 100) if total_cost > 0 else 0

        cr = (patients_with_services / total_patients * 100) if total_patients > 0 else 0
        
        # CLV and AOV
        aov = total_revenue / total_services_count if total_services_count > 0 else 0
        purchase_frequency = total_services_count / total_patients if total_patients > 0 else 0
        clv = aov * purchase_frequency

        channel_kpis[channel.name] = {
            'channel_name': channel.name,
            'total_customers': total_patients,
            'total_revenue': channel_revenue,
            'total_cost': total_cost,
            'cac': cac,
            'cpo': cpo,
            'roas': roas,
            'roi': roi,
            'cr': cr,
            'clv': clv,
            'aov': aov
        }
    return channel_kpis


def get_channel_customer_distribution(from_date=None, to_date=None):
    """
    Calculates the distribution of unique customers across acquisition channels.
    """
    from sqlalchemy import func

    customer_distribution_query = (db.session.query(
        AcquisitionChannel.name,
        func.count(func.distinct(Patient.patient_national_code))
    ).join(Patient, Patient.channel_id == AcquisitionChannel.id))
    
    if from_date:
        customer_distribution_query = customer_distribution_query.filter(Patient.date >= from_date)
    if to_date:
        customer_distribution_query = customer_distribution_query.filter(Patient.date <= to_date)

    customer_distribution_query = customer_distribution_query.group_by(AcquisitionChannel.name)
    customer_distribution_query = customer_distribution_query.order_by(func.count(func.distinct(Patient.patient_national_code)).desc())
    customer_distribution_query = customer_distribution_query.all()

    total_unique_customers_query = db.session.query(func.count(func.distinct(Patient.patient_national_code)))
    if from_date:
        total_unique_customers_query = total_unique_customers_query.filter(Patient.date >= from_date)
    if to_date:
        total_unique_customers_query = total_unique_customers_query.filter(Patient.date <= to_date)
    total_unique_customers = total_unique_customers_query.scalar()

    print(f"--- Debug: Total unique customers: {total_unique_customers} ---")

    distribution = []
    for channel_name, count in customer_distribution_query:
        percentage = (count / total_unique_customers * 100) if total_unique_customers > 0 else 0
        distribution.append({
            'channel_name': channel_name,
            'customer_count': count,
            'percentage': round(percentage, 2)
        })
    
    print(f"--- Debug: Final customer distribution: {distribution} ---")
    return distribution

def calculate_all_kpis(sort_param='date_desc', from_date_str=None, to_date_str=None):
    """
    Calculates all KPIs and graph data from the database.
    Returns a dictionary containing formatted KPIs and graph data.
    """
    print("--- Debug: Starting calculate_all_kpis ---")
    patient_query = Patient.query
    cost_query = Cost.query

    persian_from = None
    persian_to = None

    # Apply date range filtering using Persian dates directly
    if from_date_str:
        # Normalize format (accept both YYYY-MM-DD and YYYY/MM/DD)
        persian_from = from_date_str.replace('-', '/')
        # Filter patients by comparing Persian date strings directly
        # Since dates are stored as YYYY/MM/DD strings, string comparison works for Persian dates too
        patient_query = patient_query.filter(Patient.date >= persian_from)
        # For costs, convert to Gregorian for datetime comparison
        gregorian_from = convert_shamsi_to_gregorian(persian_from)
        if gregorian_from:
            cost_query = cost_query.filter(Cost.created_at >= datetime.strptime(gregorian_from, '%Y/%m/%d'))

    if to_date_str:
        # Normalize format
        persian_to = to_date_str.replace('-', '/')
        # Filter patients by comparing Persian date strings directly
        patient_query = patient_query.filter(Patient.date <= persian_to)
        # For costs, convert to Gregorian for datetime comparison
        gregorian_to = convert_shamsi_to_gregorian(persian_to)
        if gregorian_to:
            cost_query = cost_query.filter(Cost.created_at <= datetime.strptime(gregorian_to, '%Y/%m/%d').replace(hour=23, minute=59, second=59)) # End of day

    # Apply sorting
    if sort_param == 'date_asc':
        patient_query = patient_query.order_by(Patient.date.asc())
        cost_query = cost_query.order_by(Cost.created_at.asc())
    else: # Default to date_desc
        patient_query = patient_query.order_by(Patient.date.desc())
        cost_query = cost_query.order_by(Cost.created_at.desc())

    patients_data = patient_query.all()
    costs_data = cost_query.all()

    kpi_data_formatted = {}
    graphs = {}
    insights_text = "داده کافی برای تولید خلاصه مدیریتی وجود ندارد."

    if not patients_data:
        print("--- Debug: No patient data found. Returning empty KPIs. ---")
        return {'kpi': kpi_data_formatted, 'graphs': graphs, 'insights': insights_text, 'recent_patients': []}

    df = pd.DataFrame([p.__dict__ for p in patients_data])
    costs_df = pd.DataFrame([c.__dict__ for c in costs_data])

    df = df.drop(columns=['_sa_instance_state'], errors='ignore')
    costs_df = costs_df.drop(columns=['_sa_instance_state'], errors='ignore')
    
    df.replace('nan', np.nan, inplace=True)
    
    national_id_col = "patient_national_code"
    if national_id_col not in df.columns:
        national_id_col = "patient_name"
        if national_id_col not in df.columns:
            print("--- Debug: Neither patient_national_code nor patient_name found. ---")
            return {'kpi': kpi_data_formatted, 'graphs': graphs, 'insights': insights_text, 'recent_patients': []}

    df[national_id_col] = df[national_id_col].astype(str).str.strip()
    
    # Prepare cleaned dates for BOTH KPI and chart calculations to ensure consistency
    # Convert Persian dates to Gregorian for datetime operations
    df_cleaned_dates = df.copy()
    if 'date' in df_cleaned_dates.columns:
        def persian_to_gregorian_for_pandas(persian_date_str):
            if pd.isna(persian_date_str) or not persian_date_str:
                return None
            try:
                gregorian = convert_shamsi_to_gregorian(str(persian_date_str).replace('-', '/'))
                if gregorian:
                    return pd.to_datetime(gregorian, format='%Y/%m/%d', errors='coerce')
            except:
                pass
            return None
        
        df_cleaned_dates['date'] = df_cleaned_dates['date'].apply(persian_to_gregorian_for_pandas)
        # Drop invalid dates to ensure KPI and chart use the same dataset
        # This ensures total revenue in KPI card matches the sum of chart values
        df_cleaned_dates.dropna(subset=['date'], inplace=True)
    
    # Ensure total_payments is numeric and handle NaN the same way for both KPI and chart
    if 'total_payments' in df_cleaned_dates.columns:
        df_cleaned_dates['total_payments'] = pd.to_numeric(df_cleaned_dates['total_payments'], errors='coerce').fillna(0)
    
    # --- Intermediate Calculations ---
    # Use the SAME dataset for KPI calculations as will be used for charts
    # This ensures consistency between KPI card and chart
    total_revenue = calculate_total_revenue(df_cleaned_dates)
    total_ad_spend = calculate_total_costs(costs_df)
    net_profit = calculate_net_profit(total_revenue, total_ad_spend)
    
    total_orders = len(df_cleaned_dates)
    unique_patients_count = df_cleaned_dates[national_id_col].nunique()
    
    patient_counts = df_cleaned_dates[national_id_col].value_counts()
    new_customers_count = patient_counts[patient_counts == 1].count()
    retained_customers_count = patient_counts[patient_counts > 1].count()

    # --- KPI Calculations ---
    roi = calculate_roi(net_profit, total_ad_spend)
    roas = calculate_roas(total_revenue, total_ad_spend)
    aov = calculate_aov(total_revenue, total_orders)
    cac = calculate_cac(total_ad_spend, new_customers_count)
    
    purchase_frequency = calculate_purchase_frequency(total_orders, unique_patients_count)
    customer_lifetime_days = 365  # Assumption
    clv = calculate_clv(aov, purchase_frequency, customer_lifetime_days)
    clv_cac_ratio = calculate_clv_to_cac_ratio(clv, cac)
    clv_cac_status = 'سالم' if clv_cac_ratio >= 3 else 'نیاز به بهبود' if clv_cac_ratio >= 1 else 'ناسالم'
    
    retention_rate = calculate_customer_retention_rate(df_cleaned_dates, national_id_col)
    
    # Using the conversion rate definition from kpi_calculations.py: percentage of visits that resulted in a payment.
    conversion_rate = calculate_conversion_rate(df_cleaned_dates)

    # --- Other Analytics ---
    all_visits_data = db.session.query(Patient.patient_national_code, Patient.patient_name, Patient.date).filter(Patient.patient_national_code.isnot(None), Patient.patient_national_code != '').all()
    all_visits_df = pd.DataFrame(all_visits_data, columns=['patient_national_code', 'patient_name', 'date'])
    visit_intervals = calculate_days_between_first_two_visits(all_visits_df)

    top_visitors_list = []
    if not df.empty:
        top_counts = df[national_id_col].value_counts().nlargest(10)
        id_to_name_map = df.drop_duplicates(subset=[national_id_col]).set_index(national_id_col)['patient_name'].to_dict()
        for patient_id, count in top_counts.items():
            patient_name = id_to_name_map.get(patient_id, 'نامشخص')
            top_visitors_list.append({'name': patient_name, 'national_code': patient_id, 'count': count})

    service_analytics = get_service_analytics()
    most_popular_services = service_analytics['most_popular']
    most_profitable_services = service_analytics['highest_revenue']
    cost_type_breakdown = get_cost_breakdown_by_type()
    revenue_by_channel = get_revenue_by_acquisition_channel()
    # Convert Persian dates to Gregorian for functions that need datetime objects
    gregorian_from_dt = None
    gregorian_to_dt = None
    if persian_from:
        gregorian_from_str = convert_shamsi_to_gregorian(persian_from)
        if gregorian_from_str:
            gregorian_from_dt = datetime.strptime(gregorian_from_str, '%Y/%m/%d')
    if persian_to:
        gregorian_to_str = convert_shamsi_to_gregorian(persian_to)
        if gregorian_to_str:
            gregorian_to_dt = datetime.strptime(gregorian_to_str, '%Y/%m/%d')
    
    channel_profitability_data = calculate_channel_profitability(from_date=gregorian_from_dt, to_date=gregorian_to_dt)
    customer_distribution_data = get_channel_customer_distribution(from_date=gregorian_from_dt, to_date=gregorian_to_dt)
    channel_marketing_kpis_data = get_channel_marketing_kpis(from_date=gregorian_from_dt, to_date=gregorian_to_dt)

    # --- Graphs Data Preparation ---
    graphs = {
        'financial_summary': {'type': 'line', 'data': {'labels': [], 'datasets': [
            {'label': 'روند درآمد ماهانه', 'data': [], 'borderColor': '#5E81AC', 'backgroundColor': 'rgba(94, 129, 172, 0.2)', 'fill': True, 'tension': 0.3},
            {'label': 'روند هزینه ماهانه', 'data': [], 'borderColor': '#BF616A', 'backgroundColor': 'rgba(191, 97, 106, 0.2)', 'fill': True, 'tension': 0.3}
        ]}, 'options': {'responsive': True, 'maintainAspectRatio': False, 'plugins': {'title': {'display': True, 'text': 'روند درآمد و هزینه ماهانه'}}, 'scales': {'y': {'beginAtZero': True}}}},
        'acquisition_channel': {'type': 'bar', 'data': {'labels': [], 'datasets': [{'label': 'درآمد', 'data': [], 'backgroundColor': '#88C0D0'}]}, 'options': {'indexAxis': 'y', 'responsive': True, 'maintainAspectRatio': False, 'plugins': {'title': {'display': True, 'text': 'درآمد بر اساس کانال جذب'}}, 'scales': {'x': {'beginAtZero': True}}}},
        'cost_type_breakdown': {'type': 'pie', 'data': {'labels': [], 'datasets': [{'data': [], 'backgroundColor': ['#A3BE8C', '#B48EAD', '#81A1C1', '#BF616A', '#D08770']}]}, 'options': {'responsive': True, 'maintainAspectRatio': False, 'plugins': {'title': {'display': True, 'text': 'تفکیک هزینه بر اساس نوع'}}}},
        'profitable_services': {'type': 'bar', 'data': {'labels': [], 'datasets': [{'label': 'درآمد', 'data': [], 'backgroundColor': '#8FBCBB'}]}, 'options': {'indexAxis': 'y', 'responsive': True, 'maintainAspectRatio': False, 'plugins': {'title': {'display': True, 'text': 'سودآورترین خدمات'}}, 'scales': {'x': {'beginAtZero': True}}}},
        'popular_services': {'type': 'bar', 'data': {'labels': [], 'datasets': [{'label': 'تعداد', 'data': [], 'backgroundColor': '#B48EAD'}]}, 'options': {'indexAxis': 'y', 'responsive': True, 'maintainAspectRatio': False, 'plugins': {'title': {'display': True, 'text': 'محبوب‌ترین خدمات'}}, 'scales': {'x': {'beginAtZero': True}}}},
        'channel_customer_distribution': {'type': 'pie', 'data': {'labels': [], 'datasets': [{'data': [], 'backgroundColor': ['#FF6384', '#36A2EB', '#FFCE56', '#4BC0C0', '#9966FF', '#FF9F40', '#8D6E63', '#9CCC65', '#FF8A65', '#BA68C8']}]}, 'options': {'responsive': True, 'maintainAspectRatio': False, 'plugins': {'title': {'display': True, 'text': 'توزیع مشتریان بر اساس کانال جذب'}}}}
    }

    # df_cleaned_dates is already prepared above with invalid dates dropped
    # Use the same dataset for chart (already cleaned)
    df_for_chart = df_cleaned_dates

    if not df_for_chart.empty or not costs_df.empty:
        costs_df['created_at'] = pd.to_datetime(costs_df.get('created_at'), errors='coerce')

        # Determine if we should use daily or monthly grouping
        # If date range is within the same month, use daily; otherwise use monthly
        use_daily = False
        if persian_from and persian_to:
            try:
                from_parts = persian_from.split('/')
                to_parts = persian_to.split('/')
                if len(from_parts) >= 2 and len(to_parts) >= 2:
                    # Check if same year and month
                    if from_parts[0] == to_parts[0] and from_parts[1] == to_parts[1]:
                        use_daily = True
            except:
                pass

        if use_daily:
            # Group by day - use df_for_chart which has valid dates only
            # Ensure total_payments is numeric before grouping
            if not df_for_chart.empty:
                df_for_chart = df_for_chart.copy()
                df_for_chart['total_payments'] = pd.to_numeric(df_for_chart['total_payments'], errors='coerce').fillna(0)
            daily_revenue = df_for_chart.groupby(pd.Grouper(key='date', freq='D'))['total_payments'].sum() if not df_for_chart.empty else pd.Series(dtype='float64', index=pd.DatetimeIndex([]))
            daily_costs = costs_df.groupby(pd.Grouper(key='created_at', freq='D'))['amount'].sum() if not costs_df.empty else pd.Series(dtype='float64', index=pd.DatetimeIndex([]))
            
            combined_index = daily_revenue.index.union(daily_costs.index).sort_values()
            if not combined_index.empty:
                daily_revenue = daily_revenue.reindex(combined_index, fill_value=0)
                daily_costs = daily_costs.reindex(combined_index, fill_value=0)
                
                # Convert to Persian dates for labels (daily format: YYYY/MM/DD)
                persian_labels = []
                for date in combined_index:
                    gregorian_str = date.strftime('%Y/%m/%d')
                    persian_date = convert_gregorian_to_shamsi(gregorian_str)
                    if persian_date:
                        persian_labels.append(persian_date)
                    else:
                        persian_labels.append(date.strftime('%Y-%m-%d'))
                
                graphs['financial_summary']['data']['labels'] = persian_labels
                graphs['financial_summary']['data']['datasets'][0]['data'] = daily_revenue.tolist()
                graphs['financial_summary']['data']['datasets'][1]['data'] = daily_costs.tolist()
                graphs['financial_summary']['options']['plugins']['title']['text'] = 'روند درآمد و هزینه روزانه'
                graphs['financial_summary']['data']['datasets'][0]['label'] = 'روند درآمد روزانه'
                graphs['financial_summary']['data']['datasets'][1]['label'] = 'روند هزینه روزانه'
        else:
            # Group by month - use df_for_chart which has valid dates only
            # total_payments is already processed above (numeric, NaN filled with 0)
            monthly_revenue = df_for_chart.groupby(pd.Grouper(key='date', freq='ME'))['total_payments'].sum() if not df_for_chart.empty else pd.Series(dtype='float64', index=pd.DatetimeIndex([]))
            monthly_costs = costs_df.groupby(pd.Grouper(key='created_at', freq='ME'))['amount'].sum() if not costs_df.empty else pd.Series(dtype='float64', index=pd.DatetimeIndex([]))

            combined_index = monthly_revenue.index.union(monthly_costs.index).sort_values()
            if not combined_index.empty:
                monthly_revenue = monthly_revenue.reindex(combined_index, fill_value=0)
                monthly_costs = monthly_costs.reindex(combined_index, fill_value=0)
                # Convert Gregorian dates to Persian for chart labels with month names
                persian_month_names = {
                    '01': 'فروردین', '02': 'اردیبهشت', '03': 'خرداد',
                    '04': 'تیر', '05': 'مرداد', '06': 'شهریور',
                    '07': 'مهر', '08': 'آبان', '09': 'آذر',
                    '10': 'دی', '11': 'بهمن', '12': 'اسفند'
                }
                persian_labels = []
                for date in combined_index:
                    gregorian_str = date.strftime('%Y/%m/%d')
                    persian_date = convert_gregorian_to_shamsi(gregorian_str)
                    if persian_date:
                        # Format as YYYY-ماه for chart display (e.g., 1404-مهر)
                        persian_parts = persian_date.split('/')
                        if len(persian_parts) == 3:
                            year = persian_parts[0]
                            month_num = persian_parts[1]
                            month_name = persian_month_names.get(month_num, month_num)
                            persian_labels.append(f'{year}-{month_name}')
                        else:
                            persian_labels.append(persian_date)
                    else:
                        persian_labels.append(date.strftime('%Y-%m'))
                graphs['financial_summary']['data']['labels'] = persian_labels
                graphs['financial_summary']['data']['datasets'][0]['data'] = monthly_revenue.tolist()
                graphs['financial_summary']['data']['datasets'][1]['data'] = monthly_costs.tolist()
                graphs['financial_summary']['options']['plugins']['title']['text'] = 'روند درآمد و هزینه ماهانه'
                graphs['financial_summary']['data']['datasets'][0]['label'] = 'روند درآمد ماهانه'
                graphs['financial_summary']['data']['datasets'][1]['label'] = 'روند هزینه ماهانه'

    if revenue_by_channel:
        channel_df = pd.DataFrame(list(revenue_by_channel.items()), columns=['method_of_introduction', 'total_payments']).nlargest(10, 'total_payments')
        graphs['acquisition_channel']['data']['labels'] = channel_df['method_of_introduction'].tolist()
        graphs['acquisition_channel']['data']['datasets'][0]['data'] = channel_df['total_payments'].tolist()

    if cost_type_breakdown:
        cost_df = pd.DataFrame(list(cost_type_breakdown.items()), columns=['cost_type', 'amount'])
        graphs['cost_type_breakdown']['data']['labels'] = cost_df['cost_type'].tolist()
        graphs['cost_type_breakdown']['data']['datasets'][0]['data'] = cost_df['amount'].tolist()

    if most_profitable_services:
        graphs['profitable_services']['data']['labels'] = list(most_profitable_services.keys())
        graphs['profitable_services']['data']['datasets'][0]['data'] = list(most_profitable_services.values())
    
    if most_popular_services:
        graphs['popular_services']['data']['labels'] = list(most_popular_services.keys())
        graphs['popular_services']['data']['datasets'][0]['data'] = list(most_popular_services.values())
    
    graphs['channel_customer_distribution']['data']['labels'] = [d['channel_name'] for d in customer_distribution_data] if customer_distribution_data else []
    graphs['channel_customer_distribution']['data']['datasets'][0]['data'] = [d['customer_count'] for d in customer_distribution_data] if customer_distribution_data else []

    # --- Final Assembly for Template ---
    kpi_raw = {'roi': roi, 'clv': clv, 'cac': cac, 'retention_rate': retention_rate}
    insights_text = generate_executive_summary(kpi_raw)

    kpi_data_formatted = {
        'total_revenue': format_kpi(total_revenue, "{:,.0f} ریال"),
        'net_profit': format_kpi(net_profit, "{:,.0f} ریال"),
        'roi': format_kpi(roi, "{:.1f}%"),
        'roas': format_kpi(roas, "{:.1f}%"),
        'unique_patients': format_kpi(unique_patients_count),
        'cac': format_kpi(cac, "{:,.0f} ریال"),
        'aov': format_kpi(aov, "{:,.0f} ریال"),
        'clv': format_kpi(clv, "{:,.0f} ریال"),
        'clv_cac_ratio': format_kpi(clv_cac_ratio, "{:.1f}x"),
        'clv_cac_status': clv_cac_status,
        'retention_rate': format_kpi(retention_rate, "{:.1f}%"),
        'conversion_rate': format_kpi(conversion_rate, "{:.1f}%"),
        'most_profitable_services': {k: format_kpi(v, "{:,.0f} ریال") for k, v in most_profitable_services.items()},
        'most_popular_services': {k: format_kpi(v, "{} بار") for k, v in most_popular_services.items()},
        'top_visitors': top_visitors_list,
        'visit_intervals': visit_intervals,
        'channel_profitability': channel_profitability_data,
        'channel_marketing_kpis': channel_marketing_kpis_data,
        'customer_distribution': customer_distribution_data,
    }
    
    recent_patients = []
    if not df.empty:
        recent_patients_df = df.sort_values(by='date', ascending=False).head(5)
        recent_patients = recent_patients_df.to_dict('records')
        for patient in recent_patients:
            # Dates are already in Persian format, keep them as-is
            if 'date' in patient and patient['date'] is not None and pd.notna(patient['date']):
                patient['date'] = str(patient['date'])  # Keep Persian date format
            if 'created_at' in patient and patient['created_at'] is not None and pd.notna(patient['created_at']):
                patient['created_at'] = pd.to_datetime(patient['created_at']).strftime('%Y-%m-%d %H:%M:%S')

    final_kpi_data = sanitize_for_json(kpi_data_formatted)
    final_graphs = sanitize_for_json(graphs)
    final_recent_patients = sanitize_for_json(recent_patients)

    return {
        'kpi': final_kpi_data,
        'graphs': final_graphs,
        'insights': insights_text,
        'recent_patients': final_recent_patients
    }

def sanitize_for_json(data):
    """
    Recursively converts datetime, pandas Timestamp, numpy NaN, and float('inf') objects
    in a dictionary or list to JSON-compatible types (ISO 8601 strings or None).
    """
    if isinstance(data, dict):
        return {k: sanitize_for_json(v) for k, v in data.items()}
    elif isinstance(data, list):
        return [sanitize_for_json(elem) for elem in data]
    elif isinstance(data, (datetime, pd.Timestamp)):
        return data.isoformat()
    elif pd.isna(data): # Handles numpy NaN and pandas NaT
        return None
    elif isinstance(data, float) and (data == float('inf') or data == float('-inf')):
        return None # JSON does not support Infinity, -Infinity
    else:
        return data


# --- API Endpoints for DataTables.js ---
@app.route('/api/patients_data')
@login_required
def patients_data():
    query = Patient.query

    # Sorting
    sort_param = request.args.get('sort', 'date_desc')
    if sort_param == 'date_asc':
        query = query.order_by(Patient.date.asc())
    else:
        query = query.order_by(Patient.date.desc())

    # Date Range Filtering
    from_date_str = request.args.get('from')
    to_date_str = request.args.get('to')

    if from_date_str:
        # Normalize Persian date format and filter directly
        persian_from = from_date_str.replace('-', '/')
        query = query.filter(Patient.date >= persian_from)

    if to_date_str:
        # Normalize Persian date format and filter directly
        persian_to = to_date_str.replace('-', '/')
        query = query.filter(Patient.date <= persian_to)

    patients = query.all()
    data = []
    for p in patients:
        data.append({
            'id': p.id,
            'patient_name': p.patient_name,
            'patient_national_code': p.patient_national_code,
            'date': p.date, # Already in Persian format
            'total_payments': p.total_payments,
            'status': p.status,
            'services': p.services,
            'description': p.description,
            'created_at': gregorian_to_jalali(p.created_at) if p.created_at else ''
        })
    return jsonify({'data': data})

@app.route('/api/costs_data')
@login_required
def costs_data():
    query = Cost.query

    # Date Range Filtering
    from_date_str = request.args.get('from')
    to_date_str = request.args.get('to')

    if from_date_str:
        gregorian_from = convert_shamsi_to_gregorian(from_date_str)
        if gregorian_from:
            query = query.filter(Cost.created_at >= datetime.strptime(gregorian_from, '%Y/%m/%d'))

    if to_date_str:
        gregorian_to = convert_shamsi_to_gregorian(to_date_str)
        if gregorian_to:
            query = query.filter(Cost.created_at <= datetime.strptime(gregorian_to, '%Y/%m/%d').replace(hour=23, minute=59, second=59))

    costs = query.order_by(Cost.created_at.desc()).all()
    data = []
    for c in costs:
        data.append({
            'id': c.id,
            'category': c.category,
            'cost_type': c.cost_type,
            'amount': c.amount,
            'created_at': gregorian_to_jalali(c.created_at) if c.created_at else ''
        })
    return jsonify({'data': data})

# --- Routes ---
@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('analysis')) # Redirect to analysis (dashboard) after login
    
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            flash('ورود موفقیت‌آمیز بود!', 'success')
            next_page = request.args.get('next')
            return redirect(next_page or url_for('analysis')) # Redirect to analysis (dashboard) after login
        else:
            flash('نام کاربری یا رمز عبور اشتباه است.', 'danger')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('شما با موفقیت خارج شدید.', 'info')
    return redirect(url_for('login'))

@app.route('/', methods=['GET', 'POST'])
@login_required
def upload_file():
    if request.method == 'POST':
        file = request.files.get('file')
        if not file or file.filename == '':
            flash("فایلی انتخاب نشده است.", "danger")
            return redirect(request.url)
        if file and file.filename.endswith('.xlsx'):
            filename = str(uuid.uuid4()) + ".xlsx"
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            try:
                file.save(filepath)
                session['last_upload_source'] = file.filename
                success, error = process_excel_data(filepath)
                if error:
                    flash(error, "danger")
                    return jsonify({'success': False, 'message': error}), 500
                else:
                    flash("تمام داده‌های فایل با موفقیت پردازش و در سیستم ذخیره شد.", "success")
                    # Emit KPI update after successful data processing
                    kpi_data = calculate_and_emit_kpis(sort_param=request.args.get('sort', 'date_desc'),
                                                       from_date_str=request.args.get('from'),
                                                       to_date_str=request.args.get('to'))
                    return jsonify({'success': True, 'message': "تمام داده‌های فایل با موفقیت پردازش و در سیستم ذخیره شد.", 'kpi_data': kpi_data}), 200
            finally:
                if os.path.exists(filepath):
                    os.remove(filepath)
    return render_template('index.html')

@app.route('/api/upload-from-sheet', methods=['POST'])
@login_required
def upload_from_sheet():
    data = request.get_json()
    sheet_url = data.get('sheetUrl')

    if not sheet_url:
        return jsonify({'success': False, 'message': 'URL گوگل شیت الزامی است.'}), 400

    if not re.match(r'^https://docs\.google\.com/spreadsheets/d/[a-zA-Z0-9-_]+/.*', sheet_url):
        return jsonify({'success': False, 'message': 'لینک وارد شده یک لینک معتبر گوگل شیت نیست.'}), 400

    success, error = process_google_sheet_url(sheet_url)
    if success:
        session['last_upload_source'] = 'از گوگل شیت'
        flash("تمام داده‌های فایل گوگل شیت با موفقیت پردازش و در سیستم ذخیره شد.", "success")
        # Emit KPI update after successful data processing
        kpi_data = calculate_and_emit_kpis(sort_param=request.args.get('sort', 'date_desc'),
                                           from_date_str=request.args.get('from'),
                                           to_date_str=request.args.get('to'))
        return jsonify({'success': True, 'message': 'داده‌ها با موفقیت از گوگل شیت وارد شد.', 'kpi_data': kpi_data}), 200
    else:
        flash(error, "danger")
        return jsonify({'success': False, 'message': error}), 500

@app.route('/api/monthly_summary')
@login_required
def monthly_summary():
    # This endpoint is now primarily for initial chart rendering or direct API calls if needed.
    # Real-time updates will come via SocketIO.
    kpi_and_graph_data = calculate_all_kpis()
    # Extract only the graph data relevant for this endpoint if needed, or refactor frontend to use socketio data
    # For now, return the monthly revenue/cost data as before for compatibility
    return jsonify(kpi_and_graph_data['graphs'].get('financial_summary', {'labels': [], 'datasets': []}))

@app.route('/overview')
@login_required
def overview():
    # This route is now effectively replaced by /analysis for the main dashboard view
    # It can be kept as a redirect or removed if not needed.
    return redirect(url_for('analysis'))

@app.route('/add-record', methods=['GET', 'POST'])
@login_required
def add_record():
    if request.method == 'POST':
        def get_form_value(field_name):
            value = request.form.get(field_name, '').strip()
            return value if value else None

        visit_date_str = request.form.get('visit_date')
        formatted_date = None
        if visit_date_str:
            # Keep in Persian format, just normalize
            formatted_date = visit_date_str.replace('-', '/')
        else:
            formatted_date = None

        new_patient = Patient(
            patient_name=get_form_value('patient_name'),
            patient_number=get_form_value('patient_number'),
            patient_national_code=get_form_value('national_code'),
            date=formatted_date,
            schedule_time=get_form_value('visit_time'),
            duration_minutes=to_int(request.form.get('duration_minutes')),
            visit_type=get_form_value('visit_type'),
            status=get_form_value('visit_status'),
            channel_id=to_int(request.form.get('acquisition_channel_id')), # Ensure channel_id is an integer
            referrer_name=get_form_value('referrer_name'),
            services=get_form_value('services'),
            goods=get_form_value('products'),
            description=get_form_value('description'),
            service_revenue=to_float(request.form.get('service_income')),
            goods_revenue=to_float(request.form.get('product_income')),
            total_discounts=to_float(request.form.get('total_discounts')),
            patient_debt=to_float(request.form.get('patient_debt')),
            card_reader=to_float(request.form.get('pos_payment')),
            total_payments=to_float(request.form.get('total_payments')),
            created_at=datetime.utcnow()
        )
        db.session.add(new_patient)
        db.session.commit()
        
        # Emit KPI update after successful data submission
        kpi_data = calculate_and_emit_kpis(sort_param=request.args.get('sort', 'date_desc'),
                                           from_date_str=request.args.get('from'),
                                           to_date_str=request.args.get('to'))
        return jsonify({'success': True, 'message': 'بیمار جدید با موفقیت ثبت شد!', 'kpi_data': kpi_data})
        
    return render_template('add_record.html')

@app.route('/add-cost', methods=['GET', 'POST'])
@login_required
def add_cost():
    if request.method == 'POST':
        try:
            category = request.form.get('category')
            cost_type = request.form.get('cost_type')
            amount = to_float(request.form.get('amount'))
            channel_id = request.form.get('channel_id')

            if channel_id:
                try:
                    channel_id = int(channel_id)
                except ValueError:
                    channel_id = None
            else:
                channel_id = None

            if category and amount > 0:
                new_cost = Cost(
                    category=category,
                    cost_type=cost_type,
                    amount=amount,
                    created_at=datetime.utcnow(),
                    channel_id=channel_id
                )
                db.session.add(new_cost)
                db.session.commit()
                kpi_data = calculate_and_emit_kpis(sort_param=request.args.get('sort', 'date_desc'),
                                                   from_date_str=request.args.get('from'),
                                                   to_date_str=request.args.get('to'))
                return jsonify({'success': True, 'message': 'هزینه جدید با موفقیت اضافه شد.', 'kpi_data': kpi_data})
            else:
                return jsonify({'success': False, 'message': 'لطفاً تمام فیلدها را به درستی پر کنید.'}), 400
        except Exception as e:
            db.session.rollback()
            print(f"Error adding cost: {e}")
            traceback.print_exc()
            return jsonify({'success': False, 'message': f'خطا در ثبت هزینه: {str(e)}'}), 500
    channels = AcquisitionChannel.query.order_by(AcquisitionChannel.name).all()
    return render_template('add_cost.html', channels=channels)

@app.route('/manage-channels', methods=['GET'])
@login_required
def manage_channels():
    channels = AcquisitionChannel.query.order_by(AcquisitionChannel.name).all()
    return render_template('manage_channels.html', channels=channels)

@app.route('/add-channel', methods=['POST'])
@login_required
def add_channel():
    channel_name = request.form.get('channel_name').strip()
    if not channel_name:
        flash('نام کانال نمی‌تواند خالی باشد.', 'danger')
    else:
        existing_channel = AcquisitionChannel.query.filter_by(name=channel_name).first()
        if existing_channel:
            flash('این کانال قبلاً ثبت شده است.', 'danger')
        else:
            new_channel = AcquisitionChannel(name=channel_name)
            db.session.add(new_channel)
            db.session.commit()
            flash('کانال جدید با موفقیت اضافه شد.', 'success')
    return redirect(url_for('manage_channels'))

@app.route('/update-channel/<int:channel_id>', methods=['POST'])
@login_required
def update_channel(channel_id):
    channel = AcquisitionChannel.query.get_or_404(channel_id)
    new_name = request.form.get('new_name').strip()
    if not new_name:
        flash('نام کانال نمی‌تواند خالی باشد.', 'danger')
    else:
        existing_channel = AcquisitionChannel.query.filter(AcquisitionChannel.name == new_name, AcquisitionChannel.id != channel_id).first()
        if existing_channel:
            flash('این نام کانال قبلاً استفاده شده است.', 'danger')
        else:
            channel.name = new_name
            db.session.commit()
            flash('نام کانال با موفقیت به‌روزرسانی شد.', 'success')
    return redirect(url_for('manage_channels'))

@app.route('/delete-channel/<int:channel_id>', methods=['POST'])
@login_required
def delete_channel(channel_id):
    channel = AcquisitionChannel.query.get_or_404(channel_id)
    # Before deleting, set channel_id to NULL for all patients associated with this channel
    # This is handled by ondelete='SET NULL' in the ForeignKey definition, but explicit handling
    # might be desired for more complex scenarios or if the FK constraint is not set up this way.
    # For now, relying on the FK constraint.
    db.session.delete(channel)
    db.session.commit()
    flash('کانال با موفقیت حذف شد.', 'success')
    return redirect(url_for('manage_channels'))

@app.route('/api/channels')
@login_required
def get_channels_api():
    channels = AcquisitionChannel.query.order_by(AcquisitionChannel.name).all()
    return jsonify([{'id': channel.id, 'name': channel.name} for channel in channels])

@app.route('/notes', methods=['GET', 'POST'])
@login_required
def notes():
    if request.method == 'POST':
        new_note_text = request.form.get('new_note')
        if new_note_text:
            new_note = Note(
                text=new_note_text,
                created_at=datetime.utcnow()
            )
            db.session.add(new_note)
            db.session.commit()
            flash('یادداشت جدید با موفقیت اضافه شد.', 'success')
            return redirect(url_for('notes'))
            
    notes_list = Note.query.order_by(Note.created_at.desc()).all()
    return render_template('notes.html', notes=notes_list)

@app.route('/edit-note/<note_id>', methods=['POST'])
@login_required
def edit_note(note_id):
    note_text = request.form.get('note_text')
    note = Note.query.get(note_id)
    if note and note_text:
        note.text = note_text
        db.session.commit()
        flash('یادداشت با موفقیت ویرایش شد.', 'success')
    else:
        flash('ویرایش یادداشت با خطا مواجه شد.', 'danger')
    return redirect(url_for('notes'))

@app.route('/delete-note/<note_id>', methods=['POST'])
@login_required
def delete_note(note_id):
    note = Note.query.get(note_id)
    if note:
        db.session.delete(note)
        db.session.commit()
        flash('یادداشت با موفقیت حذف شد.', 'success')
    else:
        flash('حذف یادداشت با خطا مواجه شد.', 'danger')
    return redirect(url_for('notes'))


@app.route('/delete-all-data', methods=['POST'])
@login_required
def delete_all_data():
    try:
        # Delete all data except for users
        db.session.query(AcquisitionChannel).delete()
        db.session.query(Patient).delete()
        db.session.query(Cost).delete()
        db.session.query(Note).delete()
        db.session.commit()
        flash('All data except user information has been deleted.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error deleting data: {str(e)}', 'danger')
    return redirect(url_for('analysis'))


# --- Main Analysis Dashboard Route ---
@app.route('/analysis')
@login_required
def analysis():
    start_time = time.time()
    
    # Get query parameters
    sort_param = request.args.get('sort', 'date_desc')
    from_date_str = request.args.get('from', '').strip() or None
    to_date_str = request.args.get('to', '').strip() or None

    gregorian_from = None
    gregorian_to = None

    # Initial load of KPIs and graphs with filtering and sorting
    kpi_and_graph_data = calculate_all_kpis(
        sort_param=sort_param,
        from_date_str=from_date_str,
        to_date_str=to_date_str
    )

    end_time = time.time()
    print(f"--- Debug: Graphs data before rendering template: {kpi_and_graph_data['graphs']} ---") # Added debug print
    
    # Pass query parameters to the template to maintain state in the form
    return render_template('marketing_analysis.html', 
                           kpi=kpi_and_graph_data['kpi'], 
                           graphs=kpi_and_graph_data['graphs'], 
                           insights=kpi_and_graph_data['insights'], 
                           recent_patients=kpi_and_graph_data['recent_patients'],
                           sort=sort_param,
                           from_date=from_date_str,
                           to_date=to_date_str)

# --- Flask CLI Commands ---
@app.cli.command('create-user')
def create_user_command():
    """Creates a new user account."""
    username = input("Enter username: ")
    password = input("Enter password: ")
    
    if User.query.filter_by(username=username).first():
        print(f"User '{username}' already exists.")
        return

    hashed_password = generate_password_hash(password)
    new_user = User(username=username, password_hash=hashed_password)
    db.session.add(new_user)
    db.session.commit()
    print(f"User '{username}' created successfully.")

if __name__ == '__main__':
    socketio.run(app, port=3001, debug=True, allow_unsafe_werkzeug=True)
