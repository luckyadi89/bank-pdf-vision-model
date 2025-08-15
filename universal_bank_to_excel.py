#!/usr/bin/env python3
import argparse, os, re, sys, logging
from typing import List, Optional, Dict
import pandas as pd
import camelot
import pdfplumber
from tabula import read_pdf
from tabula.errors import JavaNotFoundError
import fitz
import numpy as np
import pytesseract

# --------------------- Global Settings ---------------------
logging.basicConfig(level=logging.INFO, format="%(message)s")

GLOBAL_DATE_PATTERNS = [
    r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4}",
    r"\d{1,2}[./\-]\d{1,2}[./\-]\d{2,4}",
    r"\d{4}-\d{2}-\d{2}",
    r"\d{1,2}[- ][A-Za-z]{3}[- ]\d{4}",
    r"\d{4}/\d{1,2}/\d{1,2}",
]

CURRENCY_SYMBOLS = ["$", "€", "£", "¥", "₹", "₦", "R", "C$", "A$", "S$", "HK$", "₽", "₩", "₪"]

# Enhanced column mappings for ICICI and other banks
COLUMN_MAPPINGS = {
    "date": ["date", "transaction date", "posting date", "value date", "dt"],
    "description": ["description", "particulars", "narration", "details", "transaction details", "memo", "reference", "mode"],
    "debit": ["debit", "withdrawal", "withdrawals", "dr", "debit amt", "paid out"],
    "credit": ["credit", "deposit", "deposits", "cr", "credit amt", "paid in"],
    "balance": ["balance", "running balance", "closing balance", "available balance", "bal"]
}

# --------------------- Utility Functions ---------------------
def is_valid_date(val: str) -> bool:
    if not val or str(val).strip() in ['', 'nan', 'None']:
        return False
    val = str(val).strip()
    return any(re.fullmatch(p, val) for p in GLOBAL_DATE_PATTERNS)

def is_valid_amount(val: str) -> bool:
    if not val or str(val).strip() in ['', 'nan', 'None']:
        return False
    s = str(val).strip()
    for sym in CURRENCY_SYMBOLS:
        s = s.replace(sym, "")
    s = s.replace(",", "").replace(" ", "").replace("(", "").replace(")", "")
    try:
        float(s)
        return abs(float(s)) > 0.01  # Must be significant amount
    except:
        return False

def smart_column_mapping(df: pd.DataFrame) -> Dict[str, str]:
    """Enhanced column mapping for ICICI and other formats"""
    col_map = {}
    lower_cols = [str(c).lower().strip() for c in df.columns]
    
    logging.info(f"[debug] Available columns: {list(df.columns)}")
    
    for role, keywords in COLUMN_MAPPINGS.items():
        best_match = None
        best_score = 0
        
        for idx, col in enumerate(lower_cols):
            score = 0
            for keyword in keywords:
                if keyword in col:
                    score += 10
                elif any(k in col for k in keyword.split()):
                    score += 5
            
            if score > best_score:
                best_score = score
                best_match = df.columns[idx]
        
        if best_match:
            col_map[role.capitalize()] = best_match
    
    # Positional fallback mapping
    if len(col_map) < 3 and df.shape[1] >= 3:
        logging.info("[debug] Using positional fallback mapping")
        available_cols = [c for c in df.columns if c not in col_map.values()]
        
        if 'Date' not in col_map and available_cols:
            col_map['Date'] = available_cols
        if 'Description' not in col_map and len(available_cols) > 1:
            col_map['Description'] = available_cols[1]  
        if 'Balance' not in col_map and len(available_cols) > 2:
            col_map['Balance'] = available_cols[-1]  # Last column often balance
    
    logging.info(f"[debug] Column mapping: {col_map}")
    return col_map

# --------------------- Extraction Engines ---------------------
def extract_camelot_safe(pdf_path, flavor):
    """Safe Camelot extraction with error handling"""
    try:
        if flavor == "lattice":
            tables = camelot.read_pdf(pdf_path, pages="all", flavor="lattice", 
                                    line_scale=40, strip_text=" \n\t")
        else:
            # More conservative stream parameters to avoid division by zero
            tables = camelot.read_pdf(pdf_path, pages="all", flavor="stream", 
                                    strip_text=" \n\t", row_tol=5, column_tol=3)
        
        result = []
        for t in tables:
            if t.df.shape[0] > 0 and t.df.shape[1] > 2:  # At least some data
                result.append(t.df)
        
        logging.info(f"[Camelot-{flavor}] Extracted {len(result)} tables")
        return result
    except Exception as e:
        logging.warning(f"[Camelot-{flavor}] failed: {e}")
        return []

