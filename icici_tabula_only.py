#!/usr/bin/env python3
"""
ICICI-focused PDF to Excel converter using only Tabula (avoiding cv2 issues)
"""

import pandas as pd
import tabula
import re
from datetime import datetime
import sys
import argparse

def is_valid_date(date_str, locale="US"):
    """Check if string is a valid date"""
    if not date_str or str(date_str).strip() in ['', 'nan', 'NaN']:
        return False
    
    date_patterns = [
        r'^\d{2}-\d{2}-\d{4}$',  # DD-MM-YYYY
        r'^\d{1,2}-\d{1,2}-\d{4}$',  # D-M-YYYY
        r'^\d{2}/\d{2}/\d{4}$',  # DD/MM/YYYY
    ]
    
    return any(re.match(pattern, str(date_str).strip()) for pattern in date_patterns)

def is_valid_amount_global(amount_str, locale="US"):
    """Check if string represents a valid amount"""
    if not amount_str or str(amount_str).strip() in ['', 'nan', 'NaN']:
        return False
    
    clean_str = str(amount_str).strip().replace(',', '').replace(' ', '')
    
    try:
        float(clean_str)
        return True
    except (ValueError, TypeError):
        return False

def detect_icici_format(df):
    """Detect if dataframe contains ICICI bank format patterns"""
    indicators = 0
    total_text = ""
    
    # Convert all data to text for analysis
    for col in df.columns:
        col_text = ' '.join(df[col].astype(str).tolist())
        total_text += " " + col_text
    
    # Look for ICICI-specific patterns
    patterns = [
        r'MOBILE\s+BANKING',
        r'/ICI[a-f0-9]+',
        r'UPI.*?/.*?/',
        r'LIMITE/',
        r'PAYMENTS/'
    ]
    
    for pattern in patterns:
        if re.search(pattern, total_text, re.IGNORECASE):
            indicators += 1
    
    has_mode_col = 'Mode' in [str(col).strip() for col in df.columns]
    has_particulars = 'Particulars' in [str(col).strip() for col in df.columns]
    
    result = indicators >= 2
    print(f"[debug] ICICI format detection: indicators={indicators}, mode_col={has_mode_col}, particulars={has_particulars}, result={result}")
    
    return result

def fix_icici_column_splits(df):
    """Fix MOBILE BANKING and other column splits specific to ICICI"""
    print(f"[debug] Fixing ICICI column splits for {len(df)} rows")
    
    df_work = df.copy()
    fixes_made = 0
    
    for idx in range(len(df_work)):
        # Get all values in the row as strings
        row_values = [str(df_work.iloc[idx, col_idx]).strip() for col_idx in range(len(df_work.columns))]
        
        # Look for MOBILE BANKING split
        mobile_idx = -1
        banking_idx = -1
        
        for i, val in enumerate(row_values):
            if val == 'MOBILE':
                mobile_idx = i
            elif val == 'BANKING':
                banking_idx = i
        
        # If we found both MOBILE and BANKING in the same row
        if mobile_idx >= 0 and banking_idx >= 0:
            # Merge them in the first column (usually Description)
            df_work.iloc[idx, mobile_idx] = 'MOBILE BANKING'
            df_work.iloc[idx, banking_idx] = ''  # Clear the BANKING
            fixes_made += 1
            print(f"[debug] Fixed MOBILE BANKING split at row {idx}")
    
    print(f"[debug] Made {fixes_made} column split fixes")
    return df_work

def consolidate_icici_transactions(df, locale="US"):
    """ICICI-specific transaction consolidation"""
    print(f"[debug] Starting ICICI transaction consolidation from {len(df)} rows")
    
    if len(df) == 0:
        return df
    
    # Fix column splits first
    df_work = fix_icici_column_splits(df)
    
    consolidated = []
    current = None
    
    for idx, row in df_work.iterrows():
        date_str = str(row.get("Date", "")).strip()
        has_date = is_valid_date(date_str, locale)
        
        # Check for amounts
        has_amount = any(is_valid_amount_global(str(row.get(col, "")), locale) 
                        for col in ["Debit", "Credit", "Balance"])
        
        # Get description content
        desc_text = str(row.get("Description", "")).strip()
        mode_text = str(row.get("Mode", "")).strip()
        
        print(f"[debug] Row {idx}: date='{date_str[:10]}' has_date={has_date}, has_amount={has_amount}, desc='{desc_text[:30]}'")
        
        # Start new transaction if we have a valid date
        if has_date and date_str:
            # Save previous transaction
            if current:
                consolidated.append(current)
            
            # Start new transaction
            current = row.to_dict()
            
            # Combine mode and description
            if mode_text and desc_text:
                current["Description"] = f"{mode_text} {desc_text}".strip()
            elif mode_text:
                current["Description"] = mode_text
            elif desc_text:
                current["Description"] = desc_text
        
        elif current is not None:
            # Continuation row - merge content
            current_desc = str(current.get("Description", "")).strip()
            
            # Merge descriptions
            if desc_text and desc_text not in current_desc:
                current_desc = f"{current_desc} {desc_text}".strip()
            if mode_text and mode_text not in current_desc:
                current_desc = f"{current_desc} {mode_text}".strip()
            
            current["Description"] = current_desc
            
            # Update amounts if missing
            for amt_col in ["Debit", "Credit", "Balance"]:
                if amt_col in current and amt_col in row.index:
                    current_val = str(current.get(amt_col, "")).strip()
                    row_val = str(row.get(amt_col, "")).strip()
                    
                    if not is_valid_amount_global(current_val, locale) and is_valid_amount_global(row_val, locale):
                        current[amt_col] = row_val
    
    # Add the last transaction
    if current:
        consolidated.append(current)
    
    print(f"[debug] ICICI consolidated {len(consolidated)} transactions from {len(df)} rows")
    
    if not consolidated:
        print("[debug] No transactions found during ICICI consolidation")
        return pd.DataFrame()
    
    return pd.DataFrame(consolidated)

