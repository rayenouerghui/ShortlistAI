import io
from pypdf import PdfReader
from docx import Document


def extract_text_from_file(file_bytes: bytes, filename: str) -> str:
    extension = filename.lower().split('.')[-1]
    
    if extension == 'pdf':
        return _extract_from_pdf(file_bytes)
    elif extension in ['docx', 'doc']:
        return _extract_from_docx(file_bytes)
    elif extension in ['txt', 'md', 'csv']:
        return file_bytes.decode('utf-8', errors='replace')
    else:
        raise ValueError(f"Unsupported file type: .{extension}. Please upload PDF, DOCX, or TXT.")


def _extract_from_pdf(file_bytes: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(file_bytes))
        text = []
        for page in reader.pages:
            extracted = page.extract_text()
            if extracted:
                text.append(extracted)
        
        full_text = "\n".join(text).strip()
        if not full_text:
            raise ValueError("No text found in PDF. It might be a scanned image.")
        return full_text
    except Exception as e:
        raise ValueError(f"Failed to parse PDF: {str(e)}")


def _extract_from_docx(file_bytes: bytes) -> str:
    try:
        doc = Document(io.BytesIO(file_bytes))
        text = []
        
        for para in doc.paragraphs:
            if para.text.strip():
                text.append(para.text)
                
        for table in doc.tables:
            for row in table.rows:
                row_data = [cell.text.strip().replace('\n', ' ') for cell in row.cells if cell.text.strip()]
                if row_data:
                    text.append(" | ".join(row_data))
                    
        return "\n".join(text).strip()
    except Exception as e:
        raise ValueError(f"Failed to parse DOCX: {str(e)}")
