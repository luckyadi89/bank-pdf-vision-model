#!/usr/bin/env python3
import sys
import fitz  # PyMuPDF
import pdfplumber

def check_pdf_pages(pdf_path):
    try:
        # Using PyMuPDF
        with fitz.open(pdf_path) as doc:
            mupdf_pages = len(doc)
        
        # Using pdfplumber
        with pdfplumber.open(pdf_path) as pdf:
            plumber_pages = len(pdf.pages)
        
        print(f"PDF: {pdf_path}")
        print(f"PyMuPDF detected: {mupdf_pages} pages")
        print(f"pdfplumber detected: {plumber_pages} pages")
        
        return mupdf_pages, plumber_pages
        
    except Exception as e:
        print(f"Error reading PDF: {e}")
        return 0, 0

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python check_pdf_pages.py <pdf_file>")
        sys.exit(1)
    
    pdf_file = sys.argv[1]
    check_pdf_pages(pdf_file)
