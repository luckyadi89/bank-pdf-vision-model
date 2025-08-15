#!/usr/bin/env python3
"""
Experiment 2: PDF to Images + o3 Vision for Camelot Flavor Recommendation
Convert PDF pages to images and ask o3 which Camelot flavor works best
"""

from dotenv import load_dotenv
load_dotenv()

import os
import sys
import base64
import json
from typing import List, Dict, Any

import fitz  # PyMuPDF
from openai import OpenAI

def pdf_page_to_base64_image(pdf_path: str, page_num: int, dpi: int = 200) -> str:
    """Convert a PDF page to base64 encoded PNG image."""
    try:
        doc = fitz.open(pdf_path)
        page = doc.load_page(page_num)
        
        # Set zoom for better quality
        zoom = dpi / 72.0
        mat = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        
        # Convert to PNG bytes and then base64
        png_bytes = pix.tobytes("png")
        b64_string = base64.b64encode(png_bytes).decode("utf-8")
        
        doc.close()
        return f"data:image/png;base64,{b64_string}"
        
    except Exception as e:
        print(f"Error converting page {page_num}: {e}")
        return None

def get_camelot_flavor_recommendation(pdf_path: str, pages_to_analyze: List[int] = None) -> Dict[str, Any]:
    """
    Send PDF page images to o3 Vision and ask for Camelot flavor recommendation.
    """
    if pages_to_analyze is None:
        pages_to_analyze = [1, 2, 3]  # Analyze first 3 pages
    
    # Convert pages to images
    images = []
    for page_num in pages_to_analyze:
        print(f"Converting page {page_num + 1} to image...")
        image_data = pdf_page_to_base64_image(pdf_path, page_num)
        if image_data:
            images.append(image_data)
    
    if not images:
        return {"error": "Could not convert any pages to images"}
    
    # Prepare OpenAI client
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
    
    # Create prompt for o3 Vision
    prompt = """
Analyze these bank statement PDF page images and recommend the best Camelot table extraction approach.

CAMELOT PARSER TYPES - Technical Details:

1. **STREAM Parser** (flavor="stream"):
   - Uses whitespace and text positioning to detect table boundaries
   - Best for: Tables WITHOUT visible borders or grid lines
   - Works by: Analyzing text alignment patterns and whitespace gaps
   - Ideal when: Text is well-aligned in columns but no visual borders exist
   - Limitations: Struggles with irregular spacing or overlapping text

2. **LATTICE Parser** (flavor="lattice"):
   - Uses line detection algorithms to find table borders and grid lines  
   - Best for: Tables WITH clear visible borders, grid lines, or cell boundaries
   - Works by: Detecting horizontal/vertical lines that form table structure
   - Ideal when: PDF has drawn borders, cell dividers, or grid patterns
   - Limitations: Fails on borderless tables or faint/missing lines

3. **NETWORK Parser** (internal, used by hybrid):
   - Uses text alignment and spatial relationships between text elements
   - Works by: Building a network of text positions and relationships
   - Best for: Complex layouts with mixed alignment patterns
   - Used internally by hybrid flavor for advanced analysis

4. **HYBRID Parser** (flavor="hybrid"):
   - Combines Network + Lattice approaches for maximum flexibility
   - Uses both line detection AND text positioning analysis
   - Best for: Mixed documents or when unsure about table structure
   - Most robust but can be slower and sometimes over-extracts data
   - Recommended as fallback when other methods fail

RECOMMENDATION CRITERIA:
- If you see clear borders/lines around table cells → use "lattice"
- If table has no borders but text is well-aligned → use "stream" 
- If mixed layout or uncertain → use "hybrid"

Based on what you see in the transaction tables, respond with JSON containing:
{
    "recommended_flavor": "lattice" | "stream" | "hybrid",
    "confidence": "high" | "medium" | "low",
    "reasoning": "Brief explanation of why this flavor is recommended based on the 4 parser types above",
    "table_characteristics": {
        "has_visible_borders": true/false,
        "has_grid_lines": true/false,
        "text_alignment_quality": "excellent" | "good" | "poor",
        "table_structure": "simple" | "complex" | "mixed",
        "border_detection_feasibility": "high" | "medium" | "low"
    },
    "parser_analysis": {
        "stream_suitability": "high" | "medium" | "low",
        "lattice_suitability": "high" | "medium" | "low", 
        "hybrid_necessity": "high" | "medium" | "low"
    },
    "pages_analyzed": [page_numbers],
    "additional_notes": "Any other observations about table structure and extraction challenges"
}
"""
    
    # Build message content with images
    content = [{"type": "text", "text": prompt}]
    
    for i, image_data in enumerate(images):
        content.append({
            "type": "image_url",
            "image_url": {"url": image_data}
        })
    
    try:
        print(f"Sending {len(images)} page images to Vision models...")
        
        # Try o3 first, fallback to gpt-4o if o3 is not available
        models_to_try = ["o3", "gpt-4o"]
        
        for model_name in models_to_try:
            try:
                print(f"Trying model: {model_name}")
                response = client.chat.completions.create(
                    model=model_name,
                    messages=[
                        {
                            "role": "system", 
                            "content": "You are an expert in PDF table extraction and document analysis. Analyze the images carefully and provide precise recommendations in valid JSON format."
                        },
                        {"role": "user", "content": content}
                    ],
                    max_completion_tokens=1000
                    # temperature=0.1
                )
                
                result_text = response.choices[0].message.content
                
                if result_text and result_text.strip():
                    print(f"✅ Successfully got response from {model_name}")
                    break
                else:
                    print(f"⚠️ {model_name} returned empty response, trying next model...")
                    continue
                    
            except Exception as model_error:
                print(f"❌ Error with {model_name}: {model_error}")
                if model_name == models_to_try[-1]:  # Last model
                    raise model_error
                print(f"🔄 Trying next model...")
                continue
        else:
            return {"error": "All models failed to respond"}
        
        # Debug: Print raw response info
        print(f"Debug - Raw response type: {type(result_text)}")
        print(f"Debug - Raw response length: {len(result_text) if result_text else 'None'}")
        
        if not result_text or result_text.strip() == "":
            return {"error": "Empty response from model", "raw_response": result_text}
        
        result_text = result_text.strip()
        print(f"Model Response:\n{result_text}")
        
        # Clean and parse JSON response
        if result_text.startswith("```json"):
            result_text = result_text.replace("```json", "").replace("```", "").strip()
        elif result_text.startswith("```"):
            result_text = result_text.replace("```", "").strip()
        
        if not result_text:
            return {"error": "Empty response after cleaning", "raw_response": result_text}
        
        result = json.loads(result_text)
        result["pages_analyzed"] = [p + 1 for p in pages_to_analyze]  # Convert to 1-based
        
        return result
        
    except json.JSONDecodeError as e:
        print(f"Failed to parse JSON response: {e}")
        print(f"Raw response for debugging: '{result_text}'")
        return {"error": "Invalid JSON response", "raw_response": result_text}
    except Exception as e:
        print(f"Error calling o3: {e}")
        print(f"Error type: {type(e)}")
        return {"error": str(e)}

