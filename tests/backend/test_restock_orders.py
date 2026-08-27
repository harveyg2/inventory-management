"""
Tests for restocking order API endpoints.
"""
from datetime import datetime, timedelta

import pytest

import main


def _line(sku="WDG-001", name="Industrial Widget Type A", quantity=10,
          unit_cost=12.5, lead_time_days=14, supplier="Meridian Industrial Supply"):
    """Build a single restock order line payload."""
    return {
        "item_sku": sku,
        "item_name": name,
        "quantity": quantity,
        "unit_cost": unit_cost,
        "lead_time_days": lead_time_days,
        "supplier": supplier
    }


class TestRestockOrderEndpoints:
    """Test suite for submitted restocking order endpoints."""

    @pytest.fixture(autouse=True)
    def reset_restock_orders(self):
        """Clear the in-memory store so each test starts from a known state."""
        main.restock_orders.clear()
        yield
        main.restock_orders.clear()

    def test_get_all_restock_orders_empty(self, client):
        """Test that no restocking orders exist initially."""
        response = client.get("/api/restock-orders")
        assert response.status_code == 200

        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 0

    def test_create_restock_order(self, client):
        """Test submitting a restocking order."""
        payload = {"budget": 1000, "items": [_line()]}

        response = client.post("/api/restock-orders", json=payload)
        assert response.status_code == 201

        order = response.json()
        assert "id" in order
        assert "order_number" in order
        assert "status" in order
        assert "budget" in order
        assert "total_value" in order
        assert "created_date" in order
        assert "expected_delivery" in order
        assert "max_lead_time_days" in order
        assert isinstance(order["items"], list)
        assert len(order["items"]) == 1

    def test_create_restock_order_status_is_submitted(self, client):
        """Test that a new restocking order is marked Submitted."""
        response = client.post(
            "/api/restock-orders", json={"budget": 1000, "items": [_line()]}
        )
        assert response.status_code == 201
        assert response.json()["status"] == "Submitted"

    def test_created_restock_order_appears_in_get(self, client):
        """Test that a submitted order is returned by the list endpoint."""
        create = client.post(
            "/api/restock-orders", json={"budget": 1000, "items": [_line()]}
        )
        order_number = create.json()["order_number"]

        response = client.get("/api/restock-orders")
        assert response.status_code == 200

        data = response.json()
        assert len(data) == 1
        assert data[0]["order_number"] == order_number

    def test_restock_orders_returned_newest_first(self, client):
        """Test that the list endpoint returns the most recent order first."""
        first = client.post(
            "/api/restock-orders", json={"budget": 500, "items": [_line(quantity=1)]}
        ).json()
        second = client.post(
            "/api/restock-orders", json={"budget": 500, "items": [_line(quantity=2)]}
        ).json()

        data = client.get("/api/restock-orders").json()
        assert len(data) == 2
        assert data[0]["order_number"] == second["order_number"]
        assert data[1]["order_number"] == first["order_number"]

    def test_restock_order_number_sequence(self, client):
        """Test that order numbers increment with a zero-padded sequence."""
        first = client.post(
            "/api/restock-orders", json={"budget": 500, "items": [_line(quantity=1)]}
        ).json()
        second = client.post(
            "/api/restock-orders", json={"budget": 500, "items": [_line(quantity=1)]}
        ).json()

        year = datetime.now().year
        assert first["order_number"] == f"RST-{year}-0001"
        assert second["order_number"] == f"RST-{year}-0002"

    def test_restock_order_total_value_calculation(self, client):
        """Test that total value is the sum of quantity times unit cost."""
        items = [
            _line(sku="WDG-001", quantity=150, unit_cost=12.5, lead_time_days=14),
            _line(sku="GSK-203", name="High-Temperature Gasket",
                  quantity=100, unit_cost=8.2, lead_time_days=10)
        ]

        response = client.post(
            "/api/restock-orders", json={"budget": 5000, "items": items}
        )
        order = response.json()

        expected = 150 * 12.5 + 100 * 8.2
        assert abs(order["total_value"] - expected) < 0.01

    def test_restock_order_line_totals_calculated(self, client):
        """Test that each line carries its own computed line total."""
        items = [
            _line(sku="WDG-001", quantity=150, unit_cost=12.5),
            _line(sku="FLT-405", name="Oil Filter Cartridge",
                  quantity=58, unit_cost=6.45, lead_time_days=7)
        ]

        order = client.post(
            "/api/restock-orders", json={"budget": 5000, "items": items}
        ).json()

        for line in order["items"]:
            assert "line_total" in line
            expected = line["quantity"] * line["unit_cost"]
            assert abs(line["line_total"] - expected) < 0.01

    def test_restock_order_lead_time_is_maximum(self, client):
        """Test that the order lead time is the slowest line, not an average."""
        items = [
            _line(sku="FLT-405", lead_time_days=7),
            _line(sku="CTL-330", lead_time_days=35),
            _line(sku="GSK-203", lead_time_days=10)
        ]

        order = client.post(
            "/api/restock-orders", json={"budget": 5000, "items": items}
        ).json()

        assert order["max_lead_time_days"] == 35

    def test_restock_order_expected_delivery_offset(self, client):
        """Test that expected delivery is created date plus the max lead time."""
        order = client.post(
            "/api/restock-orders",
            json={"budget": 1000, "items": [_line(lead_time_days=21)]}
        ).json()

        created = datetime.strptime(order["created_date"], "%Y-%m-%d")
        delivery = datetime.strptime(order["expected_delivery"], "%Y-%m-%d")
        assert (delivery - created) == timedelta(days=21)

    def test_restock_order_dates_format(self, client):
        """Test that order dates are ISO calendar dates."""
        order = client.post(
            "/api/restock-orders", json={"budget": 1000, "items": [_line()]}
        ).json()

        for field in ("created_date", "expected_delivery"):
            assert len(order[field]) == 10
            assert order[field].count("-") == 2
            datetime.strptime(order[field], "%Y-%m-%d")

    def test_restock_order_field_types(self, client):
        """Test that numeric fields have proper types and valid ranges."""
        order = client.post(
            "/api/restock-orders", json={"budget": 1000, "items": [_line()]}
        ).json()

        assert isinstance(order["budget"], (int, float))
        assert isinstance(order["total_value"], (int, float))
        assert isinstance(order["max_lead_time_days"], int)
        assert order["total_value"] > 0
        assert order["max_lead_time_days"] > 0

        for line in order["items"]:
            assert isinstance(line["quantity"], int)
            assert isinstance(line["unit_cost"], (int, float))
            assert isinstance(line["lead_time_days"], int)
            assert line["quantity"] > 0

    def test_create_restock_order_over_budget_rejected(self, client):
        """Test that an order exceeding its budget is rejected."""
        payload = {
            "budget": 100,
            "items": [_line(sku="MTR-304", quantity=10, unit_cost=289.0)]
        }

        response = client.post("/api/restock-orders", json=payload)
        assert response.status_code == 400

        data = response.json()
        assert "detail" in data
        assert "exceeds budget" in data["detail"].lower()

    def test_over_budget_order_not_persisted(self, client):
        """Test that a rejected order does not land in the store."""
        client.post(
            "/api/restock-orders",
            json={"budget": 10, "items": [_line(quantity=100, unit_cost=50.0)]}
        )

        data = client.get("/api/restock-orders").json()
        assert len(data) == 0

    def test_create_restock_order_zero_quantity_rejected(self, client):
        """Test that a zero quantity line is rejected."""
        response = client.post(
            "/api/restock-orders",
            json={"budget": 1000, "items": [_line(quantity=0)]}
        )
        assert response.status_code == 400

        data = response.json()
        assert "detail" in data
        assert "greater than zero" in data["detail"].lower()

    def test_create_restock_order_negative_quantity_rejected(self, client):
        """Test that a negative quantity line is rejected."""
        response = client.post(
            "/api/restock-orders",
            json={"budget": 1000, "items": [_line(quantity=-5)]}
        )
        assert response.status_code == 400

    def test_create_restock_order_empty_items_rejected(self, client):
        """Test that an order with no lines fails validation."""
        response = client.post(
            "/api/restock-orders", json={"budget": 1000, "items": []}
        )
        assert response.status_code == 422

    def test_create_restock_order_zero_budget_rejected(self, client):
        """Test that a non-positive budget fails validation."""
        response = client.post(
            "/api/restock-orders", json={"budget": 0, "items": [_line()]}
        )
        assert response.status_code == 422

    def test_create_restock_order_negative_budget_rejected(self, client):
        """Test that a negative budget fails validation."""
        response = client.post(
            "/api/restock-orders", json={"budget": -100, "items": [_line()]}
        )
        assert response.status_code == 422

    def test_create_restock_order_missing_required_field_rejected(self, client):
        """Test that a line missing a required field fails validation."""
        response = client.post(
            "/api/restock-orders",
            json={"budget": 1000, "items": [{"item_sku": "WDG-001", "quantity": 5}]}
        )
        assert response.status_code == 422

    def test_create_restock_order_exactly_on_budget_accepted(self, client):
        """Test the boundary case where the order total equals the budget."""
        response = client.post(
            "/api/restock-orders",
            json={"budget": 125.0, "items": [_line(quantity=10, unit_cost=12.5)]}
        )
        assert response.status_code == 201
        assert response.json()["total_value"] == 125.0


