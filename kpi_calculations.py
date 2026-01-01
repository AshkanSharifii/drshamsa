"""
This module provides functions to calculate various Key Performance Indicators (KPIs)
for a CRM system. The functions are designed to work with pandas DataFrames
as input.
"""
import pandas as pd
import numpy as np

# --- Core Financial KPIs ---

def calculate_total_revenue(patients_df: pd.DataFrame) -> float:
    """
    Calculates the total revenue from all patient payments.

    Args:
        patients_df: DataFrame with patient data, must include 'total_payments'.

    Returns:
        Total revenue as a float.
    """
    if 'total_payments' not in patients_df.columns:
        return 0.0
    return pd.to_numeric(patients_df['total_payments'], errors='coerce').fillna(0).sum()

def calculate_total_costs(costs_df: pd.DataFrame) -> float:
    """
    Calculates the total costs from the costs data.

    Args:
        costs_df: DataFrame with cost data, must include 'amount'.

    Returns:
        Total costs as a float.
    """
    if 'amount' not in costs_df.columns:
        return 0.0
    return pd.to_numeric(costs_df['amount'], errors='coerce').fillna(0).sum()

def calculate_net_profit(total_revenue: float, total_costs: float) -> float:
    """
    Calculates the net profit.

    Args:
        total_revenue: Total revenue.
        total_costs: Total costs.

    Returns:
        Net profit as a float.
    """
    return total_revenue - total_costs

def calculate_roi(net_profit: float, total_costs: float) -> float:
    """
    Calculates the Return on Investment (ROI).

    Args:
        net_profit: Net profit.
        total_costs: Total costs.

    Returns:
        ROI as a percentage.
    """
    if total_costs == 0:
        return 0.0
    return (net_profit / total_costs) * 100

def calculate_roas(total_revenue: float, total_costs: float) -> float:
    """
    Calculates the Return on Ad Spend (ROAS).

    Args:
        total_revenue: Total revenue.
        total_costs: Total costs (assuming all costs are ad spend).

    Returns:
        ROAS as a percentage.
    """
    if total_costs == 0:
        return 0.0
    return (total_revenue / total_costs) * 100

# --- Customer-centric KPIs ---

def calculate_cac(total_costs: float, new_customers_count: int) -> float:
    """
    Calculates the Customer Acquisition Cost (CAC).

    Args:
        total_costs: Total marketing and sales costs.
        new_customers_count: Number of new customers acquired.

    Returns:
        CAC as a float.
    """
    if new_customers_count == 0:
        return 0.0
    return total_costs / new_customers_count

def calculate_new_customers(patients_df: pd.DataFrame, national_id_col: str = 'patient_national_code') -> int:
    """
    Calculates the number of new customers in the given period.
    A new customer is defined as a customer whose first visit is within the period.
    """
    if national_id_col not in patients_df.columns or 'date' not in patients_df.columns:
        return 0
    
    df = patients_df.copy()
    # Convert Persian dates to Gregorian for pandas datetime operations
    def convert_persian_to_datetime(persian_date_str):
        if pd.isna(persian_date_str) or not persian_date_str:
            return pd.NaT
        try:
            from utils import convert_shamsi_to_gregorian
            gregorian = convert_shamsi_to_gregorian(str(persian_date_str).replace('-', '/'))
            if gregorian:
                return pd.to_datetime(gregorian, format='%Y/%m/%d', errors='coerce')
        except:
            pass
        return pd.NaT
    
    df['date'] = df['date'].apply(convert_persian_to_datetime)
    df = df.dropna(subset=['date', national_id_col])

    if df.empty:
        return 0

    df['first_visit_date'] = df.groupby(national_id_col)['date'].transform('min')
    new_customers_df = df[df['date'] == df['first_visit_date']]
    return new_customers_df[national_id_col].nunique()


def calculate_aov(total_revenue: float, total_visits: int) -> float:
    """
    Calculates the Average Order Value (AOV).

    Args:
        total_revenue: Total revenue.
        total_visits: Total number of visits (or orders).

    Returns:
        AOV as a float.
    """
    if total_visits == 0:
        return 0.0
    return total_revenue / total_visits

def calculate_customer_retention_rate(patients_df: pd.DataFrame, national_id_col: str = 'patient_national_code') -> float:
    """
    Calculates the customer retention rate.
    This is the percentage of customers who have made more than one visit.

    Args:
        patients_df: DataFrame with patient data.
        national_id_col: The column name for the unique customer identifier.

    Returns:
        Customer retention rate as a percentage.
    """
    if national_id_col not in patients_df.columns:
        return 0.0
    
    customer_counts = patients_df[national_id_col].value_counts()
    if customer_counts.empty:
        return 0.0
        
    retained_customers = (customer_counts > 1).sum()
    total_customers = customer_counts.nunique()
    
    if total_customers == 0:
        return 0.0
        
    return (retained_customers / total_customers) * 100

