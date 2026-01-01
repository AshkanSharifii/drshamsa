import pandas as pd
import numpy as np
import re
import jdatetime
from datetime import datetime

def to_float(value):
    try:
        return float(value)
    except (ValueError, TypeError):
        return 0.0

def to_int(value):
    try:
        return int(float(value))
    except (ValueError, TypeError):
        return 0

def format_kpi(value, format_string="{:,.0f}", default_value="--"):
    if value is None or pd.isna(value) or np.isinf(value):
        return default_value
    try:
        if '%' in format_string:
            return format_string.format(value)
        return format_string.format(float(value))
    except (ValueError, TypeError):
        return default_value

def extract_national_code(text):
    if not isinstance(text, str): return ''
    match = re.search(r'کد ملی بیمار: (\d+)', text)
    return match.group(1) if match else ''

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

def convert_gregorian_to_shamsi(gregorian_date_str):
    """
    این تابع یک تاریخ میلادی به فرمت رشته‌ای ('YYYY/MM/DD' or 'YYYY-MM-DD') می‌گیرد 
    و آن را به تاریخ شمسی با فرمت 'YYYY/MM/DD' تبدیل می‌کند.
    """
    if not isinstance(gregorian_date_str, str): return None
    for fmt in ('%Y/%m/%d', '%Y-%m-%d'):
        try:
            gregorian_date = datetime.strptime(gregorian_date_str, fmt).date()
            jalali_date = jdatetime.date.fromgregorian(date=gregorian_date)
            return jalali_date.strftime('%Y/%m/%d')
        except (ValueError, TypeError):
            continue
    return None

def compare_persian_dates(date1_str, date2_str):
    """
    مقایسه دو تاریخ شمسی. 
    Returns: -1 if date1 < date2, 0 if date1 == date2, 1 if date1 > date2
    """
    if not date1_str or not date2_str:
        return None
    try:
        # Normalize format
        d1 = date1_str.replace('-', '/')
        d2 = date2_str.replace('-', '/')
        
        # Parse as Persian dates
        date1 = jdatetime.datetime.strptime(d1, '%Y/%m/%d').date()
        date2 = jdatetime.datetime.strptime(d2, '%Y/%m/%d').date()
        
        if date1 < date2:
            return -1
        elif date1 > date2:
            return 1
        else:
            return 0
    except (ValueError, TypeError):
        return None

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
