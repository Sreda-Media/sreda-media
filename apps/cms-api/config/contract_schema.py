"""Aggregate design-first schema; the aggregate router is never mounted."""

from dmr.openapi import OpenAPIConfig, build_schema
from dmr.routing import Router

from apps.content.routing import content_contract_router
from config.contract_examples import add_cms_web_examples
from config.urls import OPENAPI_CONFIG, api_v1_router

contract_router = Router()
contract_router.include(api_v1_router)
contract_router.include(content_contract_router)

schema = build_schema(
    contract_router,
    config=OpenAPIConfig(
        title=OPENAPI_CONFIG.title,
        version=OPENAPI_CONFIG.version,
        description=(
            "Design-first контракт CMS 0.2. Содержит runtime API и несмонтированный "
            "content contract для mock/fixtures; не заявляет реализованность операций."
        ),
        x_extensions={"x-contract-status": "design-first", "x-contract-release": "0.2"},
    ),
)
if schema.paths is None:
    raise ValueError("Missing paths in the CMS target OpenAPI schema")
add_cms_web_examples(schema.paths)
