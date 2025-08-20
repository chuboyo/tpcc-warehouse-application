import os
import logging
from typing import Any, Dict, List, Optional

import boto3
import psycopg2
import psycopg2.extras

from .base_connector import BaseDatabaseConnector

logger = logging.getLogger(__name__)


class AuroraDSQLConnector(BaseDatabaseConnector):
    """
    A minimal connector for Amazon Aurora DSQL using IAM token authentication and TLS.

    This connector manages secure connections to an Aurora DSQL cluster by generating
    short-lived IAM tokens, handling PostgreSQL connections via psycopg2, and providing
    convenience methods for executing queries.

    Environment Variables:
        REGION (str): AWS region where the Aurora cluster is deployed. (required)
        DSQL_CLUSTER_ENDPOINT (str): Aurora DSQL cluster endpoint. (required)
        DSQL_DB_NAME (str): Database name. Defaults to "postgres".
        DSQL_DB_USER (str): Database user. Defaults to "admin".
        DSQL_SSLMODE (str): SSL mode for PostgreSQL connection. Defaults to "require".

    Methods:
        _token() -> str:
            Generates an IAM database authentication token using boto3.

        _connect():
            Establishes a psycopg2 connection if none exists or if the previous one was closed.

        test_connection() -> bool:
            Tests connectivity by executing "SELECT 1". Returns True on success.

        execute_query(query: str, params: Optional[tuple] = None) -> List[Dict[str, Any]]:
            Executes a query with optional parameters.
            - For SELECT queries: returns a list of rows as dictionaries.
            - For non-SELECT queries: commits and returns [{'rowcount': N}].
            Rolls back on exception to clear aborted transactions.

        get_provider_name() -> str:
            Returns the provider name ("Amazon Aurora DSQL").

        close_connection():
            Closes the active database connection and resets it to None.

    Example:
        >>> db = AuroraDSQLConnector()
        >>> if db.test_connection():
        ...     rows = db.execute_query("SELECT now()")
        ...     print(rows)
        >>> db.close_connection()
    """

    def __init__(self):
        super().__init__()
        self.provider_name = "Amazon Aurora DSQL"

        self.region = os.getenv("REGION")
        self.host = os.getenv("DSQL_CLUSTER_ENDPOINT")
        self.db = os.getenv("DSQL_DB_NAME", "postgres")
        self.user = os.getenv("DSQL_DB_USER", "admin")
        self.sslmode = os.getenv("DSQL_SSLMODE", "require")

        if not self.region:
            raise ValueError("AWS_REGION is required")
        if not self.host:
            raise ValueError("DSQL_CLUSTER_ENDPOINT is required")

        self.dsql = boto3.client("dsql", region_name=self.region)
        self.conn = None

    def _token(self) -> str:
        # Admin token is fine for study; switch to generate_db_connect_auth_token if using a custom DB role.
        return self.dsql.generate_db_connect_admin_auth_token(
            Hostname=self.host, Region=self.region
        )

    def _connect(self):
        if self.conn and not self.conn.closed:
            return
        self.conn = psycopg2.connect(
            host=self.host,
            port=5432,
            dbname=self.db,
            user=self.user,
            password=self._token(),
            sslmode=self.sslmode,
        )

    def test_connection(self) -> bool:
        try:
            self._connect()
            with self.conn.cursor() as cur:
                cur.execute("SELECT 1")
                return cur.fetchone()[0] == 1
        except Exception as e:
            logger.error(f"Aurora DSQL connection test failed: {e}")
            return False

    def execute_query(
        self, query: str, params: Optional[tuple] = None
    ) -> List[Dict[str, Any]]:
        """
        - If SELECT: returns list of dict rows.
        - Otherwise: commits and returns [{'rowcount': N}].
        """
        self._connect()
        try:
            with self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(query, params or ())
                if cur.description is None:
                    self.conn.commit()
                    return [{"rowcount": cur.rowcount}]
                rows = cur.fetchall()
                self.conn.commit()
                return [dict(r) for r in rows]
        except Exception:
            # IMPORTANT: clear the aborted transaction
            if self.conn and not self.conn.closed:
                self.conn.rollback()
            raise

    def get_provider_name(self) -> str:
        return self.provider_name

    def close_connection(self):
        try:
            if self.conn and not self.conn.closed:
                self.conn.close()
        finally:
            self.conn = None
