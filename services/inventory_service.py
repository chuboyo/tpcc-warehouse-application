"""
Inventory service for TPC-C operations
"""

import logging
from typing import Any, Dict, List, Optional

from database.base_connector import BaseDatabaseConnector

logger = logging.getLogger(__name__)


class InventoryService:
    """Service class for inventory-related operations"""

    def __init__(self, db_connector: BaseDatabaseConnector):
        self.db = db_connector

    def get_stock_level(
        self, warehouse_id: int, district_id: int, threshold: int
    ) -> Dict[str, Any]:
        """Execute TPC-C Stock Level transaction"""
        try:
            return self.db.get_stock_level(warehouse_id, district_id, threshold)
        except Exception as e:
            logger.error(f"Stock level service error: {str(e)}")
            return {"success": False, "error": str(e)}

    def get_inventory(
        self,
        warehouse_id: Optional[int] = None,
        low_stock_threshold: int = 10,
        item_search: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """Get inventory data with optional filters"""
        try:
            return self.db.get_inventory(
                warehouse_id, low_stock_threshold, item_search, limit
            )
        except Exception as e:
            logger.error(f"Get inventory service error: {str(e)}")
            return []


    def get_inventory_paginated(
        self,
        warehouse_id: Optional[int] = None,
        low_stock_threshold: int = 10,
        item_search: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Dict[str, Any]:
        """
        Retrieve paginated inventory data with optional filters.

        Queries the TPCC `stock`, `item`, and `warehouse` tables to return inventory
        rows matching specified conditions. Results include pagination metadata and
        fields formatted for template compatibility.

        Args:
            warehouse_id (Optional[int]): Filter inventory by warehouse ID.
            low_stock_threshold (int): Return only items with quantity below this value.
                Defaults to 10.
            item_search (Optional[str]): Case-insensitive search string applied to
                item name (`i_name`) or item data (`i_data`).
            limit (int): Maximum number of rows per page (1–1000). Defaults to 100.
            offset (int): Number of rows to skip for pagination. Defaults to 0.

        Returns:
            Dict[str, Any]: A dictionary containing:
                - success (bool): True if query executed successfully.
                - error (str, optional): Error message if the query fails.
                - inventory (List[Dict]): List of inventory rows with keys:
                    s_i_id, i_name, i_data, s_w_id, w_name, s_quantity,
                    i_price, s_ytd, s_order_cnt.
                - total_count (int): Total number of rows matching the filters.
                - limit (int): Page size used.
                - offset (int): Starting offset.
                - has_next (bool): True if additional pages are available.
                - has_prev (bool): True if a previous page exists.

        Notes:
            - `limit` is normalized to [1, 1000].
            - `offset` is normalized to ≥ 0.
            - `low_stock_threshold` is normalized to ≥ 0.
            - Results are ordered by `s_quantity ASC, i_name ASC`.
            - On error, returns an empty result set with error details.

        Example:
            >>> svc.get_inventory_paginated(warehouse_id=1, item_search="widget", limit=5)
            {
                "success": True,
                "inventory": [...],
                "total_count": 42,
                "limit": 5,
                "offset": 0,
                "has_next": True,
                "has_prev": False
            }
        """
        # normalize
        try:
            limit = max(1, min(int(limit), 1000))
            offset = max(0, int(offset))
            low_stock_threshold = max(0, int(low_stock_threshold))
        except Exception:
            limit, offset, low_stock_threshold = 100, 0, 10

        where = ["s.s_quantity < %s"]
        params: list = [low_stock_threshold]

        if warehouse_id is not None:
            where.append("s.s_w_id = %s")
            params.append(warehouse_id)

        if item_search:
            where.append(
                "(LOWER(i.i_name) LIKE LOWER(%s) OR LOWER(i.i_data) LIKE LOWER(%s))"
            )
            like = f"%{item_search.strip()}%"
            params.extend([like, like])

        where_sql = "WHERE " + " AND ".join(where)

        # total count
        count_sql = f"""
            SELECT COUNT(*) AS count
            FROM tpcc.stock s
            JOIN tpcc.item      i ON s.s_i_id = i.i_id
            JOIN tpcc.warehouse w ON s.s_w_id = w.w_id
            {where_sql}
        """

        # data page — aliases match the Jinja template keys exactly
        data_sql = f"""
            SELECT
                s.s_i_id       AS s_i_id,
                i.i_name       AS i_name,
                i.i_data       AS i_data,
                s.s_w_id       AS s_w_id,
                w.w_name       AS w_name,
                s.s_quantity   AS s_quantity,
                i.i_price      AS i_price,
                s.s_ytd        AS s_ytd,
                s.s_order_cnt  AS s_order_cnt
            FROM tpcc.stock s
            JOIN tpcc.item      i ON s.s_i_id = i.i_id
            JOIN tpcc.warehouse w ON s.s_w_id = w.w_id
            {where_sql}
            ORDER BY s.s_quantity ASC, i.i_name ASC
            LIMIT %s OFFSET %s
        """

        try:
            total_row = self.db.execute_query(count_sql, tuple(params)) or [
                {"count": 0}
            ]
            total_count = int(total_row[0]["count"])

            rows = self.db.execute_query(data_sql, tuple(params + [limit, offset]))

            return {
                "success": True,
                "inventory": rows,  # rows now have s_i_id, i_name, i_data, s_w_id, w_name, s_quantity, i_price, s_ytd, s_order_cnt
                "total_count": total_count,
                "limit": limit,
                "offset": offset,
                "has_next": (offset + len(rows)) < total_count,
                "has_prev": offset > 0,
            }
        except Exception as e:
            logger.error(f"Get inventory paginated service error: {str(e)}")
            return {
                "error": str(e),
                "inventory": [],
                "total_count": 0,
                "limit": limit,
                "offset": offset,
                "has_next": False,
                "has_prev": False,
            }

    def get_low_stock_items(
        self, warehouse_id: Optional[int] = None, threshold: int = 10, limit: int = 50
    ) -> List[Dict[str, Any]]:
        """Get items with low stock levels"""
        try:
            query = """
                SELECT s.s_i_id, s.s_w_id, s.s_quantity, s.s_ytd, s.s_order_cnt,
                       i.i_name, i.i_price, i.i_data,
                       w.w_name
                FROM tpcc.stock s
                JOIN tpcc.item i ON i.i_id = s.s_i_id
                JOIN tpcc.warehouse w ON w.w_id = s.s_w_id
                WHERE s.s_quantity < %s
            """

            params = [threshold]

            if warehouse_id:
                query += " AND s.s_w_id = %s"
                params.append(warehouse_id)

            query += " ORDER BY s.s_quantity ASC LIMIT %s"
            params.append(limit)

            return self.db.execute_query(query, tuple(params))

        except Exception as e:
            logger.error(f"Get low stock items service error: {str(e)}")
            return []

    def get_item_details(self, item_id: int) -> Dict[str, Any]:
        """Get detailed information about a specific item"""
        try:
            # Get item information
            item_query = """
                SELECT i.*, COUNT(s.s_w_id) as warehouse_count,
                       AVG(s.s_quantity) as avg_stock,
                       MIN(s.s_quantity) as min_stock,
                       MAX(s.s_quantity) as max_stock,
                       SUM(s.s_ytd) as total_ytd,
                       SUM(s.s_order_cnt) as total_orders
                FROM tpcc.item i
                LEFT JOIN tpcc.stock s ON s.s_i_id = i.i_id
                WHERE i.i_id = %s
                GROUP BY i.i_id, i.i_im_id, i.i_name, i.i_price, i.i_data
            """

            item_result = self.db.execute_query(item_query, (item_id,))

            if not item_result:
                return {"success": False, "error": "Item not found"}

            item = item_result[0]

            # Get stock by warehouse
            stock_query = """
                SELECT s.s_w_id, s.s_quantity, s.s_ytd, s.s_order_cnt, s.s_remote_cnt,
                       w.w_name, w.w_city, w.w_state
                FROM tpcc.stock s
                JOIN tpcc.warehouse w ON w.w_id = s.s_w_id
                WHERE s.s_i_id = %s
                ORDER BY s.s_w_id
            """

            stock_by_warehouse = self.db.execute_query(stock_query, (item_id,))

            return {
                "success": True,
                "item": item,
                "stock_by_warehouse": stock_by_warehouse,
            }

        except Exception as e:
            logger.error(f"Get item details service error: {str(e)}")
            return {"success": False, "error": str(e)}

    def get_inventory_statistics(
        self, warehouse_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """Get inventory statistics"""
        try:
            stats = {}

            # Base query conditions
            where_clause = "WHERE 1=1"
            params = []

            if warehouse_id:
                where_clause += " AND s_w_id = %s"
                params.append(warehouse_id)

            # Total items in stock
            total_query = f"SELECT COUNT(*) as count FROM tpcc.stock {where_clause}"
            total_result = self.db.execute_query(total_query, tuple(params))
            stats["total_stock_records"] = (
                total_result[0]["count"] if total_result else 0
            )

            # Low stock items (< 10)
            low_stock_query = f"""
                SELECT COUNT(*) as count 
                FROM tpcc.stock 
                {where_clause} AND s_quantity < 10
            """
            low_stock_result = self.db.execute_query(low_stock_query, tuple(params))
            stats["low_stock_items"] = (
                low_stock_result[0]["count"] if low_stock_result else 0
            )

            # Out of stock items (= 0)
            out_of_stock_query = f"""
                SELECT COUNT(*) as count 
                FROM tpcc.stock 
                {where_clause} AND s_quantity = 0
            """
            out_of_stock_result = self.db.execute_query(
                out_of_stock_query, tuple(params)
            )
            stats["out_of_stock_items"] = (
                out_of_stock_result[0]["count"] if out_of_stock_result else 0
            )

            # Average stock quantity
            avg_stock_query = f"""
                SELECT AVG(s_quantity) as avg_quantity 
                FROM tpcc.stock 
                {where_clause}
            """
            avg_stock_result = self.db.execute_query(avg_stock_query, tuple(params))
            stats["avg_stock_quantity"] = (
                float(avg_stock_result[0]["avg_quantity"])
                if avg_stock_result and avg_stock_result[0]["avg_quantity"]
                else 0.0
            )

            # Total inventory value (approximate)
            value_query = f"""
                SELECT SUM(s.s_quantity * i.i_price) as total_value
                FROM tpcc.stock s
                JOIN tpcc.item i ON i.i_id = s.s_i_id
                {where_clause}
            """
            value_result = self.db.execute_query(value_query, tuple(params))
            stats["total_inventory_value"] = (
                float(value_result[0]["total_value"])
                if value_result and value_result[0]["total_value"]
                else 0.0
            )

            # Most ordered items
            top_items_query = f"""
                SELECT s.s_i_id, i.i_name, s.s_order_cnt, s.s_quantity
                FROM tpcc.stock s
                JOIN tpcc.item i ON i.i_id = s.s_i_id
                {where_clause}
                ORDER BY s.s_order_cnt DESC
                LIMIT 5
            """
            top_items_result = self.db.execute_query(top_items_query, tuple(params))
            stats["top_ordered_items"] = top_items_result

            return stats

        except Exception as e:
            logger.error(f"Get inventory statistics service error: {str(e)}")
            return {}

    def search_items(self, search_term: str, limit: int = 20) -> List[Dict[str, Any]]:
        """Search for items by name or data"""
        try:
            query = """
                SELECT DISTINCT i.i_id, i.i_name, i.i_price, i.i_data,
                       COUNT(s.s_w_id) as warehouse_count,
                       AVG(s.s_quantity) as avg_stock,
                       MIN(s.s_quantity) as min_stock
                FROM tpcc.item i
                LEFT JOIN tpcc.stock s ON s.s_i_id = i.i_id
                WHERE i.i_name ILIKE %s OR i.i_data ILIKE %s
                GROUP BY i.i_id, i.i_name, i.i_price, i.i_data
                ORDER BY i.i_name
                LIMIT %s
            """

            search_param = f"%{search_term}%"
            return self.db.execute_query(query, (search_param, search_param, limit))

        except Exception as e:
            logger.error(f"Search items service error: {str(e)}")
            return []

    def get_warehouse_inventory_summary(self, warehouse_id: int) -> Dict[str, Any]:
        """Get inventory summary for a specific warehouse"""
        try:
            summary_query = """
                SELECT 
                    COUNT(*) as total_items,
                    SUM(s_quantity) as total_quantity,
                    AVG(s_quantity) as avg_quantity,
                    COUNT(CASE WHEN s_quantity < 10 THEN 1 END) as low_stock_count,
                    COUNT(CASE WHEN s_quantity = 0 THEN 1 END) as out_of_stock_count,
                    SUM(s_ytd) as total_ytd,
                    SUM(s_order_cnt) as total_orders,
                    SUM(s.s_quantity * i.i_price) as total_value
                FROM tpcc.stock s
                JOIN tpcc.item i ON i.i_id = s.s_i_id
                WHERE s.s_w_id = %s
            """

            result = self.db.execute_query(summary_query, (warehouse_id,))

            if not result:
                return {"success": False, "error": "Warehouse not found"}

            summary = result[0]

            # Get warehouse info
            warehouse_query = """
                SELECT w_name, w_city, w_state
                FROM tpcc.warehouse
                WHERE w_id = %s
            """

            warehouse_result = self.db.execute_query(warehouse_query, (warehouse_id,))
            warehouse_info = warehouse_result[0] if warehouse_result else {}

            return {
                "success": True,
                "warehouse_id": warehouse_id,
                "warehouse_info": warehouse_info,
                "summary": summary,
            }

        except Exception as e:
            logger.error(f"Get warehouse inventory summary service error: {str(e)}")
            return {"success": False, "error": str(e)}
