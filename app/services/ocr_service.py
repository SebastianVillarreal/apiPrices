import os
import subprocess
import sys


def run_ocr_script(pdf_path: str, poppler_path: str, debug_folder: str | None = None):
    base_dir = os.path.dirname(os.path.abspath(__file__))
    script_path = os.path.join(base_dir, "..", "..", "scripts", "run_ocr_then_llm.py")
    script_path = os.path.abspath(script_path)

    if not os.path.exists(script_path):
        raise FileNotFoundError("Script no encontrado en /scripts")

    if not os.path.exists(pdf_path):
        raise FileNotFoundError("PDF no encontrado")

    python_exe = sys.executable  # Python del venv

    command = [python_exe, script_path, "--pdf", pdf_path, "--poppler", poppler_path]
    if debug_folder:
        command += ["--debug-tiles", debug_folder]

    result = subprocess.run(command, capture_output=True, text=True, check=True)
    return result
