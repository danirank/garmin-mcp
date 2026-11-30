from __future__ import annotations

import json

import pytest


@pytest.fixture(scope="module")
def functions() -> dict:
    from function_app import app

    # get_functions() validates and may only be called once per FunctionApp.
    return {function.get_function_name(): function for function in app.get_functions()}


@pytest.mark.parametrize(
    ("tool_name", "required_properties"),
    [
        ("get_sleep", ["date"]),
        ("get_daily_health", ["date"]),
        ("get_recovery", ["date"]),
        ("get_activities", ["start_date", "end_date"]),
        ("get_activity_details", ["activity_id"]),
        ("get_health_trends", ["start_date", "end_date"]),
    ],
)
def test_tool_is_registered_as_mcp_tool(
    functions: dict, tool_name: str, required_properties: list[str]
) -> None:
    assert tool_name in functions

    bindings = [binding.get_dict_repr() for binding in functions[tool_name].get_bindings()]
    trigger = next(binding for binding in bindings if binding["type"] == "mcpToolTrigger")
    assert trigger["toolName"] == tool_name
    assert trigger["description"]
    properties = json.loads(trigger["toolProperties"])
    assert [p["propertyName"] for p in properties] == required_properties
    for prop in properties:
        assert prop["propertyType"] == "string"
        assert prop["isRequired"] is True
        assert prop["description"]
