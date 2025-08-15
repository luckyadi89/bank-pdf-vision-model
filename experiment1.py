import camelot

# Read the PDF
tables = camelot.read_pdf('HDFC_redacted.pdf', flavor='stream', pages='1')

# Check how many tables were extracted
print(f"Number of tables: {len(tables)}")

# Save the first table to a CSV file
tables[0].df.to_excel("table1.xlsx", index=False)

print("First table saved to table1.xlsx")