def extract_pdfplumber_comprehensive(pdf_path):
    """Comprehensive pdfplumber extraction"""
    tables = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            logging.info(f"[pdfplumber] Processing {len(pdf.pages)} pages")
            
            for page_num, page in enumerate(pdf.pages):
                # Try table extraction first
                page_tables = page.extract_tables()
                for table in page_tables:
                    if table and len(table) > 1:
                        df = pd.DataFrame(table)
                        if df.shape[0] > 0:
                            tables.append(df)
                
                # If no tables found, try text parsing
                if not page_tables:
                    text = page.extract_text()
                    if text:
                        lines = [line.split() for line in text.split('\n') if line.strip()]
                        # Look for lines that might be transactions
                        transaction_lines = []
                        for line in lines:
                            if len(line) >= 3:  # At least 3 columns
                                has_date = any(is_valid_date(item) for item in line)
                                has_amount = any(is_valid_amount(item) for item in line)
                                if has_date or has_amount:
                                    transaction_lines.append(line)
                        
                        if transaction_lines:
                            # Normalize line lengths
                            max_cols = max(len(line) for line in transaction_lines)
                            normalized = [line + [''] * (max_cols - len(line)) for line in transaction_lines]
                            tables.append(pd.DataFrame(normalized))
        
        logging.info(f"[pdfplumber] Extracted {len(tables)} tables")
        return tables
    except Exception as e:
        logging.warning(f"[pdfplumber] failed: {e}")
        return []

# --------------------- Data Processing ---------------------
def clean_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """Minimal cleaning to preserve data"""
    if df.empty:
        return df
    
    logging.info(f"[debug] Cleaning dataframe with shape {df.shape}")
    
    # Basic cleanup
    df = df.copy()
    df.columns = [f"col_{i}" if str(c).strip() == "" or str(c).startswith("Unnamed") 
                  else str(c).strip() for i, c in enumerate(df.columns)]
    
    # Remove completely empty rows only
    df = df.dropna(how="all")
    df = df[df.astype(str).apply(lambda x: x.str.strip().ne("")).any(axis=1)]
    
    if df.empty:
        return df
    
    logging.info(f"[debug] After basic cleanup: {df.shape}")
    
    # Very minimal header removal - only remove rows that are purely column names
    def is_pure_header(row):
        text = " ".join(str(c).lower() for c in row if str(c).strip())
        if not text:
            return True
        
        # Check if row contains mostly column-name words and no data
        header_words = ["date", "description", "particulars", "debit", "credit", "balance", "mode", "narration"]
        word_count = len(text.split())
        if word_count < 2:
            return True
            
        header_matches = sum(1 for word in header_words if word in text)
        has_date = any(is_valid_date(str(c)) for c in row)
        has_amount = any(is_valid_amount(str(c)) for c in row)
        
        # Only remove if it's mostly header words AND has no actual data
        return header_matches >= 2 and not has_date and not has_amount and word_count <= 6
    
    df = df[~df.apply(is_pure_header, axis=1)]
    
    if df.empty:
        return df
    
    logging.info(f"[debug] After header removal: {df.shape}")
    
    # Apply column mapping
    col_map = smart_column_mapping(df)
    if col_map:
        df = df.rename(columns=col_map)
    
    # Keep available columns
    available_cols = [c for c in ["Date", "Description", "Debit", "Credit", "Balance"] if c in df.columns]
    if available_cols:
        df = df[available_cols]
    
    logging.info(f"[debug] Final cleaned shape: {df.shape}, columns: {available_cols}")
    return df

def consolidate_transactions(df: pd.DataFrame) -> pd.DataFrame:
    """Consolidate multi-row transactions"""
    if df.empty:
        return df
    
    consolidated = []
    current_transaction = None
    
    for idx, row in df.iterrows():
        has_date = 'Date' in df.columns and is_valid_date(str(row.get('Date', '')))
        
        if has_date:
            # Save previous transaction
            if current_transaction is not None:
                consolidated.append(current_transaction)
            # Start new transaction
            current_transaction = row.to_dict()
        elif current_transaction is not None:
            # Merge with current transaction
            for col in df.columns:
                current_val = str(current_transaction.get(col, '')).strip()
                row_val = str(row.get(col, '')).strip()
                
                if col == 'Description':
                    # Concatenate descriptions
                    if row_val and row_val not in current_val:
                        current_transaction[col] = f"{current_val} {row_val}".strip()
                elif not current_val and row_val:
                    # Fill missing values
                    current_transaction[col] = row_val
    
    # Don't forget the last transaction
    if current_transaction is not None:
        consolidated.append(current_transaction)
    
    result = pd.DataFrame(consolidated) if consolidated else pd.DataFrame()
    logging.info(f"[debug] Consolidated {len(result)} transactions from {len(df)} rows")
    return result

