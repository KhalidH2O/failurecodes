import os
from dotenv import load_dotenv
import json
from sqlalchemy import URL

load_dotenv()

drivername = os.getenv("DRIVERNAME")
username = os.getenv("USER")
password = os.getenv("PASSWORD")
host = os.getenv("HOST")
port = os.getenv("PORT")
database = os.getenv("DATABASE")
service_name = os.getenv("SERVICE_NAME")

if drivername == "oracle+oracledb":
    db_url = URL.create(
        drivername=drivername,
        username=username,
        password=password,
        host=host,
        port=int(port) if port else None,
        query={"service_name": service_name}
    )

else:
    query_env = os.getenv("QUERY")
    query = json.loads(query_env) if query_env else {}

    db_url = URL.create(
        drivername=drivername,
        username=username,
        password=password,
        host=host,
        port=int(port) if port else None,
        database=database,
        query=query
    )