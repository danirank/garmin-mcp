from __future__ import annotations

import json

import pytest


@pytest.fixture(scope="module")
def functions() -> dict:
    from function_app import app

    # get_functions() validates and may only be called once per FunctionApp.
    return {function.get_function_name(): function for function in app.get_functions()}


@pytest.mark.parametrize("tool_name", ["get_sleep", "get_daily_health", "get_recovery"])
def test_tool_is_registered_as_mcp_tool(functions: dict, tool_name: str) -> None:
    assert tool_name in functions

    bindings = [binding.get_dict_repr() for binding in functions[tool_name].get_bindings()]
    trigger = next(binding for binding in bindings if binding["type"] == "mcpToolTrigger")
    assert trigger["toolName"] == tool_name
    assert trigger["description"]
    properties = json.loads(trigger["toolProperties"])
    assert properties == [
        {
            "propertyName": "date",
            "propertyType": "string",
            "description": "Calendar date in YYYY-MM-DD format, e.g. 2026-11-29.",
            "isRequired": True,
        }
    ]
