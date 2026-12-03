import os
import sys
import oracledb

from sqlalchemy import create_engine, text, bindparam
import database.url_builder as url

if getattr(sys, "frozen", False):
    app_dir = os.path.dirname(sys.executable)
else:
    app_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

client_dir = os.path.join(app_dir, "instantclient_19_33")

os.add_dll_directory(client_dir)
os.environ["PATH"] = client_dir + os.pathsep + os.environ["PATH"]

oracledb.init_oracle_client(lib_dir=client_dir)

class Database:
    def __init__(self):
        self.engine = create_engine(url.db_url, pool_pre_ping=True)

    def query_failurecodes(self):
        with self.engine.begin() as connection:
            codes_query = text("SELECT FAILURECODE, DESCRIPTION, ORGID FROM FAILURECODE")

            codes_result = connection.execute(codes_query)

            return codes_result.fetchall()

    def query_failurelist(self, orgids, failure_type=None):
            with self.engine.begin() as connection:

                if failure_type is None:               
                    class_query = text("""
                    SELECT FAILURELIST, FAILURECODE, PARENT, TYPE, ORGID FROM FAILURELIST
                    WHERE PARENT IS NULL AND TYPE IS NULL AND ORGID in :orgids
                    """).bindparams(bindparam("orgids", expanding=True))

                    params = {
                        "orgids" : list(orgids)
                        }

                else:
                    class_query = text("""
                    SELECT FAILURELIST, FAILURECODE, PARENT, TYPE, ORGID FROM FAILURELIST
                    WHERE TYPE = :failure_type AND ORGID in :orgids
                    """).bindparams(bindparam("orgids", expanding=True))

                    params = {
                        "orgids" : list(orgids),
                        "failure_type" : failure_type}

                class_result = connection.execute(class_query, params)

                return class_result.fetchall()

    def close(self):
        self.engine.dispose()