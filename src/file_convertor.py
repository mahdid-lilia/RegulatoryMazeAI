import os
import json
import shutil
import subprocess
import tempfile
from typing import Optional
# from PIL import Image
from pathlib import Path
import cv2
# import fitz  # PyMuPDF
# import layoutparser as lp
# import matplotlib.pyplot as plt
import sys
import re
from charset_normalizer import from_path


class FileConvertor:
    def __init__(self):
        pass

    # -------------------- Extract text --------------------
    def extract_text(self, input_path: str, output_base_path: str):
        """
        Run Nougat OCR/Math extraction.
        Converts images to temporary PDFs automatically.
        The extracted text is saved as <output_base_path>/<basename>.mmd
        """

        output_base_path = os.path.join(
            output_base_path,
            f"text_{os.path.splitext(os.path.basename(input_path))[0]}",
        )
        os.makedirs(output_base_path, exist_ok=True)

        # Handle image → temporary PDF
        tmp_pdf_path = None
        ext = os.path.splitext(input_path)[1].lower()
        if ext in [".png", ".jpg", ".jpeg", ".tiff", ".bmp"]:
            tmp_pdf_fd, tmp_pdf_path = tempfile.mkstemp(suffix=".pdf")
            try:
                Image.open(input_path).convert("RGB").save(tmp_pdf_path)
                print(f"[INFO] Converted image → temporary PDF: {tmp_pdf_path}")
            except Exception as e:
                print(f"[ERROR] Failed to convert image {input_path}: {e}")
                return
            input_path = tmp_pdf_path  # replace with temporary PDF for Nougat

        # Run Nougat
        try:
            result = subprocess.run(
                ["nougat", input_path, "-o", output_base_path, "--no-skipping"],
                capture_output=True,
                text=True,
                check=False,
            )

            if result.returncode != 0:
                print(f"[ERROR] Nougat failed on {input_path}")
                print(f"[STDERR]\n{result.stderr}")
                print(f"[STDOUT]\n{result.stdout}")
                return
        except FileNotFoundError:
            print(
                "[ERROR] Nougat command not found. Install with `pip install nougat-ocr`."
            )
            return
        except Exception as e:
            print(f"[ERROR] Unexpected error running Nougat: {e}")
            return
        finally:
            # Delete temp file if created
            if tmp_pdf_path and os.path.exists(tmp_pdf_path):
                os.remove(tmp_pdf_path)
                print(f"[CLEANUP] Deleted temporary file: {tmp_pdf_path}")

        # Handle Nougat output
        if os.path.isdir(output_base_path):
            files_inside = os.listdir(output_base_path)
            if files_inside:
                file_inside = files_inside[0]
                src_file = os.path.join(output_base_path, file_inside)
                final_file = f"{output_base_path}.mmd"
                shutil.move(src_file, final_file)
                os.rmdir(output_base_path)
                print(f"[INFO] File created at: {final_file}")
            else:
                print("[WARNING] No file found inside the generated folder.")
        else:
            print("[WARNING] Expected folder not found. Nougat may have failed.")


# -------------------- Script Entry --------------------

# if __name__ == "__main__":
#     input_file = "data/test.pdf"
#     output_path = "data/results"

#     fc = FileConvertor()
#     fc.extract_text(input_file, output_path)