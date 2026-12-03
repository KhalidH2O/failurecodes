import pandas as pd

from database.database import Database
import api_client

from logger import setup_logger

# ---------------------------------------------------------
# NORMALIZATION
# ---------------------------------------------------------

def normalize_text(value):
    if pd.isna(value):
        return None

    value = str(value).strip()

    return value if value else None

def normalize_identity(value):
    value = normalize_text(value)
    return value.upper() if value else None

def normalize_type(value):
    value = normalize_text(value)
    return value.upper() if value else None


def normalize_parent(value):
    if pd.isna(value):
        return None

    return int(value)


# A hierarchy identity is the code + organization + type
# + immediate parent. Parent is None only for CLASS.

def make_key(code, orgid, failure_type, parent):
    return (
        normalize_identity(code),
        normalize_identity(orgid),
        normalize_type(failure_type),
        normalize_parent(parent)
    )

# ---------------------------------------------------------
# FILTER EXISTING FAILURE LIST RECORDS
# ---------------------------------------------------------


def filter_existing(payloads, existing_rows):

    existing_keys = {
        make_key(code, orgid, failure_type, parent)
        for _, code, parent, failure_type, orgid in existing_rows
    }

    new_payloads = []

    for payload in payloads:

        key = make_key(
            payload.get("failurecode"),
            payload.get("orgid"),
            payload.get("type"),
            payload.get("parent")
        )

        if key in existing_keys:
            continue

        new_payloads.append(payload)

        # Critical: prevent the same identity from being accepted more than once in this payload batch
        existing_keys.add(key)

    skipped = len(payloads) - len(new_payloads)

    return new_payloads, skipped

# ---------------------------------------------------------
# BUILD AND VALIDATE ID LOOKUPS
# ---------------------------------------------------------

def build_lookup(rows, columns, key_columns, level_name):

    df = pd.DataFrame(rows, columns=columns)

    if df.empty:
        return df

    # Normalize hierarchy identity fields consistently
    df["failurecode"] = df["failurecode"].map(normalize_identity)
    df["orgid"] = df["orgid"].map(normalize_identity)
    df["type"] = df["type"].map(normalize_type)

    # Normalize numeric identifiers
    df["failurelist"] = pd.to_numeric(
        df["failurelist"],
        errors="coerce"
    ).astype("Int64")

    df["parent"] = pd.to_numeric(
        df["parent"],
        errors="coerce"
    ).astype("Int64")

    if df["failurelist"].isna().any():
        raise ValueError(
            f"{level_name}: Records found without FAILURELIST IDs."
        )

    # Check for duplicate hierarchy identities
    if df.duplicated(subset=key_columns, keep=False).any():

        duplicates = df.loc[
            df.duplicated(subset=key_columns, keep=False)
        ]

        raise ValueError(
            f"{level_name}: Duplicate hierarchy identities found.\n"
            f"{duplicates[key_columns + ['failurelist']].head(20)}"
        )

    # Verify that each FAILURELIST ID identifies only one record
    if df["failurelist"].duplicated().any():
        raise ValueError(
            f"{level_name}: A FAILURELIST ID is associated "
            "with multiple records."
        )

    return df

# ---------------------------------------------------------
# RESOLUTION VALIDATION
# ---------------------------------------------------------

def require_resolved(df, id_column, level_name, identity_columns=None):

    missing = df[id_column].isna()

    if missing.any():

        sample_columns = identity_columns or list(df.columns)

        sample = df.loc[
            missing,
            [c for c in sample_columns if c in df.columns]
        ].head(20)

        raise ValueError(
            f"{level_name}: {missing.sum()} records could not be "
            f"resolved.\n"
            f"These hierarchy identities could not be matched:\n"
            f"{sample.to_string(index=False)}"
        )


# ---------------------------------------------------------
# LOAD ONE HIERARCHY LEVEL
# ---------------------------------------------------------

def load_level(
    db,
    logger,
    orgids,
    payloads,
    failure_type,
    enabled,
    level_name
):

    # Retrieve existing records.
    existing_rows = db.query_failurelist(
        orgids=orgids,
        failure_type=failure_type
    )

    # Identify records missing under their exact parent.
    missing_payloads, skipped = filter_existing(
        payloads,
        existing_rows
    )

    logger.info("=" * 55)
    logger.info(f"{level_name} STAGE")
    logger.info(f"Source records: {len(payloads)}")
    logger.info(f"Already existing: {skipped}")
    logger.info(f"Missing records: {len(missing_payloads)}")

    # Load only missing records when enabled.
    if enabled:

        if missing_payloads:

            logger.info(
                f"Posting {len(missing_payloads)} missing "
                f"{level_name} records..."
            )

            api_client.post_failurelist(missing_payloads)

        else:
            logger.info(f"No new {level_name} records to load.")

    else:

        logger.info(
            f"{level_name} loading disabled. "
            "Existing records will still be retrieved."
        )

    # Retrieve records again to obtain their actual Maximo IDs.
    final_rows = db.query_failurelist(
        orgids=orgids,
        failure_type=failure_type
    )

    logger.info(
        f"{level_name} records found after stage: {len(final_rows)}"
    )

    return final_rows


