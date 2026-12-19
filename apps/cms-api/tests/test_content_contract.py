import json
from io import StringIO

import pydantic
import pytest
import schemathesis
from django.core.management import call_command
from django.urls import Resolver404, resolve
from dmr.openapi import build_schema

from apps.accounts.schemas import MeSchema
from apps.content.routing import content_contract_router
from apps.content.schemas import ContentCreate, ContentDetail, ContentPage, ContentPatch, DeadlineUpdate
from config.contract_schema import schema as contract_schema
from config.urls import OPENAPI_CONFIG
from config.urls import schema as runtime_schema

CONTENT_PATHS = {
    "/api/v1/contents/",
    "/api/v1/contents/dashboard/",
    "/api/v1/contents/{content_id}/",
    "/api/v1/contents/{content_id}/deadline/",
    "/api/v1/contents/{content_id}/transitions/",
    "/api/v1/contents/{content_id}/status-history/",
    "/api/v1/rubrics/",
    "/api/v1/staff/",
    "/api/v1/guest-authors/",
    "/api/v1/guest-authors/{guest_id}/",
}


def export_contract() -> str:
    stdout = StringIO()
    call_command(
        "dmr_export_schema",
        "config.contract_schema:schema",
        "--sort-keys",
        "--indent",
        "2",
        "--no-ensure-ascii",
        stdout=stdout,
    )
    return stdout.getvalue()


def test_contract_is_not_mounted_and_extends_runtime() -> None:
    runtime = runtime_schema.convert()
    contract = contract_schema.convert()

    assert contract["paths"].keys() >= CONTENT_PATHS
    assert CONTENT_PATHS.isdisjoint(runtime["paths"])
    assert "/api/v1/users/" in contract["paths"]
    assert contract["x-contract-status"] == "design-first"
    with pytest.raises(Resolver404):
        resolve("/api/v1/contents/")
    with pytest.raises(Resolver404):
        resolve("/api/v1/staff/")


def test_runtime_and_content_paths_are_disjoint() -> None:
    runtime_paths = runtime_schema.convert()["paths"]
    content_paths = build_schema(content_contract_router, config=OPENAPI_CONFIG).convert()["paths"]
    assert runtime_paths.keys().isdisjoint(content_paths)


def test_export_is_reproducible_and_valid_openapi() -> None:
    first = export_contract()
    second = export_contract()
    assert first == second

    document = json.loads(first)
    schema = schemathesis.openapi.from_dict(document)
    assert "/api/v1/contents/" in schema


def test_create_and_patch_required_nullable_fields() -> None:
    schemas = contract_schema.convert()["components"]["schemas"]
    create = schemas["ContentCreate"]
    assert set(create["required"]) == {"title", "kind"}
    assert create["properties"]["planned_date"]["anyOf"][1] == {"type": "null"}
    assert create["properties"]["responsible_id"]["anyOf"][1] == {"type": "null"}
    assert create["properties"]["coauthor_ids"]["uniqueItems"]
    assert create["properties"]["publication_url"]["anyOf"][0]["maxLength"] == 2048

    patch = schemas["ContentPatch"]
    assert "required" not in patch
    assert patch["minProperties"] == 1
    assert patch["properties"]["title"]["type"] == "string"
    assert "anyOf" not in patch["properties"]["title"]
    assert patch["properties"]["coauthor_ids"]["type"] == "array"

    deadline = schemas["DeadlineUpdate"]
    assert set(deadline["required"]) == {"planned_date"}
    assert deadline["properties"]["planned_date"]["type"] == "string"
    assert deadline["properties"]["change_reason"]["anyOf"][1] == {"type": "null"}


def test_dto_rejects_unknown_null_and_empty_patch() -> None:
    with pytest.raises(pydantic.ValidationError):
        ContentCreate(title="Материал", kind="video", unknown=True)
    with pytest.raises(pydantic.ValidationError):
        ContentPatch()
    with pytest.raises(pydantic.ValidationError):
        ContentPatch(title=None)
    with pytest.raises(pydantic.ValidationError):
        DeadlineUpdate(planned_date=None)

    patch = ContentPatch(title="Новое название")
    assert patch.title == "Новое название"


def test_content_reads_require_no_store() -> None:
    paths = json.loads(export_contract())["paths"]
    for path in CONTENT_PATHS:
        if "get" in paths[path]:
            headers = paths[path]["get"]["responses"]["200"]["headers"]
            assert headers["Cache-Control"]["required"] is True
            assert headers["Cache-Control"]["example"] == "private, no-store"


def test_staff_directory_requires_purpose_and_reuses_actor() -> None:
    document = json.loads(export_contract())
    operation = document["paths"]["/api/v1/staff/"]["get"]
    query = [param for param in operation["parameters"] if param["in"] == "query"]
    assert [param["name"] for param in query] == ["purpose"]
    assert query[0]["required"]
    assert set(query[0]["schema"]["enum"]) == {"assignment", "filter"}
    response = operation["responses"]["200"]["content"]["application/json"]["schema"]
    assert response["$ref"] == "#/components/schemas/StaffList"
    schemas = document["components"]["schemas"]
    assert schemas["StaffList"]["properties"]["items"]["items"]["$ref"] == "#/components/schemas/Actor"
    assert set(schemas["Actor"]["properties"]) == {"id", "display_name"}
    assert schemas["Actor"]["properties"]["id"]["format"] == "uuid"


