"""Verify native macOS PDFKit produces true 1920px slide PNGs."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from scripts.export_powerpoint_slides import png_dimensions

ROOT=Path(__file__).resolve().parents[1]

def write_one_page_pdf(path):
    stream=b"BT /F1 24 Tf 120 230 Td (Office Class) Tj ET"
    objects=[
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 960 540] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length "+str(len(stream)).encode()+b" >>\nstream\n"+stream+b"\nendstream",
    ]
    doc=bytearray(b"%PDF-1.4\n")
    offsets=[0]
    for i,element in enumerate(objects,1):
        offsets.append(len(doc))
        doc+=f"{i} 0 obj\n".encode()+element+b"\nendobj\n"
    start=len(doc)
    doc+=f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode()
    for pos in offsets[1:]:
        doc+=f"{pos:010} 00000 n \n".encode()
    doc+=f"trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()
    path.write_bytes(doc)

@unittest.skipUnless(sys.platform=="darwin","requires macOS PDFKit")
class MacPDFKitTests(unittest.TestCase):
    def test_slide_png_export(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            pdf=root/"source.pdf"
            out=root/"slides"
            out.mkdir()
            write_one_page_pdf(pdf)
            result=subprocess.run([
                "swift",str(ROOT/"scripts/pdf_to_png.swift"),str(pdf),str(out)
            ],capture_output=True,text=True,timeout=240)
            self.assertEqual(result.returncode,0,result.stderr)
            frame=out/"001.png"
            self.assertTrue(frame.is_file())
            width,height=png_dimensions(frame)
            self.assertEqual(width,1920)
            self.assertEqual(height,1080)

if __name__=="__main__":
    unittest.main()
