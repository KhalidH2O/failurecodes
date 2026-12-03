import pandas as pd
import api_client

from logger import setup_logger

def export_failurecodes(source : pd.DataFrame, dest=None):
    logger = setup_logger()

    # Assign and filter columns to codes and description
    code_list = ["failure", "prob", "cause", "remedy"]

    codes = [col for col in source.columns if "desc" not in str(col).lower() and any(code in str(col).lower() for code in code_list)]
    desc = [col for col in source.columns if "desc" in str(col).lower()]
    org = [col for col in source.columns if "org" in str(col).lower()]

    if len(codes) != 4:
        raise ValueError(f"Expected 4 code columns, found: {codes}")

    if len(desc) != 4:
        raise ValueError(f"Expected 4 description columns, found: {desc}")

    if len(org) != 1:
        raise ValueError("Expected exactly one ORGID column.")
 
    # Create individual pairs of each row and append to a list
    all_pairs = []
    for i in range(min((len(codes)), len(desc))):
        pair = source[[codes[i], desc[i], org[0]]]

        pair.columns = ["failurecode", "description", "orgid"]
        all_pairs.append(pair)

    # Concatenate the pairs list, drop NAs and remove duplicates
    output = pd.concat(all_pairs, ignore_index=True).dropna().drop_duplicates()

    # For ADP_PVUPDATE field in ADP - Remove if not relevant
    output["adp_pvupdate"] = 1
    
    payloads = output.to_dict(orient="records")

    logger.info(f"Loading {len(payloads)} failure codes...")

    api_client.post_failurecodes(payloads)

    # Output to excel
    # output.to_excel(dest, index=False, sheet_name="FailureCodes")