# --------------------- Main Pipeline ---------------------
def process_pdf(pdf_path: str, out_xlsx: str, password: Optional[str] = None):
    """Main processing pipeline"""
    logging.info(f"[info] Processing {pdf_path}")
    
    all_tables: List[pd.DataFrame] = []
    
    # Try different extraction methods
    logging.info("[info] Trying Camelot lattice...")
    all_tables.extend(extract_camelot_safe(pdf_path, "lattice"))
    
    logging.info("[info] Trying Camelot stream...")  
    all_tables.extend(extract_camelot_safe(pdf_path, "stream"))
    
    logging.info("[info] Trying pdfplumber...")
    all_tables.extend(extract_pdfplumber_comprehensive(pdf_path))
    
    # Skip Tabula if it's causing memory issues
    logging.info("[info] Skipping Tabula due to memory constraints")
    
    if not all_tables:
        logging.error("[error] No tables found in document")
        sys.exit(1)
    
    logging.info(f"[info] Found {len(all_tables)} raw tables")
    
    # Clean each table
    cleaned_tables = []
    for i, table in enumerate(all_tables):
        logging.info(f"[debug] Processing table {i+1}/{len(all_tables)}")
        cleaned = clean_dataframe(table)
        
        if not cleaned.empty:
            # Consolidate multi-row transactions
            consolidated = consolidate_transactions(cleaned)
            if not consolidated.empty:
                cleaned_tables.append(consolidated)
                logging.info(f"[debug] Table {i+1}: {len(consolidated)} transactions")
    
    if not cleaned_tables:
        logging.error("[error] No valid transactions found")
        
        # Debug: show what we found
        logging.info("[debug] Showing raw table samples:")
        for i, table in enumerate(all_tables[:3]):
            logging.info(f"Table {i}: shape {table.shape}")
            logging.info(f"Columns: {list(table.columns)}")
            logging.info(f"Sample row: {table.iloc[0].tolist() if len(table) > 0 else 'Empty'}")
        
        sys.exit(2)
    
    # Merge all valid transactions
    merged = pd.concat(cleaned_tables, ignore_index=True)
    
    # Remove obvious duplicates but keep similar transactions (same date, different amounts)
    merged = merged.drop_duplicates(subset=['Date', 'Description', 'Balance'] if 'Balance' in merged.columns 
                                   else ['Date', 'Description'])
    
    # Final filtering - keep rows with dates or significant amounts
    def is_likely_transaction(row):
        has_date = any(is_valid_date(str(val)) for val in row.values)
        has_amount = any(is_valid_amount(str(val)) for val in row.values)
        has_desc = any(len(str(val).strip()) > 3 for val in row.values)
        return has_date or (has_amount and has_desc)
    
    merged = merged[merged.apply(is_likely_transaction, axis=1)]
    
    logging.info(f"[info] Final transaction count: {len(merged)}")
    
    if len(merged) == 0:
        logging.error("[error] No transactions remaining after filtering")
        sys.exit(3)
    
    # Sort by date if possible
    if 'Date' in merged.columns:
        try:
            merged['Date'] = pd.to_datetime(merged['Date'], errors='coerce', dayfirst=True)
            merged = merged.sort_values('Date')
            merged['Date'] = merged['Date'].dt.strftime('%Y-%m-%d')
        except:
            logging.warning("[warn] Could not sort by date")
    
    # Save to Excel
    try:
        with pd.ExcelWriter(out_xlsx, engine="openpyxl") as writer:
            merged.to_excel(writer, index=False, sheet_name="Transactions")
        logging.info(f"[✓] Saved {len(merged)} transactions to {out_xlsx}")
    except Exception as e:
        logging.error(f"[error] Failed to save Excel: {e}")
        sys.exit(4)

# --------------------- CLI ---------------------
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Universal Bank Statement → Excel")
    parser.add_argument("pdf", help="Input bank statement PDF")
    parser.add_argument("xlsx", help="Output Excel filename")  
    parser.add_argument("--password", help="PDF password if any", default=None)
    args = parser.parse_args()
    
    if not os.path.isfile(args.pdf):
        sys.exit(f"[error] File not found: {args.pdf}")
    
    process_pdf(args.pdf, args.xlsx, args.password)
