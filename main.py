import pandas as pd
import os
from dotenv import load_dotenv 
from pathlib import Path

from failurecodes import export_failurecodes
from failurelist import export_failurelist

load_dotenv()

def env_bool(name):
    value = os.getenv(name)

    if value is None:
        raise ValueError(f"{name} is missing from .env")

    value = value.strip().lower()

    if value not in {"true", "false", "1", "0", "yes", "no"}:
        raise ValueError(f"Invalid boolean value for {name}: {value}")

    return value in {"true", "1", "yes"}

def main():
    input_name = os.getenv("INPUT")
    
    if not input_name:
        raise ValueError("INPUT is not configured in the .env file!")

    input_file = Path("files") / input_name

    if not input_file.is_file():
        raise FileNotFoundError(f"Input file not found: {input_file}")
    
    source = pd.read_excel(input_file)

    load_classes = env_bool("LOAD_CLASSES")
    load_problems = env_bool("LOAD_PROBLEMS")
    load_causes = env_bool("LOAD_CAUSES")
    load_remedies = env_bool("LOAD_REMEDIES")

    # Export Failure Codes
    output_filename = os.getenv("OUTPUT")

    if output_filename:
        dest = os.path.join("files", os.getenv("OUTPUT"))
    else:
        dest = None

    export_failurelist(
        source,
        load_classes=load_classes,
        load_problems=load_problems,
        load_causes=load_causes,
        load_remedies=load_remedies
    )

    export_failurecodes(source,dest)

if __name__ == "__main__":
    main()