def calculate_conversion_rate(patients_df: pd.DataFrame) -> float:
    """
    Calculates the conversion rate based on successful transactions and total leads.

    Args:
        patients_df: DataFrame with patient data. Expected columns:
                     'status' (for successful transactions, e.g., 'visited'),
                     'channel' and 'sell_out' (for total leads from advertising channels),
                     or 'patient_national_code' (for total leads as unique registrations).

    Returns:
        Conversion rate as a percentage.
    """
    if patients_df.empty:
        return 0.0

    # Calculate successful_transactions
    successful_transactions = 0
    if 'status' in patients_df.columns:
        successful_transactions = patients_df[patients_df['status'] == 'visited'].shape[0]
    else:
        # Fallback if 'status' column is not present, or if 'visited' status is not applicable
        # This might need further clarification from the user if this fallback is not desired.
        # For now, assuming 0 if status column is missing.
        pass

    # Calculate total_leads
    total_leads = 0
    if 'channel' in patients_df.columns and 'sell_out' in patients_df.columns:
        # Sum of Sell-out values for each advertising channel
        total_leads = pd.to_numeric(patients_df['sell_out'], errors='coerce').fillna(0).sum()
    elif 'patient_national_code' in patients_df.columns:
        # Total number of people who have registered the form (unique patients)
        total_leads = patients_df['patient_national_code'].nunique()
    else:
        # Fallback: total number of entries in the dataframe
        total_leads = len(patients_df)

    if total_leads == 0:
        return 0.0

    return (successful_transactions / total_leads) * 100
def calculate_clv(aov: float, purchase_frequency: float, customer_lifetime: float) -> float:
    """
    Calculates the Customer Lifetime Value (CLV).

    Args:
        aov: Average Order Value.
        purchase_frequency: The average number of purchases per customer per period.
        customer_lifetime: The average duration a customer remains active.

    Returns:
        CLV as a float.
    """
    return aov * purchase_frequency * customer_lifetime

def calculate_purchase_frequency(total_visits: int, unique_customers: int) -> float:
    """
    Calculates the purchase frequency.
    """
    if unique_customers == 0:
        return 0.0
    return total_visits / unique_customers

def calculate_clv_to_cac_ratio(clv: float, cac: float) -> float:
    """
    Calculates the CLV to CAC ratio.
    """
    if cac == 0:
        return np.inf
    return clv / cac

# --- Operational KPIs ---

def calculate_days_between_first_two_visits(patients_df: pd.DataFrame, national_id_col: str = 'patient_national_code'):
    """
    Calculates the average number of days between the first and second visit for returning customers.
    
    Args:
        patients_df: DataFrame with all patient visit data.
        national_id_col: The column name for the unique customer identifier.
        
    Returns:
        A sorted list of dictionaries with patient info and interval days.
    """
    if national_id_col not in patients_df.columns or 'date' not in patients_df.columns:
        return []

    df = patients_df[['patient_name', national_id_col, 'date']].copy()
    # Convert Persian dates to Gregorian for pandas datetime operations
    def convert_persian_to_datetime(persian_date_str):
        if pd.isna(persian_date_str) or not persian_date_str:
            return pd.NaT
        try:
            from utils import convert_shamsi_to_gregorian
            gregorian = convert_shamsi_to_gregorian(str(persian_date_str).replace('-', '/'))
            if gregorian:
                return pd.to_datetime(gregorian, format='%Y/%m/%d', errors='coerce')
        except:
            pass
        return pd.NaT
    
    df['date'] = df['date'].apply(convert_persian_to_datetime)
    df.dropna(subset=['date', national_id_col], inplace=True)

    if df.empty:
        return []

    df.sort_values([national_id_col, 'date'], inplace=True)
    
    # Get the first two visits for each patient
    first_two_visits = df.groupby(national_id_col).head(2)
    
    # Get the first and second visit dates
    first_visits = first_two_visits.groupby(national_id_col).first().reset_index()
    second_visits = first_two_visits.groupby(national_id_col).nth(1).reset_index()
    
    # Merge to calculate the interval
    merged = pd.merge(first_visits, second_visits, on=national_id_col, suffixes=('_first', '_second'))
    
    if merged.empty:
        return []
        
    merged['interval_days'] = (merged['date_second'] - merged['date_first']).dt.days
    
    # Prepare the output
    result = merged[[national_id_col, 'patient_name_first', 'interval_days']]
    result.rename(columns={'patient_name_first': 'name', national_id_col: 'national_code'}, inplace=True)
    
    return result.sort_values('interval_days').to_dict('records')


def calculate_cpo(total_costs: float, services_df: pd.DataFrame) -> float:
    """
    Calculates the Cost Per Order (CPO).
    Assumes each service is an "order".
    """
    if services_df.empty:
        return 0.0
    total_orders = len(services_df)
    return total_costs / total_orders if total_orders > 0 else 0.0
