"""
Tests for the restocking endpoints (recommendations + order submission).
"""
import pytest


class TestRestockRecommendations:
    """Test suite for GET /api/restock/recommendations."""

    def test_get_recommendations_ok(self, client):
        """Endpoint returns 200 with the expected top-level shape."""
        response = client.get("/api/restock/recommendations")
        assert response.status_code == 200

        data = response.json()
        assert "recommendations" in data
        assert "total_restock_cost" in data
        assert "unmatched_skus" in data
        assert isinstance(data["recommendations"], list)
        assert isinstance(data["unmatched_skus"], list)

    def test_recommendation_item_shape(self, client):
        """Each recommendation carries the joined inventory + forecast fields."""
        data = client.get("/api/restock/recommendations").json()
        assert len(data["recommendations"]) > 0

        for rec in data["recommendations"]:
            for field in ("sku", "name", "category", "unit_cost", "current_demand",
                          "forecasted_demand", "restock_qty", "restock_cost",
                          "trend", "gap", "urgency_rank"):
                assert field in rec

    def test_restock_qty_and_cost_math(self, client):
        """Restock qty == forecasted demand; cost == qty * unit_cost (rounded)."""
        data = client.get("/api/restock/recommendations").json()
        for rec in data["recommendations"]:
            assert rec["restock_qty"] == rec["forecasted_demand"]
            assert rec["restock_cost"] == round(rec["forecasted_demand"] * rec["unit_cost"], 2)
            assert rec["gap"] == rec["forecasted_demand"] - rec["current_demand"]

    def test_total_restock_cost_is_sum(self, client):
        """total_restock_cost equals the sum of all recommendation costs."""
        data = client.get("/api/restock/recommendations").json()
        expected = round(sum(r["restock_cost"] for r in data["recommendations"]), 2)
        assert data["total_restock_cost"] == expected

    def test_urgency_sort_increasing_first(self, client):
        """Every 'increasing'-trend item precedes every non-increasing one, and
        urgency_rank is a 1-based sequence following that order."""
        recs = client.get("/api/restock/recommendations").json()["recommendations"]

        # Once a non-increasing item appears, no increasing item may follow.
        seen_non_increasing = False
        for rec in recs:
            if rec["trend"] != "increasing":
                seen_non_increasing = True
            elif seen_non_increasing:
                pytest.fail("An 'increasing' item appeared after a non-increasing one")

        assert [r["urgency_rank"] for r in recs] == list(range(1, len(recs) + 1))


class TestRestockOrder:
    """Test suite for POST /api/restock/order."""

    def test_place_order_creates_submitted_order(self, client):
        """A valid restock order is created with Submitted status and the correct
        category-based lead time, and then appears in GET /api/orders.

        The POST-then-GET assertions live in one test because the in-memory orders
        list is shared across the TestClient session (avoids cross-test coupling).
        """
        # Sensors lead time is 10 days.
        payload = {
            "items": [
                {"sku": "SNR-420", "name": "Temperature Sensor Module",
                 "quantity": 182, "unit_price": 45.50}
            ],
            "budget": 70000
        }
        response = client.post("/api/restock/order", json=payload)
        assert response.status_code == 201

        order = response.json()
        assert order["status"] == "Submitted"
        assert order["customer"] == "Internal Restock"
        assert order["total_value"] == round(182 * 45.50, 2)

        # Expected delivery is order_date + 10 days (Sensors category lead time).
        from datetime import datetime
        ordered = datetime.fromisoformat(order["order_date"])
        expected = datetime.fromisoformat(order["expected_delivery"])
        assert (expected - ordered).days == 10

        # The new order is now visible via the orders endpoint.
        orders = client.get("/api/orders").json()
        assert any(o["order_number"] == order["order_number"] for o in orders)

    def test_lead_time_is_worst_case_across_categories(self, client):
        """With mixed categories, expected delivery uses the slowest lead time."""
        payload = {
            "items": [
                # Sensors = 10 days, Actuators = 18 days -> order should use 18.
                {"sku": "SNR-420", "name": "Temperature Sensor Module",
                 "quantity": 10, "unit_price": 45.50},
                {"sku": "MTR-304", "name": "Electric Motor 5HP",
                 "quantity": 5, "unit_price": 320.00},
            ]
        }
        order = client.post("/api/restock/order", json=payload).json()
        from datetime import datetime
        ordered = datetime.fromisoformat(order["order_date"])
        expected = datetime.fromisoformat(order["expected_delivery"])
        assert (expected - ordered).days == 18

    def test_empty_items_rejected(self, client):
        """Submitting with no items returns 400."""
        response = client.post("/api/restock/order", json={"items": []})
        assert response.status_code == 400
