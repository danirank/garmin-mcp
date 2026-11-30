from __future__ import annotations

import json


def test_get_sleep_is_registered_as_mcp_tool() -> None:
    from function_app import app

    functions = {function.get_function_name(): function for function in app.get_functions()}
    assert "get_sleep" in functions

    bindings = [binding.get_dict_repr() for binding in functions["get_sleep"].get_bindings()]
    trigger = next(binding for binding in bindings if binding["type"] == "mcpToolTrigger")
    assert trigger["toolName"] == "get_sleep"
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
