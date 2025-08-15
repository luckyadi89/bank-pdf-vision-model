#!/usr/bin/env python3
"""
Bank PDF Statement to Excel Converter using Fitz + OpenAI + Camelot Hybrid
1. Extract text from first 3 pages using fitz
2. Use OpenAI GPT-4o-mini to identify transaction table columns
3. If columns identified, use Camelot hybrid flavor to extract tables
4. Save to Excel
"""

from dotenv import load_dotenv
load_dotenv()

import os
import sys
import json
from typing import List, Dict, Any, Optional

import fitz  # PyMuPDF
import pandas as pd
from openai import OpenAI

try:
    import camelot
    HAS_CAMELOT = True
except ImportError:
    HAS_CAMELOT = False
    print("Warning: Camelot not available. Please install: pip install camelot-py[cv]")

# ---- Config ----
MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
OUTPUT_XLSX = os.getenv("OUTPUT_XLSX", "output.xlsx")

# OpenAI client
client: Optional[OpenAI] = None

def get_openai_client() -> OpenAI:
    """Get OpenAI client instance."""
    global client
    if client is None:
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise ValueError("OPENAI_API_KEY not found in environment")
        client = OpenAI(api_key=api_key)
    return client

def extract_text_from_pages(pdf_path: str, max_pages: int = 3) -> List[str]:
    """Extract text from the first max_pages of PDF using fitz."""
    text_pages = []
    try:
        doc = fitz.open(pdf_path)
        total_pages = min(len(doc), max_pages)
        
        for page_num in range(total_pages):
            page = doc.load_page(page_num)
            text = page.get_text()
            if text.strip():
                text_pages.append(text)
        
        doc.close()
        print(f"Extracted text from {len(text_pages)} pages")
        return text_pages
    
    except Exception as e:
        print(f"Error extracting text: {e}")
        return []