# ---------------------------------------------------------
# PAYLOAD BUILDER
# ---------------------------------------------------------

def make_payloads(df, code_column, parent_column=None, failure_type=None):

    columns = [code_column, "orgid"]

    if parent_column:
        columns.append(parent_column)

    payload_df = df[columns].copy()

    payload_df.rename(
        columns={code_column: "failurecode"},
        inplace=True
    )

    if parent_column:
        payload_df.rename(
            columns={parent_column: "parent"},
            inplace=True
        )

        payload_df["parent"] = payload_df["parent"].map(
            normalize_parent
        )

    if failure_type:
        payload_df["type"] = failure_type

    payload_df["adp_pvupdate"] = 1

    return payload_df.to_dict(orient="records")


# ---------------------------------------------------------
# MAIN FAILURE LIST EXPORT
# ---------------------------------------------------------

def export_failurelist(
    source: pd.DataFrame,
    load_classes:bool,
    load_problems:bool,
    load_causes:bool,
    load_remedies:bool
):

    db = Database()
    logger = setup_logger()

    try:

        # -------------------------------------------------
        # INPUT VALIDATION
        # -------------------------------------------------

        code_list = ["failure", "prob", "cause", "remedy"]

        codes = [
            col for col in source.columns
            if "desc" not in str(col).lower()
            and any(
                code in str(col).lower()
                for code in code_list
            )
        ]

        org = [
            col for col in source.columns
            if "org" in str(col).lower()
        ]

        if len(codes) != 4:
            raise ValueError(
                f"Expected 4 code columns, found: {codes}"
            )

        if len(org) != 1:
            raise ValueError(
                "ORGID column format incorrect. "
                "Provide one column of ORGID."
            )

        codes.extend(org)

        FCLASS = codes[0]
        PROBLEM = codes[1]
        CAUSE = codes[2]
        REMEDY = codes[3]
        ORGID = codes[4]

        logger.info("Detected input columns:")
        logger.info(f"Failure Class: {FCLASS}")
        logger.info(f"Problem: {PROBLEM}")
        logger.info(f"Cause: {CAUSE}")
        logger.info(f"Remedy: {REMEDY}")
        logger.info(f"ORGID: {ORGID}")

        rename_cols = {
            FCLASS: "failurecode",
            PROBLEM: "problem",
            CAUSE: "cause",
            REMEDY: "remedy",
            ORGID: "orgid"
        }

        all_codes = source[codes].copy()

        for column in codes:
            all_codes[column] = (
                all_codes[column]
                .astype("string")
                .str.strip()
            )

        all_codes.replace("", pd.NA, inplace=True)

        all_codes.rename(
            columns=rename_cols,
            inplace=True
        )

        # A valid hierarchy row must have a Class and ORGID.
        all_codes.dropna(
            subset=["failurecode", "orgid"],
            inplace=True
        )

        if all_codes.empty:
            raise ValueError(
                "No valid Failure Class and ORGID records found."
            )

        # -------------------------------------------------
        # BUILD LEVEL DATAFRAMES
        # -------------------------------------------------

        fclass = (
            all_codes[["failurecode", "orgid"]]
            .drop_duplicates()
            .reset_index(drop=True)
        )

        problem = (
            all_codes.dropna(subset=["problem"])
            [["failurecode", "problem", "orgid"]]
            .drop_duplicates()
            .reset_index(drop=True)
        )

        cause = (
            all_codes.dropna(subset=["problem", "cause"])
            [["failurecode", "problem", "cause", "orgid"]]
            .drop_duplicates()
            .reset_index(drop=True)
        )

        remedy = (
            all_codes.dropna(subset=["problem", "cause", "remedy"])
            [["failurecode", "problem", "cause", "remedy", "orgid"]]
            .drop_duplicates()
            .reset_index(drop=True)
        )

        problem["type"] = "PROBLEM"
        cause["type"] = "CAUSE"
        remedy["type"] = "REMEDY"

        unique_orgids = (
            all_codes["orgid"]
            .dropna()
            .unique()
            .tolist()
        )

        if not unique_orgids:
            raise ValueError("No valid ORGIDs found.")

        logger.info("=" * 55)
        logger.info("FAILURE LIST LOADER STARTED")
        logger.info(f"Organizations: {unique_orgids}")
        logger.info(f"Failure Classes: {len(fclass)}")
        logger.info(f"Problems: {len(problem)}")
        logger.info(f"Causes: {len(cause)}")
        logger.info(f"Remedies: {len(remedy)}")

        # =================================================
        # 1. FAILURE CLASS
        # =================================================

        logger.info("=" * 55)
        logger.info("PROCESSING FAILURE CLASSES")

        fclass["adp_pvupdate"] = 1

        class_payloads = make_payloads(
            fclass,
            code_column="failurecode"
        )

        class_result = load_level(
            db=db,
            logger=logger,
            orgids=unique_orgids,
            payloads=class_payloads,
            failure_type=None,
            enabled=load_classes,
            level_name="CLASS"
        )
        class_df = build_lookup(
            class_result,
            columns=[
                "failurelist",
                "failurecode",
                "parent",
                "type",
                "orgid"
            ],
            key_columns=["failurecode", "orgid", "type", "parent"],
            level_name="CLASS"
        )

        class_df = class_df[
            ["failurelist", "failurecode", "orgid"]
        ].rename(
            columns={"failurelist": "class_failurelist"}
        )

        fclass = fclass.merge(
            class_df,
            on=["failurecode", "orgid"],
            how="left",
            validate="many_to_one"
        )

        require_resolved(
            fclass,
            "class_failurelist",
            "CLASS"
        )

        fclass["class_failurelist"] = (
            fclass["class_failurelist"].astype("Int64")
        )

        # =================================================
        # 2. PROBLEM
        # =================================================

        logger.info("=" * 55)
        logger.info("PROCESSING PROBLEMS")

        # Attach actual Class ID to each Problem.
        problem = problem.merge(
            fclass[
                ["failurecode", "orgid", "class_failurelist"]
            ],
            on=["failurecode", "orgid"],
            how="left",
            validate="many_to_one"
        )

        require_resolved(
            problem,
            "class_failurelist",
            "PROBLEM"
        )

        problem_payloads = make_payloads(
            problem,
            code_column="problem",
            parent_column="class_failurelist",
            failure_type="PROBLEM"
        )

        problem_result = load_level(
            db=db,
            logger=logger,
            orgids=unique_orgids,
            payloads=problem_payloads,
            failure_type="PROBLEM",
            enabled=load_problems,
            level_name="PROBLEM"
        )

        problem_df = build_lookup(
            problem_result,
            columns=[
                "failurelist",
                "failurecode",
                "parent",
                "type",
                "orgid"
            ],
            key_columns=[
                "failurecode",
                "orgid",
                "type",
                "parent"
            ],
            level_name="PROBLEM"
        )

        problem_df = problem_df[
            ["failurelist", "failurecode", "parent", "type", "orgid"]
        ].rename(
            columns={
                "failurelist": "problem_failurelist",
                "failurecode": "problem",
                "parent": "class_failurelist"
            }
        )

        problem = problem.merge(
            problem_df,
            on=[
                "problem",
                "orgid",
                "type",
                "class_failurelist"
            ],
            how="left",
            validate="many_to_one"
        )

        require_resolved(
            problem,
            "problem_failurelist",
            "PROBLEM"
        )

        problem["problem_failurelist"] = (
            problem["problem_failurelist"].astype("Int64")
        )

        # =================================================
        # 3. CAUSE
        # =================================================

        logger.info("=" * 55)
        logger.info("PROCESSING CAUSES")

        # Attach the actual Class ID.
        cause = cause.merge(
            fclass[
                ["failurecode", "orgid", "class_failurelist"]
            ],
            on=["failurecode", "orgid"],
            how="left",
            validate="many_to_one"
        )

        require_resolved(
            cause,
            "class_failurelist",
            "CAUSE"
        )

        # Resolve the actual Problem ID using its
        # immediate parent Class ID.
        cause = cause.merge(
            problem[
                [
                    "failurecode",
                    "problem",
                    "orgid",
                    "class_failurelist",
                    "problem_failurelist"
                ]
            ],
            on=[
                "failurecode",
                "problem",
                "orgid",
                "class_failurelist"
            ],
            how="left",
            validate="many_to_one"
        )
        require_resolved(
            cause,
            "problem_failurelist",
            "CAUSE"
        )

        cause_payloads = make_payloads(
            cause,
            code_column="cause",
            parent_column="problem_failurelist",
            failure_type="CAUSE"
        )

        cause_result = load_level(
            db=db,
            logger=logger,
            orgids=unique_orgids,
            payloads=cause_payloads,
            failure_type="CAUSE",
            enabled=load_causes,
            level_name="CAUSE"
        )

        cause_df = build_lookup(
            cause_result,
            columns=[
                "failurelist",
                "failurecode",
                "parent",
                "type",
                "orgid"
            ],
            key_columns=[
                "failurecode",
                "orgid",
                "type",
                "parent"
            ],
            level_name="CAUSE"
        )

        cause_df = cause_df[
            ["failurelist", "failurecode", "parent", "type", "orgid"]
        ].rename(
            columns={
                "failurelist": "cause_failurelist",
                "failurecode": "cause",
                "parent": "problem_failurelist"
            }
        )

        cause = cause.merge(
            cause_df,
            on=[
                "cause",
                "orgid",
                "type",
                "problem_failurelist"
            ],
            how="left",
            validate="many_to_one"
        )

        require_resolved(
            cause,
            "cause_failurelist",
            "CAUSE"
        )

        cause["cause_failurelist"] = (
            cause["cause_failurelist"].astype("Int64")
        )

        # =================================================
        # 4. REMEDY
        # =================================================

        logger.info("=" * 55)
        logger.info("PROCESSING REMEDIES")

        # Attach actual Class ID.
        remedy = remedy.merge(
            fclass[
                ["failurecode", "orgid", "class_failurelist"]
            ],
            on=["failurecode", "orgid"],
            how="left",
            validate="many_to_one"
        )

        require_resolved(
            remedy,
            "class_failurelist",
            "REMEDY"
        )

        # Resolve actual Problem ID using Class ID.
        remedy = remedy.merge(
            problem[
                [
                    "failurecode",
                    "problem",
                    "orgid",
                    "class_failurelist",
                    "problem_failurelist"
                ]
            ],
            on=[
                "failurecode",
                "problem",
                "orgid",
                "class_failurelist"
            ],
            how="left",
            validate="many_to_one"
        )

        require_resolved(
            remedy,
            "problem_failurelist",
            "REMEDY"
        )

        # Resolve actual Cause ID using immediate Problem ID.
        remedy = remedy.merge(
            cause[
                [
                    "cause",
                    "orgid",
                    "problem_failurelist",
                    "cause_failurelist"
                ]
            ],
            on=[
                "cause",
                "orgid",
                "problem_failurelist"
            ],
            how="left",
            validate="many_to_one"
        )

        require_resolved(
            remedy,
            "cause_failurelist",
            "REMEDY"
        )

        remedy_payloads = make_payloads(
            remedy,
            code_column="remedy",
            parent_column="cause_failurelist",
            failure_type="REMEDY"
        )

        remedy_result = load_level(
            db=db,
            logger=logger,
            orgids=unique_orgids,
            payloads=remedy_payloads,
            failure_type="REMEDY",
            enabled=load_remedies,
            level_name="REMEDY"
        )

        remedy_df = build_lookup(
            remedy_result,
            columns=[
                "failurelist",
                "failurecode",
                "parent",
                "type",
                "orgid"
            ],
            key_columns=[
                "failurecode",
                "orgid",
                "type",
                "parent"
            ],
            level_name="REMEDY"
        )
        
        remedy_df = remedy_df[
            ["failurelist", "failurecode", "parent", "type", "orgid"]
        ].rename(
            columns={
                "failurelist": "remedy_failurelist",
                "failurecode": "remedy",
                "parent": "cause_failurelist"
            }
        )

        # Verify every expected Remedy now exists.
        remedy_check = remedy.merge(
            remedy_df[
                ["failurelist", "failurecode", "parent", "type", "orgid"]
            ].rename(
                columns={
                    "failurelist": "remedy_failurelist",
                    "failurecode": "remedy",
                    "parent": "cause_failurelist"
                }
            ),
            on=[
                "remedy",
                "orgid",
                "type",
                "cause_failurelist"
            ],
            how="left",
            validate="many_to_one"
        )

        require_resolved(
            remedy_check,
            "remedy_failurelist",
            "REMEDY"
        )

        # COMPLETION

        logger.info("=" * 55)
        logger.info("FAILURE LIST LOAD COMPLETED SUCCESSFULLY")
        logger.info(f"Classes verified: {len(fclass)}")
        logger.info(f"Problems verified: {len(problem)}")
        logger.info(f"Causes verified: {len(cause)}")
        logger.info(f"Remedies verified: {len(remedy_check)}")
        logger.info("=" * 55)

    finally:
        db.close()