def main():
    """Main function to test the o3 Vision recommendation."""
    if len(sys.argv) < 2:
        print("Usage: python experiment2.py <pdf_path> [page1,page2,page3]")
        print("Example: python experiment2.py icicibank.pdf 0,1,2")
        sys.exit(1)
    
    pdf_path = sys.argv[1]
    
    # Parse page numbers (0-based)
    if len(sys.argv) > 2:
        try:
            pages = [int(p.strip()) for p in sys.argv[2].split(",")]
        except ValueError:
            print("Invalid page numbers. Use format: 0,1,2")
            sys.exit(1)
    else:
        pages = [0, 1, 2]  # Default: first 3 pages (0-based)
    
    if not os.path.exists(pdf_path):
        print(f"PDF file not found: {pdf_path}")
        sys.exit(1)
    
    # Check if OpenAI API key is available
    if not os.getenv("OPENAI_API_KEY"):
        print("Error: OPENAI_API_KEY not found in environment")
        sys.exit(1)
    
    print(f"Analyzing PDF: {pdf_path}")
    print(f"Pages to analyze: {[p+1 for p in pages]} (1-based)")
    
    # Get recommendation
    recommendation = get_camelot_flavor_recommendation(pdf_path, pages)
    
    if "error" in recommendation:
        print(f"❌ Error: {recommendation['error']}")
        sys.exit(1)
    
    # Display results
    print("\n" + "="*60)
    print("🤖 VISION MODEL CAMELOT FLAVOR RECOMMENDATION")
    print("="*60)
    print(f"📋 Recommended Flavor: {recommendation.get('recommended_flavor', 'N/A').upper()}")
    print(f"🎯 Confidence Level: {recommendation.get('confidence', 'N/A').upper()}")
    print(f"📄 Pages Analyzed: {recommendation.get('pages_analyzed', 'N/A')}")
    
    print(f"\n💡 Reasoning:")
    print(f"   {recommendation.get('reasoning', 'No reasoning provided')}")
    
    table_chars = recommendation.get('table_characteristics', {})
    if table_chars:
        print(f"\n📊 Table Characteristics:")
        print(f"   • Visible Borders: {table_chars.get('has_visible_borders', 'N/A')}")
        print(f"   • Grid Lines: {table_chars.get('has_grid_lines', 'N/A')}")
        print(f"   • Text Alignment Quality: {table_chars.get('text_alignment_quality', 'N/A')}")
        print(f"   • Structure: {table_chars.get('table_structure', 'N/A')}")
        print(f"   • Border Detection Feasibility: {table_chars.get('border_detection_feasibility', 'N/A')}")
    
    parser_analysis = recommendation.get('parser_analysis', {})
    if parser_analysis:
        print(f"\n🔍 Parser Suitability Analysis:")
        print(f"   • Stream Parser: {parser_analysis.get('stream_suitability', 'N/A')}")
        print(f"   • Lattice Parser: {parser_analysis.get('lattice_suitability', 'N/A')}")
        print(f"   • Hybrid Necessity: {parser_analysis.get('hybrid_necessity', 'N/A')}")
    
    if recommendation.get('additional_notes'):
        print(f"\n📝 Additional Notes:")
        print(f"   {recommendation['additional_notes']}")
    
    print("\n" + "="*60)
    print(f"✅ Use: camelot.read_pdf('{pdf_path}', flavor='{recommendation.get('recommended_flavor', 'hybrid')}')")
    print("="*60)

if __name__ == "__main__":
    main()