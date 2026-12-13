#!/usr/bin/env python3
"""
Convert Markdown case study to PDF using available tools.
"""

from pathlib import Path
import subprocess
import sys

def convert_with_pandoc(md_path, pdf_path):
    """Try converting with pandoc."""
    try:
        subprocess.run(['pandoc', str(md_path), '-o', str(pdf_path), 
                       '--pdf-engine=pdflatex', '-V', 'geometry:margin=0.75in'],
                      check=True, capture_output=True)
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False

def convert_with_weasyprint(md_path, pdf_path):
    """Convert Markdown to HTML then to PDF using weasyprint."""
    try:
        import markdown
        import weasyprint
        
        # Read markdown
        with open(md_path, 'r') as f:
            md_content = f.read()
        
        # Convert to HTML
        html_content = markdown.markdown(md_content, extensions=['tables'])
        
        # Add basic styling
        styled_html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <style>
        body {{ font-family: Arial, sans-serif; margin: 0.75in; line-height: 1.6; }}
        h1 {{ font-size: 18pt; text-align: center; }}
        h2 {{ font-size: 14pt; margin-top: 0.3in; }}
        h3 {{ font-size: 12pt; margin-top: 0.2in; }}
        table {{ border-collapse: collapse; width: 100%; margin: 0.2in 0; }}
        th, td {{ border: 1px solid #000; padding: 8px; text-align: left; }}
        th {{ background-color: #ddd; font-weight: bold; }}
        tr:nth-child(even) {{ background-color: #f5f5f5; }}
        @page {{ margin: 0.75in; }}
    </style>
</head>
<body>
{html_content}
</body>
</html>"""
        
        # Convert to PDF
        weasyprint.HTML(string=styled_html).write_pdf(str(pdf_path))
        return True
    except ImportError:
        return False

def main():
    if len(sys.argv) != 2:
        print("usage: python backtesting/convert_md_to_pdf.py reports/case_study_<NODE>_<TYPE>.md")
        sys.exit(2)
    md_path = Path(sys.argv[1])
    pdf_path = md_path.with_suffix(".pdf")
    
    if not md_path.exists():
        print(f"Error: {md_path} not found")
        sys.exit(1)
    
    # Try pandoc first
    if convert_with_pandoc(md_path, pdf_path):
        print(f"PDF generated using pandoc: {pdf_path}")
        return
    
    # Try weasyprint
    if convert_with_weasyprint(md_path, pdf_path):
        print(f"PDF generated using weasyprint: {pdf_path}")
        return
    
    print("Error: Could not convert to PDF. Available options:")
    print("  1. Install pandoc: brew install pandoc (macOS) or apt-get install pandoc (Linux)")
    print("  2. Install weasyprint: pip install weasyprint markdown")
    print("  3. Use online converter or print Markdown to PDF from browser")
    print(f"  Markdown file: {md_path}")
    sys.exit(1)

if __name__ == "__main__":
    main()