class TestDemandForecastRestockingFields:
    """Test suite for the restocking fields added to demand forecasts."""

    def test_demand_forecasts_have_restocking_fields(self, client):
        """Test that every forecast exposes cost, lead time and supplier."""
        response = client.get("/api/demand")
        assert response.status_code == 200

        data = response.json()
        assert len(data) > 0

        for forecast in data:
            assert "unit_cost" in forecast
            assert "lead_time_days" in forecast
            assert "supplier" in forecast

    def test_demand_forecast_costs_are_positive(self, client):
        """Test that unit costs are usable for budget arithmetic."""
        data = client.get("/api/demand").json()

        for forecast in data:
            assert isinstance(forecast["unit_cost"], (int, float))
            assert forecast["unit_cost"] > 0

    def test_demand_forecast_lead_times_are_positive(self, client):
        """Test that lead times are positive whole days."""
        data = client.get("/api/demand").json()

        for forecast in data:
            assert isinstance(forecast["lead_time_days"], int)
            assert forecast["lead_time_days"] > 0

    def test_demand_forecast_suppliers_present(self, client):
        """Test that every forecast names a supplier."""
        data = client.get("/api/demand").json()

        for forecast in data:
            assert isinstance(forecast["supplier"], str)
            assert len(forecast["supplier"]) > 0

    def test_psu_501_cost_matches_inventory(self, client):
        """Test that the one SKU shared with inventory is priced consistently."""
        forecasts = client.get("/api/demand").json()
        inventory = client.get("/api/inventory").json()

        forecast = next(f for f in forecasts if f["item_sku"] == "PSU-501")
        item = next(i for i in inventory if i["sku"] == "PSU-501")

        assert abs(forecast["unit_cost"] - item["unit_cost"]) < 0.01
