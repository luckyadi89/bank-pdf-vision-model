import pandas as pd

# Check the final combined data
df = pd.read_excel('all_transactions.xlsx', sheet_name='All_Transactions')
print(f"Total transactions: {len(df)}")
print(f"Date range: {df.iloc[0, 0]} to {df.iloc[-1, 0]}")
print(f"Columns: {list(df.columns)}")
print("\nFirst 3 transactions:")
print("="*80)

for i in range(min(3, len(df))):
    date = df.iloc[i, 0]
    particulars = str(df.iloc[i, 2])[:60]
    balance = df.iloc[i, 5]
    print(f"Transaction {i+1}:")
    print(f"  Date: {date}")
    print(f"  Details: {particulars}...")
    print(f"  Balance: {balance}")
    print("-" * 40)
