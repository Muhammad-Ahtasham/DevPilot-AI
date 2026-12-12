import uuid

from fastapi import APIRouter

from devpilot.api.dependencies import Container, Paging, Services
from devpilot.api.schemas.models import ApprovalOut, ApproveRequest
from devpilot.database.models import ApprovalRequest, ApprovalStatus

router = APIRouter(prefix="/approvals", tags=["approvals"])


@router.get("", response_model=list[ApprovalOut])
async def list_approvals(
    services: Services, page: Paging, status: ApprovalStatus | None = None
) -> list[ApprovalRequest]:
    return await services.approvals.list_requests(status, limit=page.limit, offset=page.offset)


@router.get("/{approval_id}", response_model=ApprovalOut)
async def get_approval(approval_id: uuid.UUID, services: Services) -> ApprovalRequest:
    return await services.approvals.get(approval_id)


async def _continue(services: Container, approval: ApprovalRequest) -> ApprovalRequest:
    if approval.task_id:  # the workflow executes it and carries on
        await services.runner.resume_after_decision(approval.task_id)
    elif approval.status is ApprovalStatus.APPROVED:
        server = "github" if approval.risk == "github_write" else "repository"
        async with services.mcp.session(server) as mcp:
            return await services.approvals.execute(approval.id, mcp)
    return approval


@router.post("/{approval_id}/approve", response_model=ApprovalOut)
async def approve(
    approval_id: uuid.UUID, body: ApproveRequest, services: Services
) -> ApprovalRequest:
    approval = await services.approvals.decide(
        approval_id, approve=True, payload_hash_seen=body.payload_hash
    )
    return await _continue(services, approval)


@router.post("/{approval_id}/reject", response_model=ApprovalOut)
async def reject(approval_id: uuid.UUID, services: Services) -> ApprovalRequest:
    approval = await services.approvals.decide(approval_id, approve=False)
    return await _continue(services, approval)
