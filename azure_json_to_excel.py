import json
import pandas as pd

# Load your Azure JSON result
with open('azure_bank_statement.json', 'r', encoding='utf-8') as f:
    data = json.load(f)

# You may need to adjust this if the JSON has a top-level "result" key.
documents = data.get('documents', [])

transactions = []

for doc in documents:
    # Method 1: Bank statement model returns fields.transactions.valueArray (preferred)
    fields = doc.get('fields', {})
    txs = (
        fields.get('transactions', {}).get('valueArray', []) 
        or []
    )

    for tx in txs:
        tx_fields = tx.get('valueObject', {}) or {}
        transactions.append({
            'Date': tx_fields.get('date', {}).get('valueString', '') or tx_fields.get('date', {}).get('content', ''),
            'Description': tx_fields.get('description', {}).get('valueString', '') or tx_fields.get('description', {}).get('content', ''),
            'Debit': tx_fields.get('debitAmount', {}).get('valueNumber', '') or tx_fields.get('withdrawalAmount', {}).get('valueNumber', ''),
            'Credit': tx_fields.get('creditAmount', {}).get('valueNumber', '') or tx_fields.get('depositAmount', {}).get('valueNumber', ''),
            'Balance': tx_fields.get('balance', {}).get('valueNumber', ''),
        })

# If you couldn't find anything, maybe it's a table instead:
if not transactions:
    # Try all tables: look for a table with date and credit/debit
    for doc in documents:
        for table in doc.get('tables', []):
            headers = [cell.get('content', '').strip().lower() for cell in (table.get('columns', []) or table.get('header', []))]
            # Simple heuristic: must have 'date' and ('credit' or 'debit')
            if any('date' in h for h in headers) and (any('credit' in h for h in headers) or any('debit' in h for h in headers)):
                # Parse rows
                for row in table['rows']:
                    cells = [cell.get('content', '') for cell in row['cells']]
                    entry = dict(zip(headers, cells))
                    transactions.append(entry)

# Convert to DataFrame and save to Excel
if transactions:
    df = pd.DataFrame(transactions)
    # Remove rows where Date is missing
    df = df[df['Date'].astype(bool)]
    df.to_excel('transactions.xlsx', index=False)
    print(f"Saved {len(df)} rows to transactions.xlsx")
else:
    print("No transactions found in this JSON. Please check the structure.")