def identify_transaction_columns(text_pages: List[str]) -> Dict[str, Any]:
    """
    Send text to OpenAI GPT-4o-mini to identify transaction table columns.
    Returns dict with 'has_transactions' and 'columns' if found.
    """
    if not text_pages:
        return {"has_transactions": False, "columns": []}
    
    # Start with first page, then add more if needed
    current_page = 0
    max_attempts = len(text_pages)
    
    while current_page < max_attempts:
        text_to_analyze = "\n\n".join(text_pages[:current_page + 1])
        
        prompt = f"""
Analyze the following bank statement text and identify if there's a transaction table.

If you find a transaction table, respond with a JSON object containing:
{{
    "has_transactions": true,
    "columns": ["Date", "Description", "Amount", ...],
    "bank_name": "Bank Name if identifiable"
}}

If no transaction table is found, respond with:
{{
    "has_transactions": false,
    "columns": []
}}

Bank statement text:
{text_to_analyze}
"""

        try:
            client = get_openai_client()
            response = client.chat.completions.create(
                model=MODEL,
                messages=[
                    {"role": "system", "content": "You are a bank statement analysis expert. Always respond with valid JSON."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=500,
                temperature=0.1
            )
            
            result_text = response.choices[0].message.content.strip()
            print(f"OpenAI response (page {current_page + 1}): {result_text}")
            
            # Clean response - remove markdown code blocks if present
            if result_text.startswith("```json"):
                result_text = result_text.replace("```json", "").replace("```", "").strip()
            elif result_text.startswith("```"):
                result_text = result_text.replace("```", "").strip()
            
            # Try to parse JSON response
            result = json.loads(result_text)
            
            # If transactions found, return result
            if result.get("has_transactions", False):
                print(f"Transaction table found on page {current_page + 1}")
                return result
            
            # If no transactions and we have more pages, try next page
            if current_page + 1 < max_attempts:
                print(f"No transactions on page {current_page + 1}, trying next page...")
                current_page += 1
                continue
            else:
                print("No transaction table found in any of the pages")
                return result
                
        except json.JSONDecodeError:
            print(f"Failed to parse OpenAI response as JSON on page {current_page + 1}")
            if current_page + 1 < max_attempts:
                current_page += 1
                continue
            return {"has_transactions": False, "columns": []}
        except Exception as e:
            print(f"Error calling OpenAI on page {current_page + 1}: {e}")
            if current_page + 1 < max_attempts:
                current_page += 1
                continue
            return {"has_transactions": False, "columns": []}
    
    return {"has_transactions": False, "columns": []}

def is_transaction_table(df: pd.DataFrame) -> bool:
    """
    Validate if a dataframe is likely a transaction table based on:
    1. Balance/amount column should be mostly populated
    2. Date column should be mostly populated
    3. Should have reasonable number of rows (>3)
    """
    if df.empty or len(df) < 3:
        return False
    
    # Convert all columns to string for analysis
    df_str = df.astype(str).apply(lambda x: x.str.strip().str.lower())
    
    # Look for balance/amount columns (synonyms)
    balance_synonyms = ['balance', 'remaining', 'amount', 'bal', 'closing balance', 'running balance']
    date_synonyms = ['date', 'dt', 'transaction date', 'txn date', 'posting date', 'value date']
    
    balance_col_idx = None
    date_col_idx = None
    
    # Check each column for balance/date indicators
    for col_idx, col in enumerate(df_str.columns):
        col_data = df_str.iloc[:, col_idx].fillna('')
        
        # Check if this column contains balance indicators
        if balance_col_idx is None:
            # Check header row for balance keywords
            header_text = ' '.join(df_str.iloc[:3, col_idx].tolist())
            if any(syn in header_text for syn in balance_synonyms):
                # Verify this column has numeric-like data
                numeric_count = sum(1 for val in df_str.iloc[2:, col_idx] 
                                  if val and any(c.isdigit() for c in val))
                if numeric_count > len(df) * 0.3:  # At least 30% have numbers
                    balance_col_idx = col_idx
        
        # Check if this column contains date indicators  
        if date_col_idx is None:
            header_text = ' '.join(df_str.iloc[:3, col_idx].tolist())
            if any(syn in header_text for syn in date_synonyms):
                # Verify this column has date-like data
                date_count = sum(1 for val in df_str.iloc[2:, col_idx] 
                               if val and (len(val.replace('-', '').replace('/', '')) >= 6 and 
                                         any(c.isdigit() for c in val)))
                if date_count > len(df) * 0.3:  # At least 30% look like dates
                    date_col_idx = col_idx
    
    # Must have both balance and date columns
    if balance_col_idx is not None and date_col_idx is not None:
        print(f"  ✓ Valid transaction table: balance column {balance_col_idx}, date column {date_col_idx}")
        return True
    
    print(f"  ✗ Not a transaction table: balance_col={balance_col_idx}, date_col={date_col_idx}")
    return False

def extract_tables_with_camelot(pdf_path: str, pages_to_check: List[int] = None) -> List[pd.DataFrame]:
    """Extract tables using Camelot with hybrid flavor and validate transaction tables."""
    if not HAS_CAMELOT:
        print("Camelot not available")
        return []
    
    try:
        # If no specific pages provided, process ALL pages
        if pages_to_check is None:
            # Get total number of pages
            doc = fitz.open(pdf_path)
            total_pages = len(doc)
            doc.close()
            pages_to_check = list(range(1, total_pages + 1))  # Camelot uses 1-based indexing
            print(f"Processing all {total_pages} pages of the PDF...")
        
        all_tables = []
        
        for page_num in pages_to_check:
            try:
                print(f"Extracting tables from page {page_num} using Camelot hybrid...")
                tables = camelot.read_pdf(
                    pdf_path,
                    pages=str(page_num),
                    flavor='hybrid'  # Using hybrid flavor as requested
                )
                
                if tables:
                    print(f"Found {len(tables)} tables on page {page_num}")
                    for i, table in enumerate(tables):
                        df = table.df
                        print(f"  Table {i+1}: {df.shape[0]} rows x {df.shape[1]} cols")
                        
                        if not df.empty and len(df.columns) > 2 and is_transaction_table(df):
                            all_tables.append(df)
                            print(f"    → Added as transaction table")
                        else:
                            print(f"    → Skipped (not a valid transaction table)")
                else:
                    print(f"No tables found on page {page_num}")
                
            except Exception as e:
                print(f"Error extracting from page {page_num}: {e}")
                continue
        
        print(f"\n✓ Total valid transaction tables found: {len(all_tables)}")
        return all_tables
        
    except Exception as e:
        print(f"Error with Camelot extraction: {e}")
        return []

def clean_and_merge_transaction_rows(df: pd.DataFrame) -> pd.DataFrame:
    """
    Clean and merge orphan rows (rows without date/balance) with previous complete rows.
    Orphan rows typically contain continuation text for PARTICULARS field.
    """
    if df.empty or len(df) < 2:
        return df
    
    print(f"  Cleaning table: {len(df)} rows before merge")
    
    # Convert to string and clean
    df_clean = df.astype(str).replace('nan', '').replace('NaN', '').replace('None', '')
    
    # Find date and balance column indices (from validation logic)
    df_str = df_clean.apply(lambda x: x.str.strip().str.lower())
    
    balance_synonyms = ['balance', 'remaining', 'amount', 'bal', 'closing balance', 'running balance']
    date_synonyms = ['date', 'dt', 'transaction date', 'txn date', 'posting date', 'value date']
    
    balance_col_idx = None
    date_col_idx = None
    particulars_col_idx = None
    
    # Find column indices
    for col_idx in range(len(df_str.columns)):
        header_text = ' '.join(df_str.iloc[:3, col_idx].tolist())
        
        if balance_col_idx is None and any(syn in header_text for syn in balance_synonyms):
            balance_col_idx = col_idx
        if date_col_idx is None and any(syn in header_text for syn in date_synonyms):
            date_col_idx = col_idx
        if particulars_col_idx is None and any(word in header_text for word in ['particulars', 'description', 'details', 'narration']):
            particulars_col_idx = col_idx
    
    if balance_col_idx is None or date_col_idx is None:
        print("  ⚠ Could not find date/balance columns for merging")
        return df
    
    if particulars_col_idx is None:
        particulars_col_idx = 2  # Default to column 2 if not found
    
    print(f"  Found columns - Date: {date_col_idx}, Balance: {balance_col_idx}, Particulars: {particulars_col_idx}")
    
    # Start merging from a clean copy
    merged_rows = []
    current_transaction = None
    
    for idx, row in df_clean.iterrows():
        date_val = str(row.iloc[date_col_idx]).strip()
        balance_val = str(row.iloc[balance_col_idx]).strip()
        
        # Check if this is a complete transaction row (has date or balance)
        has_date = date_val and date_val != '' and any(c.isdigit() for c in date_val)
        has_balance = balance_val and balance_val != '' and (any(c.isdigit() for c in balance_val) or ',' in balance_val)
        
        if has_date or has_balance:
            # This is a complete transaction row
            if current_transaction is not None:
                # Save previous transaction
                merged_rows.append(current_transaction)
            current_transaction = row.copy()
        else:
            # This is an orphan row - merge with current transaction
            if current_transaction is not None:
                # Merge PARTICULARS field
                current_particulars = str(current_transaction.iloc[particulars_col_idx]).strip()
                orphan_text = str(row.iloc[particulars_col_idx]).strip()
                
                # Also check other columns for text to merge
                for col_idx in range(len(row)):
                    if col_idx != particulars_col_idx:
                        cell_text = str(row.iloc[col_idx]).strip()
                        if cell_text and cell_text != '':
                            orphan_text += ' ' + cell_text
                
                if orphan_text:
                    merged_particulars = current_particulars + ' ' + orphan_text if current_particulars else orphan_text
                    current_transaction.iloc[particulars_col_idx] = merged_particulars.strip()
    
    # Don't forget the last transaction
    if current_transaction is not None:
        merged_rows.append(current_transaction)
    
    if merged_rows:
        result_df = pd.DataFrame(merged_rows)
        result_df.reset_index(drop=True, inplace=True)
        print(f"  ✓ Merged to {len(result_df)} rows (removed {len(df) - len(result_df)} orphan rows)")
        return result_df
    else:
        return df

def save_to_excel(dataframes: List[pd.DataFrame], output_path: str):
    """Save dataframes to Excel file with cleaned and merged rows, combining all into single sheet."""
    if not dataframes:
        print("No data to save")
        return
    
    try:
        # Clean and merge all tables
        cleaned_dataframes = []
        total_original_rows = 0
        total_cleaned_rows = 0
        
        for i, df in enumerate(dataframes):
            print(f"Processing table {i+1}:")
            cleaned_df = clean_and_merge_transaction_rows(df)
            cleaned_dataframes.append(cleaned_df)
            total_original_rows += len(df)
            total_cleaned_rows += len(cleaned_df)
        
        if not cleaned_dataframes:
            print("No cleaned data to save")
            return
        
        # Combine all cleaned dataframes into single sheet
        print(f"\nCombining {len(cleaned_dataframes)} tables into single sheet...")
        
        # Find common column structure (use first table as template)
        base_columns = cleaned_dataframes[0].columns.tolist()
        
        combined_transactions = []
        for i, df in enumerate(cleaned_dataframes):
            print(f"  Adding {len(df)} transactions from table {i+1}")
            
            # Ensure consistent column structure
            if list(df.columns) == base_columns:
                combined_transactions.append(df)
            else:
                # Reindex to match base columns if different
                print(f"    ⚠ Adjusting columns to match base structure")
                df_reindexed = df.reindex(columns=base_columns, fill_value='')
                combined_transactions.append(df_reindexed)
        
        # Concatenate all dataframes
        final_df = pd.concat(combined_transactions, ignore_index=True)
        
        # Sort by date if possible
        date_col_idx = None
        for col_idx, col_name in enumerate(final_df.columns):
            col_data = final_df.iloc[:5, col_idx].astype(str).str.lower()
            if any('date' in str(val) for val in col_data):
                date_col_idx = col_idx
                break
        
        if date_col_idx is not None:
            try:
                print("  Sorting transactions by date...")
                # Convert date column to datetime for sorting
                date_col = final_df.iloc[:, date_col_idx]
                final_df['_temp_date'] = pd.to_datetime(date_col, errors='coerce', dayfirst=True)
                final_df = final_df.sort_values('_temp_date')
                final_df = final_df.drop('_temp_date', axis=1)
                final_df.reset_index(drop=True, inplace=True)
                print("    ✓ Sorted by date")
            except Exception as e:
                print(f"    ⚠ Could not sort by date: {e}")
        
        # Save to Excel
        with pd.ExcelWriter(output_path, engine='openpyxl') as writer:
            final_df.to_excel(writer, sheet_name='All_Transactions', index=False)
            print(f"\n✓ Saved {len(final_df)} total transactions to 'All_Transactions' sheet")
        
        print(f"Excel file saved: {output_path}")
        print(f"Summary: {total_original_rows} raw rows → {len(final_df)} clean transactions")
        
    except Exception as e:
        print(f"Error saving to Excel: {e}")

def process_bank_pdf(pdf_path: str, output_path: str = None, use_openai: bool = True) -> bool:
    """
    Main function to process bank PDF statement.
    Returns True if successful, False otherwise.
    """
    if output_path is None:
        output_path = OUTPUT_XLSX
    
    print(f"Processing: {pdf_path}")
    
    # Step 1: Extract text from first 3 pages
    text_pages = extract_text_from_pages(pdf_path, max_pages=3)
    if not text_pages:
        print("No text extracted from PDF")
        return False
    
    # Step 2: Identify transaction columns using OpenAI (if available and API key set)
    has_openai_key = bool(os.getenv("OPENAI_API_KEY"))
    
    if use_openai and has_openai_key:
        try:
            column_info = identify_transaction_columns(text_pages)
            
            if not column_info.get("has_transactions", False):
                print("No transaction table identified in the document")
                return False
            
            print(f"Transaction columns identified: {column_info.get('columns', [])}")
            if 'bank_name' in column_info:
                print(f"Bank: {column_info['bank_name']}")
        except Exception as e:
            print(f"OpenAI analysis failed: {e}")
            print("Proceeding with direct table extraction...")
    else:
        if not has_openai_key:
            print("OPENAI_API_KEY not set. Skipping OpenAI analysis...")
        else:
            print("Skipping OpenAI analysis, proceeding with direct extraction...")
    
    # Step 3: Extract tables using Camelot hybrid
    tables = extract_tables_with_camelot(pdf_path)
    
    if not tables:
        print("No tables extracted with Camelot")
        return False
    
    # Step 4: Save to Excel
    save_to_excel(tables, output_path)
    return True

def main():
    """Main entry point."""
    if len(sys.argv) < 2:
        print("Usage: python pdf_to_excel_debug.py <pdf_path> [output_path] [--no-openai]")
        print("       --no-openai: Skip OpenAI analysis and go directly to table extraction")
        sys.exit(1)
    
    pdf_path = sys.argv[1]
    output_path = None
    use_openai = True
    
    # Parse arguments
    for arg in sys.argv[2:]:
        if arg == "--no-openai":
            use_openai = False
        elif not output_path and not arg.startswith("--"):
            output_path = arg
    
    if not os.path.exists(pdf_path):
        print(f"PDF file not found: {pdf_path}")
        sys.exit(1)
    
    success = process_bank_pdf(pdf_path, output_path, use_openai)
    
    if success:
        print("✓ PDF processing completed successfully")
    else:
        print("✗ PDF processing failed")
        sys.exit(1)

if __name__ == "__main__":
    import warnings
    import atexit
    
    # Suppress Windows temp file cleanup warnings
    warnings.filterwarnings("ignore", category=DeprecationWarning)
    
    main()
