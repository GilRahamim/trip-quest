from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = REPO_ROOT / "instructions_and_data" / "data"
SCENARIOS_DIR = REPO_ROOT / "instructions_and_data" / "scenarios"
OUTPUT_FORMAT_DIR = REPO_ROOT / "instructions_and_data" / "output-format"
VALIDATOR = REPO_ROOT / "instructions_and_data" / "selfValidationTool" / "validate.py"
SOLUTION_DIR = REPO_ROOT / "your_solution"
OUTPUTS_DIR = SOLUTION_DIR / "outputs"
