from pathlib import Path

DISCLAIMER = "This is not a medical diagnosis. Consult a doctor."

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
CSV_FILENAME = "clinical_case_rows.csv"