def clean_dataframe(df, locale="US"):
    """Clean and standardize dataframe"""
    print(f"[debug] Starting cleaning for dataframe with shape {df.shape}")
    
    if len(df) == 0:
        return df
    
    # Remove empty rows
    df = df.dropna(how='all')
    print(f"[debug] After removing empty rows: {df.shape}")
    
    # Remove rows that look like headers or summaries
    mask = df.apply(lambda row: any('total' in str(cell).lower() or 
                                   'summary' in str(cell).lower() or
                                   'balance brought forward' in str(cell).lower()
                                   for cell in row), axis=1)
    df = df[~mask]
    print(f"[debug] After removing header/summary rows: {df.shape}")
    
    # Detect ICICI format
    is_icici = detect_icici_format(df)
    
    # Map columns to standard format
    standard_columns = ['Date', 'Description', 'Debit', 'Credit', 'Balance']
    
    # Simple column mapping based on position and content
    if len(df.columns) >= 3:
        if len(df.columns) == 4:
            # Assume: Date, Description, Amount, Balance
            df.columns = ['Date', 'Description', 'Credit', 'Balance']
        elif len(df.columns) == 5:
            # Assume: Date, Description, Debit, Credit, Balance
            df.columns = ['Date', 'Description', 'Debit', 'Credit', 'Balance']
        else:
            # Fallback mapping
            col_mapping = {}
            for i, col in enumerate(df.columns):
                if i < len(standard_columns):
                    col_mapping[col] = standard_columns[i]
            df = df.rename(columns=col_mapping)
    
    # Ensure we have the required columns
    for col in standard_columns:
        if col not in df.columns:
            df[col] = ''
    
    df = df[standard_columns]
    print(f"[debug] After column mapping: {df.shape}, columns: {list(df.columns)}")
    
    # Apply ICICI-specific consolidation
    if is_icici:
        print("[debug] ICICI format detected, applying enhanced processing")
        df = consolidate_icici_transactions(df, locale)
    else:
        print("[debug] Generic format, using standard consolidation")
    
    return df

def extract_tables_with_tabula(pdf_path):
    """Extract tables using only tabula"""
    print("[info] Using Tabula for extraction...")
    
    try:
        # Extract all tables from all pages
        tables = tabula.read_pdf(pdf_path, pages='all', multiple_tables=True, pandas_options={'header': None})
        print(f"[info] Extracted {len(tables)} tables with Tabula")
        return tables
    except Exception as e:
        print(f"[error] Tabula extraction failed: {e}")
        return []

def main():
    parser = argparse.ArgumentParser(description='Convert ICICI PDF to Excel (Tabula only)')
    parser.add_argument('pdf_file', help='Input PDF file path')
    parser.add_argument('output_file', help='Output Excel file path')
    parser.add_argument('--locale', default='IN', choices=['US', 'IN', 'AUTO'], help='Number format locale')
    
    args = parser.parse_args()
    
    print(f"[info] Processing: {args.pdf_file} → {args.output_file}")
    
    # Extract tables
    tables = extract_tables_with_tabula(args.pdf_file)
    
    if not tables:
        print("[error] No tables extracted!")
        return 1
    
    all_data = []
    
    # Process each table
    for i, table in enumerate(tables):
        print(f"[debug] Processing table {i+1}: shape {table.shape}")
        
        if len(table) < 2:  # Skip tables with too few rows
            continue
        
        # Clean the table
        cleaned = clean_dataframe(table, args.locale)
        
        if len(cleaned) > 0:
            all_data.append(cleaned)
            print(f"[info] Cleaned table {i+1}: {len(cleaned)} transactions")
        else:
            print(f"[warn] Table {i+1} became empty after cleaning")
    
    if not all_data:
        print("[error] No data found!")
        return 1
    
    # Combine all tables
    final_data = pd.concat(all_data, ignore_index=True)
    print(f"[info] Combined data: {len(final_data)} total transactions")
    
    # Clean up dates and amounts
    if 'Date' in final_data.columns:
        final_data['Date'] = pd.to_datetime(final_data['Date'], errors='coerce')
    
    # Save to Excel
    final_data.to_excel(args.output_file, index=False)
    print(f"[✓] Saved {len(final_data)} transactions → {args.output_file}")
    
    # Show some stats
    if 'Balance' in final_data.columns:
        valid_balances = final_data['Balance'].apply(lambda x: is_valid_amount_global(str(x), args.locale)).sum()
        print(f"[info] Valid balance entries: {valid_balances}/{len(final_data)}")
    
    if 'Date' in final_data.columns:
        valid_dates = final_data['Date'].notna().sum()
        print(f"[info] Valid date entries: {valid_dates}/{len(final_data)}")
    
    return 0

if __name__ == "__main__":
    sys.exit(main())