def test_cms_web_response_examples() -> None:
    paths = json.loads(export_contract())["paths"]
    contents = paths["/api/v1/contents/"]["get"]["responses"]
    pages = contents["200"]["content"]["application/json"]["examples"]
    populated = ContentPage.model_validate(pages["populated"]["value"])
    empty = ContentPage.model_validate(pages["empty"]["value"])
    scheduled, unscheduled = populated.items
    assert scheduled.planned_date is not None
    assert unscheduled.planned_date is None
    assert populated.total == len(populated.items) == 2
    assert empty.total == empty.total_pages == len(empty.items) == 0
    assert (
        contents["403"]["content"]["application/problem+json"]["examples"]["permissionDenied"]["value"]["status"] == 403
    )

    me = paths["/api/v1/auth/me/"]["get"]["responses"]["200"]["content"]["application/json"]["examples"]
    author = MeSchema.model_validate(me["author"]["value"])
    assert author.role == "author"
    assert scheduled.responsible is not None and scheduled.responsible.id == author.uid

    for path, method in (("/api/v1/auth/csrf/", "get"), ("/api/v1/auth/logout/", "post")):
        body = paths[path][method]["responses"]["204"]["content"]["application/json"]
        assert body == {"schema": {"type": "null"}}


def test_create_example_records_first_deadline() -> None:
    schemas = contract_schema.convert()["components"]["schemas"]
    request = ContentCreate.model_validate(schemas["ContentCreate"]["examples"][0])
    response = ContentDetail.model_validate(schemas["ContentDetail"]["examples"][0])
    (first,) = response.deadline_changes
    assert first.previous_date is None and first.reason is None
    assert first.new_date == request.planned_date == response.planned_date
    assert first.changed_at == response.created_at
    assert response.revision == 1


def test_mutation_headers_success_etags_and_problem_schemas() -> None:
    document = contract_schema.convert()
    create = document["paths"]["/api/v1/contents/"]["post"]
    transition = document["paths"]["/api/v1/contents/{content_id}/transitions/"]["post"]
    patch = document["paths"]["/api/v1/contents/{content_id}/"]["patch"]
    deadline = document["paths"]["/api/v1/contents/{content_id}/deadline/"]["put"]
    guest = document["paths"]["/api/v1/guest-authors/{guest_id}/"]

    def required_headers(operation: dict) -> set[str]:
        return {
            parameter["name"]
            for parameter in operation.get("parameters", [])
            if parameter["in"] == "header" and parameter["required"]
        }

    assert "Idempotency-Key" in required_headers(create)
    assert required_headers(transition) == {"If-Revision", "Idempotency-Key"}
    assert required_headers(patch) == required_headers(deadline) == {"If-Revision"}
    for operation in (patch, deadline, transition):
        responses = operation["responses"]
        assert "428" in responses
        problem = responses["412"]["content"]["application/problem+json"]["schema"]
        assert problem["$ref"] == "#/components/schemas/RevisionMismatchProblem"
        assert "ETag" not in responses["412"].get("headers", {})
    assert required_headers(guest["patch"]) == {"If-Match"}
    guest_detail = guest["get"]["responses"]["200"]
    assert guest_detail["headers"]["ETag"]["required"]
    assert guest_detail["content"]["application/json"]["schema"]["$ref"] == "#/components/schemas/GuestAuthor"
    guest_conflict = guest["patch"]["responses"]["412"]
    assert guest_conflict["headers"]["ETag"]["required"]
    assert guest_conflict["content"]["application/problem+json"]["schema"]["$ref"].endswith("/EtagMismatchProblem")
    assert create["responses"]["201"]["headers"]["ETag"]["required"]
    assert not {"410", "429", "503", "412", "428"} & create["responses"].keys()
    assert not {"410", "429", "503"} & transition["responses"].keys()
    assert transition["responses"]["200"]["headers"]["ETag"]["required"]

    conflict_schema = transition["responses"]["409"]["content"]["application/problem+json"]["schema"]
    assert "anyOf" in conflict_schema
    validation_schema = transition["responses"]["422"]["content"]["application/problem+json"]["schema"]
    assert "anyOf" in validation_schema


def test_content_errors_use_problem_details() -> None:
    document = contract_schema.convert()
    for path in CONTENT_PATHS:
        for _method, operation in document["paths"][path].items():
            if not isinstance(operation, dict) or "responses" not in operation:
                continue
            for status, response in operation["responses"].items():
                if int(status) >= 400:
                    assert set(response["content"]) == {"application/problem+json"}
                else:
                    assert set(response["content"]) == {"application/json"}


def test_examples_priorities_and_no_out_of_scope_paths() -> None:
    document = contract_schema.convert()
    schemas = document["components"]["schemas"]
    assert schemas["ContentCreate"]["examples"][0]["kind"] == "video"
    assert schemas["ContentCreate"]["examples"][0]["title"] == "Как работали перфокарты"
    assert schemas["ContentDetail"]["examples"][0]["status"] == "idea"
    assert schemas["ContentValidationProblem"]["examples"][0]["errors"][0]["loc"] == ["body", "change_reason"]
    assert schemas["InvalidTransitionProblem"]["examples"][0]["current_status"] == "idea"
    assert schemas["PublishRequirementsProblem"]["examples"][0]["missing_fields"] == ["publication_url"]
    assert schemas["EtagMismatchProblem"]["examples"][0]["current_etag"] == '"8"'
    assert schemas["RevisionMismatchProblem"]["examples"][0]["current_revision"] == 8

    dashboard = document["paths"]["/api/v1/contents/dashboard/"]["get"]
    history = document["paths"]["/api/v1/contents/{content_id}/status-history/"]["get"]
    assert dashboard["x-sreda-priority"] == "should"
    assert history["x-sreda-priority"] == "should"
    assert not any("notifications" in path or "placements" in path for path in document["paths"])
